"""Doc chung tu (anh, PDF co lop chu, PDF ban scan) qua OpenRouter, sau do KIEM TRA BANG LUAT.

PDF co lop chu (hoa don dien tu) doc chu bang pypdf, roi LUON goi model VAN BAN re (model_main) tach dong: chinh xac
hon tach bang quy tac vi mau hoa don moi nha cung cap trinh bay khac nhau. Khong ve thanh anh, khong dung model doc
anh. PDF ban scan moi ve trang thanh anh (pypdfium2) va dung model doc anh.

Khong dung "do tin cay" do model tu bao (khong dang tin). Dong nghi sai duoc danh dau bang
luat: so tien khong hop le, ngay ngoai ky, tong cac dong lech tong ghi tren so.
"""
import asyncio
import base64
import io
import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.core.errors import AppError
from app.domain.tax.methods import vn_number
from app.services.llm import LLMFactory


class OcrRow(BaseModel):
    ngay: str = Field(description="Ngày dạng YYYY-MM-DD; nếu sổ chỉ ghi ngày/tháng thì dùng năm được cung cấp")
    mo_ta: str = Field(description="Nội dung dòng, ví dụ 'bán lẻ'")
    so_tien: int | None = Field(description="Số tiền VND, null nếu không đọc được")
    khong_ro: bool = Field(description="true nếu có ký tự không đọc rõ trong dòng này")
    so_hoa_don: str | None = Field(None, description="Số hóa đơn (kèm ký hiệu nếu có), null nếu ảnh không có")
    nguoi_ban: str | None = Field(None, description="Tên người bán / đơn vị bán, null nếu không có")
    mst_nguoi_ban: str | None = Field(None, description="Mã số thuế người bán (10 hoặc 13 chữ số), null nếu không có")
    hinh_thuc_thanh_toan: Literal["tien_mat", "chuyen_khoan", "the", "vi_dien_tu"] | None = Field(
        None, description="Hình thức thanh toán ghi trên chứng từ (TM = tien_mat, CK = chuyen_khoan); null nếu không ghi")


class OcrResult(BaseModel):
    loai: str = Field(description="'doanh_thu' hoặc 'chi_phi'")
    rows: list[OcrRow]
    tong_ghi_tren_so: int | None = Field(description="Tổng cộng ghi trên chứng từ, null nếu không có")


PROMPT = ("Đọc chứng từ kinh doanh trong ảnh (sổ bán hàng hoặc hóa đơn) của hộ kinh doanh Việt Nam. "
          "Trích từng dòng tiền. Không đoán số: chữ số không đọc được thì đặt khong_ro=true và ghi số gần nhất "
          "đọc được. Hóa đơn mua vào: một dòng cho cả hóa đơn (số tiền = tổng thanh toán), điền số hóa đơn, người "
          "bán, mã số thuế người bán, hình thức thanh toán nếu có trên ảnh; không có thì để null, không suy đoán. "
          "Năm mặc định: {nam}. Chỉ trả dữ liệu, không giải thích.")


TEXT_PROMPT = ("Dưới đây là CHỮ trích từ file PDF chứng từ kinh doanh (hóa đơn điện tử, sổ bán hàng hoặc bảng kê) của hộ "
               "kinh doanh Việt Nam. Trích từng dòng tiền theo đúng chữ, không đoán: thiếu thì để null. Hóa đơn: một dòng "
               "cho cả hóa đơn (số tiền = tổng thanh toán), điền số hóa đơn, người bán, mã số thuế người bán, hình thức "
               "thanh toán nếu có. Năm mặc định: {nam}. Chỉ trả dữ liệu, không giải thích.\n\n<chung_tu>\n{text}\n</chung_tu>")
MAX_PDF_PAGES = 3          # hoa don / so thuong 1-2 trang; gioi han chi phi va thoi gian
MAX_TEXT_CHARS = 12_000    # chu gui model van ban (~3-4 nghin token)
MIN_TEXT_CHARS = 40        # moi trang: it hon -> coi la ban scan
MIN_VI_RATIO = 0.03        # font loi ma hoa thuong mat dau -> coi la ban scan
VI_CHARS = set("ăâđêôơưáàảãạắằẳẵặấầẩẫậéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ")


def has_text_layer(pages: list[str]) -> bool:
    """PDF co lop chu dung duoc (hoa don dien tu) -> doc chu, khong can model doc anh."""
    if not pages:
        return False
    text = "".join(pages)
    letters = [c for c in text.lower() if c.isalpha()]
    vi = sum(1 for c in letters if c in VI_CHARS) / max(len(letters), 1)
    bad = text.count("�") + text.count("(cid:")
    return (len(text.strip()) / len(pages) >= MIN_TEXT_CHARS and any(ch.isdigit() for ch in text)
            and vi >= MIN_VI_RATIO and bad <= len(text) * 0.02)


