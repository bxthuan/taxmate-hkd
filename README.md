# TaxMate HKD – Sổ sách và kê khai thuế cho hộ kinh doanh

Tài liệu đề tài: sơ đồ kiến trúc `../guideline/kien-truc.html`, hệ thống và kỹ thuật `../guideline/he-thong-va-ky-thuat.md`,
slide báo cáo `../guideline/slide/`.

Ứng dụng giúp chủ hộ kinh doanh: ghi sổ doanh thu / chi phí, đọc ảnh sổ bán hàng và hóa đơn (OCR), xem và tải tờ khai
01/CNKD; quản trị viên quản lý hộ, kho văn bản pháp luật (RAG có lọc hiệu lực) và bộ quy tắc tính thuế.

## 1. Chạy dự án (chỉ cần Docker)

```bash
cp .env.example .env            # điền OPENROUTER_API_KEY, đổi JWT_SECRET
docker compose up -d --build    # 4 container: web, api, postgres, qdrant
docker compose exec api python -m scripts.bootstrap   # nạp kho văn bản vào Qdrant + tạo tài khoản demo
```

| Địa chỉ | Nội dung |
|---|---|
| http://localhost:3000 | Giao diện (demo: `minhanh@example.com` / `Demo@12345`) |
| http://localhost:8000/docs | Tài liệu API (OpenAPI, tự sinh) |
| http://localhost:6333/dashboard | Qdrant dashboard (xem các đoạn văn bản đã index) |

Kiểm thử:
```bash
docker compose exec api python -m pytest -q          # unit test: tính thuế (ca biên 1 tỷ / 3 tỷ / 50 tỷ), guardrails, pipeline văn bản
docker compose exec api ruff check app scripts tests
```

## 2. Kiến trúc

```
Trình duyệt ──► web (Next.js 16) ──REST──► api (FastAPI)
                                            ├─ LedgerService ─► TaxCalculator (code thuần)
                                            ├─ LegalRetriever ─► Qdrant (dense + BM25)
                                            ├─ OCR (model vision)
                                            └─ Postgres: dữ liệu app + hàng đợi job
Cloud: OpenRouter (LLM, vision, embedding bge-m3, rerank Cohere) · Langfuse (tracing, tùy chọn)
```

### Phân quyền

| Vai trò | Thấy và làm được |
|---|---|
| **admin** | Quản lý hộ (danh sách, chi tiết, tạo, sửa hồ sơ, khóa/mở, xóa), Kho văn bản (upload PDF), Quy tắc thuế |
| **user** (chủ hộ) | Chứng từ, Tờ khai, Hồ sơ hộ |

### RAG có lọc hiệu lực

1. Kho văn bản là **toàn văn gốc**: `backend/data/legal/sources.yaml` khai báo nguồn (link PDF chính thức, ngày ban hành,
   hiệu lực, điều bị sửa đổi). `python -m scripts.fetch_legal` tải PDF về `data/legal/raw/` và OCR (OpenRouter `mistral-ocr`,
   đọc được cả bản scan có chữ ký số) thành `data/legal/text/`. Người quản trị đối chiếu text với PDF rồi chạy
   `python -m scripts.bootstrap --reset` để xóa index cũ và nạp lại. Văn bản được cắt theo **Điều** (Điều dài tách theo khoản);
   điều đã bị sửa đổi được gắn ghi chú, ví dụ NĐ 68 Điều 3, 4, 8… ghi "đã sửa 500 triệu thành 01 tỷ bởi NĐ 141/2026".
2. Truy vấn: **viết lại truy vấn** (thêm dấu, thuật ngữ pháp lý) → dense (bge-m3) + BM25 cho mọi truy vấn → gộp RRF →
   **lọc theo ngày hiệu lực** → rerank (Cohere).
