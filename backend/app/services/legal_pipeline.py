"""RAG ingestion pipeline cho van ban upload (Pipeline / Template Method pattern).

Nguoi dung CHI upload file PDF. Pipeline tu lam het:
    1 detect   : PDF co lop chu khong? -> quyet dinh co can OCR
    2 extract  : lay text bang pypdf, hoac OCR (OpenRouter mistral-ocr) neu la ban scan
    3 quality  : kiem tra chat luong text (tieng Viet, ky tu loi, so Dieu, thu tu Dieu)
    4 metadata : LLM doc phan dau + dieu "Hieu luc thi hanh" -> so hieu, ten, loai, ngay ban hanh, hieu luc
    5 chunk    : cat theo Dieu / khoan
    6 index    : embed theo lo (bao tien do) + nap Qdrant o trang thai NHAP
    7 evaluate : tu sinh cau hoi tu tung doan -> do retrieval (hit@1, hit@5, MRR)
    8 publish  : DAT nguong truy xuat -> tu nap vao kho; KHONG dat -> "can_xem_lai", khong nap.

Moi buoc la mot class nho (SRP); them buoc moi = them class vao STEPS (Open/Closed).
Chay trong job nen ben vung (app/jobs, bang `jobs`): loi tam thoi -> thu lai toi da job_max_attempts lan.
"""
import io
import logging
import random
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date

from pydantic import BaseModel, Field
from pypdf import PdfReader

from app.core.tracing import span
from app.db.session import unit_of_work
from app.repositories.repos import LegalDocumentRepository
from app.services.legal_docs import LEGAL_DIR, split_articles, to_chunks

log = logging.getLogger(__name__)
UPLOAD_DIR, TEXT_DIR = LEGAL_DIR / "uploads", LEGAL_DIR / "text"
VI_CHARS = set("ăâđêôơưáàảãạắằẳẵặấầẩẫậéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ")

# Nguong (de giai thich trong bao cao). Gia tri chon theo thuc nghiem tren 5 file van ban mau.
MIN_CHARS_PER_PAGE = 300      # duoi muc nay coi la ban scan -> OCR
MIN_VI_RATIO = 0.08           # ty le chu co dau tieng Viet / tong chu cai
MAX_GARBAGE_RATIO = 0.01      # ky tu loi (U+FFFD, ky tu dieu khien)
EVAL_SAMPLES = 8
GATE_HIT5, GATE_MRR = 0.8, 0.6


@dataclass
class Context:
    doc_id: uuid.UUID
    file_name: str
    sha256: str
    pdf: bytes
    pages: list[str] = field(default_factory=list)
    needs_ocr: bool = False
    text: str = ""
    meta: dict = field(default_factory=dict)
    chunks: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    passed: bool = False
    impact: dict = field(default_factory=dict)

    @property
    def source(self) -> dict:
        m = self.meta
        return {"id": f"upload-{self.doc_id}", "so_hieu": m.get("so_hieu") or self.file_name, "ten": m.get("ten", ""),
                "url": f"/legal-docs/uploads/{self.doc_id}/file", "hieu_luc_tu": m.get("hieu_luc_tu"),
                "hieu_luc_den": m.get("hieu_luc_den"), "do_tin_cay": "B"}


class Step(ABC):
    name: str
    label: str

    @abstractmethod
    async def run(self, ctx: Context, deps, progress) -> dict: ...


class DetectStep(Step):
    name, label = "detect", "Kiểm tra lớp chữ"

    async def run(self, ctx, deps, progress):
        reader = PdfReader(io.BytesIO(ctx.pdf))
        ctx.pages = [(p.extract_text() or "") for p in reader.pages]
        per_page = sum(len(t.strip()) for t in ctx.pages) / max(len(ctx.pages), 1)
        ctx.needs_ocr = per_page < MIN_CHARS_PER_PAGE or _vi_ratio("".join(ctx.pages)) < MIN_VI_RATIO
        return {"so_trang": len(ctx.pages), "ky_tu_moi_trang": round(per_page), "can_ocr": ctx.needs_ocr}


class ExtractStep(Step):
    name, label = "extract", "Trích xuất văn bản"

    async def run(self, ctx, deps, progress):
        if ctx.needs_ocr:
            ctx.text = await deps.openrouter.ocr_pdf(ctx.pdf, ctx.file_name)
            method = "OCR (mistral-ocr qua OpenRouter)"
        else:
            ctx.text = "\n\n".join(ctx.pages)
            method = "Lớp chữ có sẵn (pypdf, không tốn phí OCR)"
        header = f"<!-- upload {ctx.file_name} sha256={ctx.sha256} | {method} -->\n\n"
        (TEXT_DIR / f"upload-{ctx.doc_id}.md").write_text(header + ctx.text, encoding="utf-8")
        return {"phuong_phap": method, "so_ky_tu": len(ctx.text)}