def pdf_text_pages(data: bytes) -> tuple[list[str], int]:
    """(chu cua toi da MAX_PDF_PAGES trang dau, tong so trang). Khong goi mang, khong ton phi."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise AppError("File PDF có mật khẩu: hãy bỏ mật khẩu rồi tải lại.")
        pages = [(p.extract_text() or "") for p in reader.pages[:MAX_PDF_PAGES]]
        return pages, len(reader.pages)
    except (PdfReadError, ValueError, KeyError) as exc:
        raise AppError("Không đọc được file PDF (file hỏng hoặc không đúng định dạng).") from exc


def pdf_page_images(data: bytes, n: int) -> list[bytes]:
    """Ban scan: ve n trang dau thanh JPEG (~150 dpi) de model doc anh."""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(data)
    try:
        out = []
        for i in range(min(n, len(pdf))):
            img = pdf[i].render(scale=150 / 72).to_pil().convert("RGB")
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=85)
            out.append(buf.getvalue())
        return out
    finally:
        pdf.close()


class OcrService:
    def __init__(self, llm: LLMFactory):
        self.model = llm.chat("vision", streaming=False).with_structured_output(OcrResult, method="function_calling")
        self.text_model = llm.chat("main", streaming=False).with_structured_output(OcrResult, method="function_calling")

    async def _vision(self, image: bytes, mime: str, nam: int) -> OcrResult:
        b64 = base64.b64encode(image).decode()
        return await self.model.ainvoke([{"role": "user", "content": [
            {"type": "text", "text": PROMPT.format(nam=nam)},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ]}])

    async def read(self, image: bytes, mime: str, nam: int) -> dict:
        return {**validate(await self._vision(image, mime, nam), nam), "cach_doc": "anh"}

    async def read_pdf(self, data: bytes, nam: int) -> dict:
        """PDF co lop chu: doc chu (mien phi) roi nho model VAN BAN re tach dong. Ban scan: ve trang thanh anh roi
        dung model doc anh. Toi da MAX_PDF_PAGES trang dau."""
        pages, total = await asyncio.to_thread(pdf_text_pages, data)
        note = f"File có {total} trang, chỉ đọc {MAX_PDF_PAGES} trang đầu." if total > MAX_PDF_PAGES else None
        if has_text_layer(pages):
            text = "\n\n".join(f"--- Trang {i + 1} ---\n{p.strip()}" for i, p in enumerate(pages))[:MAX_TEXT_CHARS]
            result = await self.text_model.ainvoke([("user", TEXT_PROMPT.format(nam=nam, text=text))])
            return {**validate(result, nam), "cach_doc": "chu_pdf", "ghi_chu": note}
        images = await asyncio.to_thread(pdf_page_images, data, MAX_PDF_PAGES)
        if not images:
            raise AppError("File PDF không có trang nào.")
        parts = [await self._vision(img, "image/jpeg", nam) for img in images]
        merged = OcrResult(loai=parts[0].loai, rows=[r for p in parts for r in p.rows],
                           tong_ghi_tren_so=parts[0].tong_ghi_tren_so if len(parts) == 1 else None)
        return {**validate(merged, nam), "cach_doc": "anh_pdf_scan", "ghi_chu": note}


def merge_invoices(result: OcrResult) -> OcrResult:
    """Model doi khi tach hoa don thanh tung dong hang du da dan. Thue (Dieu 6) tinh theo LAN THANH TOAN, nen gop cac
    dong cung so hoa don thanh mot dong; mot hoa don duy nhat co 'tong cong thanh toan' -> dung tong do (gom thue)."""
    groups: dict[str, list[OcrRow]] = {}
    for r in result.rows:
        if r.so_hoa_don:
            groups.setdefault("".join(ch for ch in r.so_hoa_don.upper() if ch.isalnum()), []).append(r)
    if not any(len(g) > 1 for g in groups.values()):
        return result
    merged, done = [], set()
    for r in result.rows:
        key = "".join(ch for ch in (r.so_hoa_don or "").upper() if ch.isalnum())
        if not key or len(groups[key]) == 1:
            merged.append(r)
            continue
        if key in done:
            continue
        done.add(key)
        g = groups[key]
        amounts = [x.so_tien for x in g]
        total = None if any(a is None for a in amounts) else sum(amounts)
        if len(groups) == 1 and result.tong_ghi_tren_so and len(result.rows) == len(g):
            total = result.tong_ghi_tren_so  # tong cong thanh toan tren hoa don (da gom thue GTGT)
        merged.append(g[0].model_copy(update={
            "mo_ta": "; ".join(x.mo_ta for x in g if x.mo_ta)[:255], "so_tien": total,
            "khong_ro": any(x.khong_ro for x in g),
            "hinh_thuc_thanh_toan": next((x.hinh_thuc_thanh_toan for x in g if x.hinh_thuc_thanh_toan), None)}))
    return result.model_copy(update={"rows": merged})


def validate(result: OcrResult, nam: int) -> dict:
    result = merge_invoices(result)
    rows = []
    for r in result.rows:
        issues = []
        if r.khong_ro:
            issues.append("Ký tự không đọc được trên ảnh")
        if r.so_tien is None or r.so_tien <= 0:
            issues.append("Số tiền không hợp lệ")
        try:
            if date.fromisoformat(r.ngay).year != nam:
                issues.append("Ngày ngoài năm tính thuế")
        except ValueError:
            issues.append("Ngày sai định dạng")
        if r.mst_nguoi_ban:
            mst = re.sub(r"[\s.]", "", r.mst_nguoi_ban)
            if re.fullmatch(r"\d{13}", mst):
                mst = f"{mst[:10]}-{mst[10:]}"
            if re.fullmatch(r"\d{10}(-\d{3})?", mst):
                r.mst_nguoi_ban = mst
            else:
                issues.append("Mã số thuế người bán sai định dạng (cần 10 hoặc 13 chữ số)")
                r.mst_nguoi_ban = None
        rows.append({**r.model_dump(), "issues": issues})
    total = sum(r.so_tien or 0 for r in result.rows)
    summary_issue = None
    if result.tong_ghi_tren_so is not None and result.tong_ghi_tren_so != total:
        stated = vn_number(result.tong_ghi_tren_so)
        summary_issue = f"Tổng các dòng ({vn_number(total)}) lệch tổng ghi trên sổ ({stated})"
    return {"loai": result.loai, "rows": rows, "tong_cac_dong": total,
            "tong_ghi_tren_so": result.tong_ghi_tren_so, "canh_bao_tong": summary_issue,
            "so_dong_can_kiem_tra": sum(1 for r in rows if r["issues"]) + (1 if summary_issue else 0)}