3. **Vòng kiểm chứng**: model rẻ đánh giá các đoạn đã đủ căn cứ chưa; chưa đủ thì tìm thêm một vòng với truy vấn bổ sung (tối đa 2 vòng).
4. **Graph sửa đổi theo thời gian** (bảng `legal_amendments`, `app/services/amendment_graph.py`): mỗi cạnh là sự kiện
   "Điều X của văn bản A bị sửa bởi văn bản B (Điều Y), hiệu lực từ ngày D". Mỗi đoạn tìm được tra graph **tại ngày được hỏi**:
   sửa đổi đã hiệu lực -> multi-hop lấy đoạn của văn bản sửa đổi (`hop=2`) và gắn `lich_su_sua_doi`; sửa đổi chưa đến ngày
   chỉ ghi `sua_doi_sap_hieu_luc`, không áp dụng. Cạnh tự tạo từ `sources.yaml` (mỗi lần khởi động) và từ bước phân tích ảnh
   hưởng khi upload; xóa văn bản thì cạnh tự gỡ. Vì sao không dùng GraphRAG: slide RAG trong `../guideline/slide/`.
5. Các đoạn liên quan nhưng đã hết hiệu lực được trả riêng (`excluded`) để UI hiện "Đã loại".
6. Cache embedding, truy vấn viết lại, kết quả kiểm chứng, rerank. Bước nào lỗi thì giữ kết quả đã có.

### Upload văn bản (màn Kho văn bản): người dùng chỉ kéo thả PDF

`POST /legal-docs/uploads` lưu file rồi chạy `LegalIngestionPipeline` ở nền (`app/services/legal_pipeline.py`).
Giao diện hỏi lại mỗi 1,5 giây để hiện tiến trình từng bước, kể cả số đoạn đã embedding.

| Bước | Làm gì | Kết quả ghi vào báo cáo |
|---|---|---|
| detect | Đọc lớp chữ bằng pypdf; dưới 300 ký tự/trang hoặc thiếu dấu tiếng Việt thì coi là bản scan | số trang, cần OCR hay không |
| extract | Có lớp chữ: dùng luôn (miễn phí). Bản scan: OCR `mistral-ocr` qua OpenRouter | số ký tự, phương pháp |
| quality | Tỷ lệ chữ có dấu, ký tự lỗi, số Điều nhận diện, Điều bị thiếu | cảnh báo |
| metadata | LLM đọc phần đầu + điều "Hiệu lực thi hành": số hiệu, tên, loại, ngày ban hành, hiệu lực | tự điền, người dùng không nhập |
| chunk | Cắt theo Điều, Điều dài tách theo khoản (≤ 1.200 ký tự) | số đoạn, độ dài |
| index | Embedding theo lô 16 đoạn (`bge-m3`), nạp Qdrant ở trạng thái **nháp** | tiến trình x/y |
| evaluate | Sinh câu hỏi từ 8 đoạn mẫu, tìm lại, đo hit@1, hit@5, MRR | bảng câu hỏi + hạng |
| impact | LLM đọc văn bản (phần đầu + các Điều sửa đổi/bãi bỏ/hiệu lực): văn bản và Điều bị sửa; quy tắc thuế khác hiện hành (chỉ giữ con số có thật trong Điều được dẫn) | cảnh báo |
| publish | Đạt ngưỡng (hit@5 ≥ 0,8, MRR ≥ 0,6) thì tự nạp vào kho và thêm cạnh vào graph sửa đổi; không đạt thì "Cần xem lại" | trạng thái |

### Quy tắc thuế là dữ liệu

`backend/data/tax_rules.yaml` chứa ngưỡng, bậc thuế suất, tỷ lệ theo ngành, căn cứ và mức tin cậy (A/B/C), mỗi bộ có ngày hiệu lực.
Có văn bản mới thì admin thêm một bộ quy tắc ở màn **Quy tắc thuế** (`/admin/tax-rules`), không sửa code: hệ thống kiểm tra
hợp lệ (ngưỡng, thuế suất 0-100%, bậc tăng dần, đủ 4 ngành, không trùng hoặc hở ngày hiệu lực), ghi file nguyên tử, sao lưu bản cũ
vào `data/tax_rules_history/` kèm nhật ký (ai, lúc nào, lý do) và áp dụng ngay. Số tiền thuế **luôn do `TaxCalculator` tính**.

### Hạn mức chi phí AI