class QualityStep(Step):
    name, label = "quality", "Kiểm tra chất lượng"

    async def run(self, ctx, deps, progress):
        vi = _vi_ratio(ctx.text)
        garbage = sum(1 for c in ctx.text if c == "�" or (ord(c) < 32 and c not in "\n\r\t")) / max(len(ctx.text), 1)
        numbers = [n for _, n, _ in split_articles(ctx.text) if n is not None]
        gaps = sorted(set(range(1, max(numbers) + 1)) - set(numbers)) if numbers else []
        if vi < MIN_VI_RATIO:
            ctx.warnings.append("Tỷ lệ chữ tiếng Việt có dấu thấp: có thể OCR lỗi hoặc font bị mã hóa sai.")
        if garbage > MAX_GARBAGE_RATIO:
            ctx.warnings.append("Nhiều ký tự lỗi trong văn bản trích xuất.")
        if not numbers:
            ctx.warnings.append("Không nhận ra 'Điều N.': văn bản được cắt theo đoạn.")
        if gaps:
            ctx.warnings.append(f"Thiếu Điều {gaps[:10]}: kiểm tra OCR hoặc trang bị mất.")
        return {"ty_le_chu_co_dau": round(vi, 3), "ty_le_ky_tu_loi": round(garbage, 4),
                "so_dieu": len(numbers), "dieu_bi_thieu": gaps[:20]}


class DocMeta(BaseModel):
    so_hieu: str = Field(description="Số hiệu của CHÍNH văn bản này, ví dụ '141/2026/NĐ-CP'; văn bản hợp nhất thì ghi số VBHN "
                                     "(ví dụ '12/VBHN-VPQH'), không ghi số của luật gốc")
    ten: str = Field(description="Tên/trích yếu văn bản, ngắn gọn")
    loai: str = Field(description="Luật, Nghị định, Thông tư, Nghị quyết, Văn bản hợp nhất, Tài liệu khác")
    ngay_ban_hanh: str | None = Field(description="YYYY-MM-DD, null nếu không thấy")
    hieu_luc_tu: str | None = Field(description="Ngày bắt đầu hiệu lực YYYY-MM-DD theo điều khoản hiệu lực; null nếu không thấy")
    hieu_luc_den: str | None = Field(description="Ngày hết hiệu lực YYYY-MM-DD nếu văn bản ghi rõ, thường là null")


class MetadataStep(Step):
    """Tu dien thong tin van ban: nguoi dung khong phai nhap tay."""
    name, label = "metadata", "Nhận diện thông tin văn bản"

    async def run(self, ctx, deps, progress):
        effect = next((b for t, _, b in split_articles(ctx.text) if "hiệu lực" in t.lower()), "")
        prompt = ("Trích thông tin của văn bản pháp luật Việt Nam dưới đây. Chỉ dùng thông tin có trong văn bản, "
                  "không đoán.\n\n--- PHẦN ĐẦU ---\n" + ctx.text[:5000] + "\n\n--- ĐIỀU KHOẢN HIỆU LỰC ---\n" + effect[:2000])
        llm = deps.llm.chat("router", streaming=False).with_structured_output(DocMeta, method="function_calling")
        m: DocMeta = await llm.ainvoke(prompt)
        ban_hanh, tu, den = _date(m.ngay_ban_hanh), _date(m.hieu_luc_tu), _date(m.hieu_luc_den)
        if tu is None:
            tu = ban_hanh or date.today()
            ctx.warnings.append("Không tìm thấy ngày hiệu lực trong văn bản: tạm dùng ngày ban hành.")
        ctx.meta = {"so_hieu": m.so_hieu.strip() or ctx.file_name, "ten": m.ten.strip(), "loai": m.loai.strip(),
                    "ngay_ban_hanh": ban_hanh, "hieu_luc_tu": tu, "hieu_luc_den": den}
        return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in ctx.meta.items()}


class ChunkStep(Step):
    name, label = "chunk", "Cắt đoạn theo Điều"

    async def run(self, ctx, deps, progress):
        ctx.chunks = to_chunks(ctx.source, ctx.text, published=False)
        if not ctx.chunks:
            raise ValueError("Không cắt được đoạn nào từ văn bản.")
        sizes = [len(c["text"]) for c in ctx.chunks]
        return {"so_doan": len(sizes), "do_dai_tb": round(sum(sizes) / len(sizes)), "do_dai_max": max(sizes)}


class IndexStep(Step):
    name, label = "index", "Embedding + nạp Qdrant"

    async def run(self, ctx, deps, progress):
        await deps.retriever.delete_doc(ctx.source["id"])  # xu ly lai thi ghi de

        async def on_batch(done: int, total: int):
            await progress({"da_embed": done, "tong": total})

        n = await deps.retriever.upsert(ctx.chunks, on_progress=on_batch)
        return {"da_embed": n, "tong": n, "model": deps.settings.model_embedding}