`app/services/budget.py` đọc `effective_budget` của OpenRouter (gồm LLM, OCR, embedding, rerank). Admin thấy chi phí hôm nay ở màn
Quản lý hộ (cảnh báo từ 80%). Hết hạn mức: OCR chứng từ và upload văn bản bị chặn sớm với thông báo tiếng Việt kèm giờ làm mới;
lỗi nhà cung cấp (401/403/429/5xx) không bao giờ hiện nguyên văn cho người dùng.

## 3. Cấu trúc thư mục

```
backend/
  app/
    main.py              Tạo FastAPI app, lifespan
    container.py         Composition root: tạo và nối các phụ thuộc một lần
    core/                config (env), security (JWT, Argon2), errors (problem+json)
    db/                  ORM models, session / unit of work
    repositories/        Truy cập DB (mọi truy vấn lọc theo household_id)
    domain/tax/          Nghiệp vụ thuế thuần: rules (theo ngày), methods (Strategy), calculator (Facade)
    services/            ledger, retrieval (RAG), ocr, auth, llm (OpenRouter adapter), legal_docs
    guardrails/guards.py Các guard (Chain of Responsibility); che PII cho trace Langfuse
    api/                 deps, schemas (Pydantic), routes (auth, household, legal, admin)
  data/                  tax_rules.yaml, legal/*.md
  scripts/               bootstrap.py (nạp văn bản + dữ liệu demo), reset_demo.py, fetch_legal.py
  tests/                 Unit test
frontend/
  app/(app)/             documents, forms, profile, legal, admin
  app/login/             Đăng nhập / đăng ký
  components/            Shell (điều hướng), RevenueChart
  lib/api.ts             Gọi API, xử lý lỗi
```

## 4. Nguyên tắc thiết kế đã áp dụng

| Nguyên tắc / pattern | Ở đâu | Tác dụng |
|---|---|---|
| **S**ingle responsibility | Mỗi lớp một việc: `LedgerRepository` chỉ truy vấn, `TaxCalculator` chỉ tính | Dễ đọc, dễ test |
| **O**pen/closed + **Strategy** | `domain/tax/methods.py`: `RevenueRateMethod`, `IncomeMethod` | Thêm phương pháp tính = thêm class |
| **L**iskov | Mọi `PitMethod`, mọi `Guard` thay thế nhau được | Calculator, GuardChain không cần biết lớp cụ thể |
| **D**ependency inversion + **DI container** | `container.py`, `api/deps.py` | Thay DB/model/vector store không sửa nghiệp vụ |
| **Repository** + **Unit of Work** | `repositories/repos.py`, `db/session.py` | Tách SQL khỏi nghiệp vụ, commit/rollback một chỗ |
| **Facade** | `TaxCalculator`, `LedgerService` | Một điểm vào cho phép tính thuế |
| **Adapter** | `OpenRouterClient`, `LegalRetriever` | Bọc dịch vụ ngoài sau interface của mình |
| **Factory** | `LLMFactory.chat(role)` | Xin model theo vai trò, đổi model qua `.env` |
| **Chain of Responsibility** | `guardrails/guards.py` | Ghép guard theo lớp |
| **Graceful degradation** | Rerank lỗi → giữ RRF; Langfuse lỗi → vẫn chạy | Lỗi phụ không làm hỏng luồng chính |
| 12-factor config | `core/config.py`, `.env` | Cùng image chạy dev/staging/prod |

Quy trình SDLC: tài liệu yêu cầu và thiết kế (`../guideline`) → code theo lớp → unit test + lint.

## 5. Bảo mật

- JWT + mật khẩu Argon2. Mọi truy vấn dữ liệu hộ lọc theo `household_id` lấy từ token.
- File chứng từ (`app/services/receipts.py`): mỗi hộ một thư mục trong volume `receipts`, tên file là UUID, đường dẫn suy ra từ id
  (không lấy từ tên file người dùng), mọi truy vấn lọc theo hộ (hộ khác nhận 404), kiểu file theo magic bytes, trả kèm
  `nosniff` / `no-store`; 10 MB/file, 500 MB/hộ. Chứng từ đi theo dòng sổ, tự xóa khi không còn dòng nào dùng.