class Question(BaseModel):
    cau_hoi: str = Field(description="Một câu hỏi tự nhiên của chủ hộ kinh doanh mà đoạn văn trả lời được")


class EvaluateStep(Step):
    """Eval retrieval tu dong: moi doan mau -> LLM sinh 1 cau hoi -> tim kiem -> doan goc dung hang may?"""
    name, label = "evaluate", "Đánh giá truy xuất"

    async def run(self, ctx, deps, progress):
        llm = deps.llm.chat("router", streaming=False).with_structured_output(Question, method="function_calling")
        candidates = [c for c in ctx.chunks if c["muc"] != "Phần mở đầu" and len(c["text"]) > 200]
        sample = random.Random(str(ctx.doc_id)).sample(candidates, min(EVAL_SAMPLES, len(candidates)))
        today, m = date.today(), ctx.meta
        in_effect = m["hieu_luc_tu"] <= today and (m["hieu_luc_den"] is None or today <= m["hieu_luc_den"])
        at = today if in_effect else m["hieu_luc_tu"]
        cases, rr = [], []
        for i, c in enumerate(sample, start=1):
            q: Question = await llm.ainvoke(
                "Đọc đoạn văn bản pháp luật sau và viết MỘT câu hỏi ngắn bằng tiếng Việt mà chỉ đoạn này trả lời "
                "được. Không nhắc số Điều, số hiệu văn bản.\n\n" + c["text"][:2000])
            # Do truy xuat (hybrid + rerank), khong can vong kiem chung LLM / multi-hop -> re hon, ket qua on dinh
            res = await deps.retriever.search(q.cau_hoi, at, top_k=5, include_doc=ctx.source["id"], verify=False, hops=False)
            ids = [p["id"] for p in res["passages"]]
            rank = ids.index(c["id"]) + 1 if c["id"] in ids else None
            rr.append(1 / rank if rank else 0)
            cases.append({"cau_hoi": q.cau_hoi, "doan_goc": c["muc"], "hang": rank})
            await progress({"da_hoi": i, "tong": len(sample)})
        n = max(len(cases), 1)
        hit5, mrr = sum(1 for x in cases if x["hang"]) / n, sum(rr) / n
        ctx.passed = hit5 >= GATE_HIT5 and mrr >= GATE_MRR
        if not ctx.passed:
            ctx.warnings.append(f"Truy xuất chưa đạt ngưỡng (hit@5 ≥ {GATE_HIT5}, MRR ≥ {GATE_MRR}): chưa nạp vào kho.")
        return {"so_cau": len(cases), "hit_at_1": round(sum(1 for x in cases if x["hang"] == 1) / n, 2),
                "hit_at_5": round(hit5, 2), "mrr": round(mrr, 2), "dat_nguong": ctx.passed, "cases": cases}


class ImpactStep(Step):
    """Van ban moi sua quy dinh nao, quy tac tinh thue nao can xem lai."""
    name, label = "impact", "Phân tích ảnh hưởng"

    async def run(self, ctx, deps, progress):
        from app.services import legal_impact as li
        try:  # buoc tu van: loi thi canh bao, KHONG chan viec nap van ban
            try:
                rule_set = deps.rules.for_date(ctx.meta.get("hieu_luc_tu") or date.today()).to_dict()
            except LookupError:
                rule_set = deps.rules.for_date(date.today()).to_dict()
            ctx.impact = await li.analyze(deps.llm.chat("router", streaming=False), ctx.text, ctx.source["so_hieu"],
                                          rule_set)
        except Exception as exc:  # noqa: BLE001
            log.warning("Phân tích ảnh hưởng lỗi: %s", exc)
            ctx.warnings.append("Chưa phân tích được ảnh hưởng tới quy tắc tính thuế: bấm 'Chạy lại' để thử lại.")
            return {"loi": str(exc)[:300]}
        n_rules = len(ctx.impact["thay_doi_quy_tac"])
        if n_rules:
            ctx.warnings.append(f"Văn bản quy định {n_rules} giá trị khác quy tắc tính thuế hiện hành: "
                                f"kiểm tra và cập nhật {li.TAX_RULES_FILE} (phần tính thuế không tự đổi theo PDF).")
        return ctx.impact


class PublishStep(Step):
    name, label = "publish", "Nạp vào kho"

    async def run(self, ctx, deps, progress):
        if not ctx.passed:
            return {"da_nap": False, "ly_do": "Truy xuất chưa đạt ngưỡng"}
        await deps.retriever.set_published(ctx.source["id"], True)
        n = await link_amendments(deps, ctx.doc_id, ctx.source["so_hieu"], ctx.meta.get("hieu_luc_tu"), ctx.impact)
        return {"da_nap": True, "so_canh_sua_doi": n}