- Che PII trước khi gửi trace lên Langfuse. Lỗi trả theo chuẩn `application/problem+json`.
- Phân quyền 2 vai trò (admin / user) kiểm tra ở backend (`require_admin`, `current_user`); frontend chỉ ẩn menu và chuyển trang.
- Giới hạn tần suất: 10 upload/phút; đăng nhập và đăng ký 10 lần/phút theo IP và theo email
  (chống dò mật khẩu); vượt mức trả 429.
- `APP_ENV=production` (bật sẵn trong `docker-compose.prod.yml`): API không khởi động nếu `JWT_SECRET`
  còn giá trị mặc định hoặc ngắn hơn 32 ký tự.
- Test phân quyền chạy trên toàn bộ route thật (`tests/test_authz_routes.py`): route quản trị trả 403 với user, mọi route
  không công khai trả 401 khi chưa đăng nhập.
- Schema database quản lý bằng **Alembic** (`backend/alembic/`), tự `upgrade head` khi khởi động.
- Pipeline upload chạy qua **hàng đợi job trong Postgres** (`backend/app/jobs/`): khởi động lại giữa chừng thì job tự chạy tiếp,
  tối đa 3 lần thử.

## 6. Giới hạn hiện tại

- Kho văn bản: 4 văn bản hệ thống toàn văn (NĐ 68/2026, NĐ 141/2026, Luật TNCN hợp nhất 112/VBHN-VPQH, đề cương Luật 09/2026/QH16)
  + Luật GTGT hợp nhất (12/VBHN-VPQH) nạp qua màn upload.
- Text OCR chưa được người đối chiếu từng dòng với PDF gốc. Bản Luật TNCN hợp nhất lấy từ website bên thứ ba (tin cậy B).
- Cách tính TNCN quý theo phương pháp tỷ lệ (phần lũy kế vượt ngưỡng trong quý) là cách hiểu từ Luật TNCN Điều 7 khoản 3
  và NĐ 68 Điều 8, 10; số tạm nộp quý theo phương pháp thu nhập chưa tính.
- Graph sửa đổi lưu ở mức Điều (chưa đến khoản, điểm); danh sách Điều bị sửa do LLM đọc văn bản, admin cần xem lại.
- Giới hạn request chạy trong bộ nhớ một tiến trình; chạy nhiều bản API cần kho dùng chung (Redis).
- Chưa có màn lập tờ khai mới trên web: trang Tờ khai chỉ xem / tải các tờ khai đã có trong cơ sở dữ liệu.

## 7. Deploy production

Một máy chủ Linux (2 vCPU, 4 GB RAM là đủ) có Docker, hai tên miền trỏ về máy chủ (ví dụ `app.` cho giao diện, `api.` cho API).

1. Sao chép repo, tạo `.env` từ `.env.example`, thêm:
   `APP_DOMAIN=app.example.vn`, `API_DOMAIN=api.example.vn`, `POSTGRES_PASSWORD=<mật khẩu mạnh>`,
   và sửa `DATABASE_URL` cho khớp mật khẩu; đổi `JWT_SECRET` thành chuỗi ngẫu nhiên dài.
2. `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build`
3. `docker compose exec api python -m scripts.bootstrap` (lần đầu: nạp văn bản hệ thống, tạo tài khoản admin), rồi đổi mật khẩu admin.
   Trước buổi demo: `python -m scripts.reset_demo` đưa hộ demo về trạng thái sạch.

Khác bản dev (`docker-compose.prod.yml`): Caddy cấp HTTPS tự động (`deploy/Caddyfile`); Postgres, Qdrant, API
không mở cổng ra ngoài; tự khởi động lại khi lỗi; giới hạn log. Schema DB tự `alembic upgrade head` khi API khởi động.

**Sao lưu**: `deploy/backup.sh` (pg_dump, snapshot Qdrant, thư mục `backend/data` gồm quy tắc thuế, văn bản upload),
chạy bằng cron mỗi đêm, giữ 14 ngày.

**Mở rộng**: API chạy một tiến trình (hàng đợi job, graph sửa đổi, rate limit, cache nằm trong tiến trình). Muốn chạy nhiều bản
API cần chuyển rate limit và cache sang Redis, và giữ worker job ở một bản (hàng đợi Postgres đã dùng `SKIP LOCKED` nên nhiều worker vẫn an toàn).