STEPS: list[Step] = [DetectStep(), ExtractStep(), QualityStep(), MetadataStep(), ChunkStep(), IndexStep(),
                     EvaluateStep(), ImpactStep(), PublishStep()]


class RetryableStepError(RuntimeError):
    """Loi tam thoi (mang, OpenRouter 5xx, timeout OCR...) -> job nen se chay lai pipeline sau backoff."""


def is_retryable(exc: Exception) -> bool:
    """Loi du lieu (ValueError: PDF hong, khong cat duoc doan, LLM tra sai schema) chay lai cung vo ich."""
    return not isinstance(exc, ValueError | KeyError | LookupError)


class LegalIngestionPipeline:
    """Chay trong job nen `legal.ingest` (app/jobs): mat dien / restart giua chung -> job duoc chay lai tu dau
    (cac buoc idempotent: IndexStep xoa index cu cua van ban truoc khi nap)."""

    def __init__(self, container):
        self.c = container

    async def run(self, doc_id: uuid.UUID, final_attempt: bool = True) -> None:
        async with unit_of_work(self.c.sessions) as s:
            doc = await LegalDocumentRepository(s).get(doc_id)
            if doc is None:  # van ban bi xoa khi job dang cho
                log.info("Văn bản %s không còn, bỏ qua job.", doc_id)
                return
            file_name, sha = doc.file_name, doc.sha256
        report = {"steps": [{"name": st.name, "label": st.label, "status": "pending"} for st in STEPS]}
        ctx = Context(doc_id=doc_id, file_name=file_name, sha256=sha,
                      pdf=(UPLOAD_DIR / f"{doc_id}.pdf").read_bytes())
        status = None
        with span("legal.pipeline", input={"doc_id": str(doc_id), "file": file_name}) as root:
            for i, step in enumerate(STEPS):
                current = report["steps"][i]
                current["status"] = "running"
                await self._save(doc_id, report, "dang_xu_ly", ctx.meta)

                async def progress(p: dict, current=current):
                    current["progress"] = p
                    await self._save(doc_id, report, "dang_xu_ly", ctx.meta)

                t0 = time.perf_counter()
                with span(f"legal.{step.name}", input={"buoc": step.label}) as sp:
                    try:
                        current["metrics"] = await step.run(ctx, self.c, progress)
                        current["status"] = "done"
                        sp.update(output={k: v for k, v in current["metrics"].items() if k != "cases"})
                    except Exception as exc:  # buoc loi -> dung pipeline, luu ly do de xem lai
                        log.exception("Pipeline lỗi ở bước %s", step.name)
                        current.update(status="failed", error=str(exc)[:500])
                        sp.update(level="ERROR", status_message=str(exc)[:500])
                        if is_retryable(exc) and not final_attempt:
                            # Con luot thu: giu "dang_xu_ly" de UI hien dang xu ly, job nen chay lai sau backoff
                            current["se_thu_lai"] = True
                            current["duration_s"] = round(time.perf_counter() - t0, 2)
                            await self._save(doc_id, report, "dang_xu_ly", ctx.meta)
                            raise RetryableStepError(f"Bước {step.name}: {exc}") from exc
                        status = "loi"
                current["duration_s"] = round(time.perf_counter() - t0, 2)
                if status == "loi":
                    break
            report["warnings"] = ctx.warnings
            final = status or ("da_nap" if ctx.passed else "can_xem_lai")
            root.update(output={"trang_thai": final, "canh_bao": ctx.warnings})
        await self._save(doc_id, report, final, ctx.meta)

    async def _save(self, doc_id, report: dict, status: str, meta: dict) -> None:
        async with unit_of_work(self.c.sessions) as s:
            doc = await LegalDocumentRepository(s).get(doc_id)
            doc.report, doc.trang_thai = dict(report), status
            for k, v in meta.items():
                setattr(doc, k, v)


async def link_amendments(c, doc_id: uuid.UUID, so_hieu: str, start, impact: dict) -> int:
    """Them canh vao graph sua doi khi van ban duoc nap. Loi khong chan viec nap (tra 0, ghi log)."""
    targets = impact.get("sua_doi_chi_tiet") or []
    if not targets or c.amendments is None:
        return 0
    try:
        return await c.amendments.add_upload(doc_id, so_hieu, start or date.today(), targets)
    except Exception:  # noqa: BLE001
        log.exception("Không thêm được cạnh sửa đổi cho %s", so_hieu)
        return 0


def _vi_ratio(text: str) -> float:
    letters = [c for c in text.lower() if c.isalpha()]
    return sum(1 for c in letters if c in VI_CHARS) / max(len(letters), 1)


def _date(v: str | None) -> date | None:
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        return None
