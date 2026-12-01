"""Ho so ho, so sach (doanh thu / chi phi), OCR chung tu, to khai."""
import asyncio
import json
import logging
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, budget_guard, current_user, db_session
from app.api.schemas import EntryPatch, ExpenseIn, HouseholdIn, HouseholdOut, RevenueIn
from app.container import Container, get_container
from app.core.errors import AppError, NotFound, describe_llm_error
from app.core.ratelimit import upload_limit
from app.domain.tax.deductible import DEFAULT_NGUONG_KHONG_TIEN_MAT
from app.repositories.repos import LedgerRepository, TaxFormRepository
from app.services import tax_form_doc, tax_form_pdf
from app.services.ledger import LedgerService
from app.services.ledger_entries import LedgerEntryService
from app.services.ocr import OcrService, pdf_text_pages
from app.services.receipts import OCR_MIME, ReceiptService, sniff_mime

router = APIRouter(tags=["household"])
log = logging.getLogger(__name__)



def _out(h) -> HouseholdOut:
    mst = f"••••••{h.mst[-4:]}" if h.mst else None
    return HouseholdOut(ten_ho=h.ten_ho, mst_masked=mst, nhom_nganh=h.nhom_nganh, dia_ban=h.dia_ban,
                        ky_ke_khai=h.ky_ke_khai, phuong_phap_tncn=h.phuong_phap_tncn,
                        nam_chon_phuong_phap=h.nam_chon_phuong_phap)


@router.get("/household", response_model=HouseholdOut)
async def get_household(me: CurrentUser = Depends(current_user)):
    return _out(me.household)


@router.put("/household", response_model=HouseholdOut)
async def update_household(body: HouseholdIn, me: CurrentUser = Depends(current_user)):
    h = me.household
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(h, k, v)
    if body.phuong_phap_tncn and not h.nam_chon_phuong_phap:
        h.nam_chon_phuong_phap = date.today().year
    return _out(h)


@router.get("/ledger/summary")
async def ledger_summary(nam: int, me: CurrentUser = Depends(current_user), s: AsyncSession = Depends(db_session),
                         c: Container = Depends(get_container)):
    return await LedgerService(s, me.household.id, c.rules).summary(nam)


def _receipts(s: AsyncSession, me: CurrentUser, c: Container) -> ReceiptService:
    return ReceiptService(s, me.household.id, c.settings)


def _entries(s: AsyncSession, me: CurrentUser, c: Container) -> LedgerEntryService:
    return LedgerEntryService(s, me.household.id, c.settings, c.rules)


@router.post("/ledger/revenues", status_code=201)
async def add_revenues(rows: list[RevenueIn], me: CurrentUser = Depends(current_user),
                       s: AsyncSession = Depends(db_session), c: Container = Depends(get_container)):
    await _entries(s, me, c).add_revenues(rows)
    return {"saved": len(rows)}


@router.post("/ledger/expenses", status_code=201)
async def add_expenses(rows: list[ExpenseIn], me: CurrentUser = Depends(current_user),
                       s: AsyncSession = Depends(db_session), c: Container = Depends(get_container)):
    entries = await _entries(s, me, c).add_expenses(rows)
    return {"saved": len(rows), "khong_duoc_tru": sum(1 for e in entries if not e.hop_le)}


@router.get("/ledger/entries")
async def ledger_entries(loai: Literal["doanh_thu", "chi_phi"], nam: int = Query(ge=2000, le=2100),
                         limit: int = Query(200, ge=1, le=500), me: CurrentUser = Depends(current_user),
                         s: AsyncSession = Depends(db_session), c: Container = Depends(get_container)):
    """Cac dong da luu trong so cua ho (man hinh Chung tu). Tong tien / so khoan tinh tren ca nam, khong bi cat."""
    out = await LedgerRepository(s, me.household.id, c.rules).entries(loai, date(nam, 1, 1), date(nam, 12, 31),
                                                                       limit=limit, with_id=True)
    try:  # nguong dang ap dung, de giao dien bao truoc khi luu (danh gia chinh thuc van o backend)
        out["nguong_thanh_toan_khong_tien_mat"] = c.rules.for_date(
            min(date.today(), date(nam, 12, 31))).nguong_thanh_toan_khong_tien_mat
    except LookupError:
        out["nguong_thanh_toan_khong_tien_mat"] = DEFAULT_NGUONG_KHONG_TIEN_MAT
    return out


@router.patch("/ledger/{loai}/{entry_id}")
async def update_ledger_entry(loai: Literal["doanh_thu", "chi_phi"], entry_id: uuid.UUID, body: EntryPatch,
                              me: CurrentUser = Depends(current_user), s: AsyncSession = Depends(db_session),
                              c: Container = Depends(get_container)):
    e, updated = await _entries(s, me, c).update(loai, entry_id, body)
    return {"id": str(e.id), "updated": updated}


@router.delete("/ledger/{loai}/{entry_id}", status_code=204)
async def delete_ledger_entry(loai: Literal["doanh_thu", "chi_phi"], entry_id: uuid.UUID,
                              me: CurrentUser = Depends(current_user), s: AsyncSession = Depends(db_session),
                              c: Container = Depends(get_container)):
    await _entries(s, me, c).delete(loai, entry_id)


# --- File chung tu: di theo dong so; moi ho chi tai / xem / xoa file cua chinh minh (app/services/receipts.py) ---
@router.post("/ledger/{loai}/{entry_id}/receipt", dependencies=[Depends(upload_limit)])
async def attach_receipt(loai: Literal["doanh_thu", "chi_phi"], entry_id: uuid.UUID, file: UploadFile = File(...),
                         me: CurrentUser = Depends(current_user), s: AsyncSession = Depends(db_session),
                         c: Container = Depends(get_container)):
    """Dinh kem / thay file chung tu (anh hoac PDF hoa don dien tu) cho MOT dong, khong doc bang AI.
    Tai file + gan + xoa file cu nam trong cung mot giao dich."""
    e = await LedgerRepository(s, me.household.id).get_entry(loai, entry_id)
    if e is None:
        raise NotFound("Không tìm thấy dòng này trong sổ của hộ.")
    store = _receipts(s, me, c)
    r = await store.save(await file.read(c.settings.receipts_max_mb * 1024 * 1024 + 1), file.filename)
    old, e.receipt_id = e.receipt_id, r.id
    await s.flush()
    await store.delete_if_unused(old)
    return {"id": str(e.id), "receipt_id": str(r.id), "mime": r.mime}


@router.get("/receipts/{receipt_id}/file")
async def receipt_file(receipt_id: uuid.UUID, me: CurrentUser = Depends(current_user),
                       s: AsyncSession = Depends(db_session), c: Container = Depends(get_container)):
    store = _receipts(s, me, c)
    r = await store.get(receipt_id)  # ho khac -> 404
    p = store.path(r)
    if not p.is_file():
        raise NotFound("File chứng từ không còn trên máy chủ.")
    return FileResponse(p, media_type=r.mime, headers={
        "Content-Disposition": f'inline; filename="{r.id}{p.suffix}"',
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
        "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"})


@router.delete("/receipts/{receipt_id}", status_code=204)
async def delete_receipt(receipt_id: uuid.UUID, me: CurrentUser = Depends(current_user),
                         s: AsyncSession = Depends(db_session), c: Container = Depends(get_container)):
    """Bo anh vua tai khi chu ho bam Huy (chua luu dong nao). File dang gan voi dong so thi khong xoa o day."""
    store = _receipts(s, me, c)
    await store.get(receipt_id)  # ho khac -> 404
    if not await store.delete_if_unused(receipt_id):
        raise AppError("File đang gắn với dòng sổ: hãy gỡ file trong chi tiết dòng.")


@router.post("/documents/ocr", dependencies=[Depends(upload_limit), Depends(budget_guard)])
async def ocr_document(file: UploadFile = File(...), nam: int = Form(...), me: CurrentUser = Depends(current_user),
                       s: AsyncSession = Depends(db_session), c: Container = Depends(get_container)):
    """Luu file vao kho chung tu cua ho TRUOC, roi doc. Anh: model doc anh. PDF co lop chu (hoa don dien tu): doc
    chu mien phi + model van ban re tach dong. PDF ban scan: ve trang thanh anh roi model doc anh. Doc loi van giu
    file (tra receipt_id va loi_doc_anh) de chu ho nhap tay va gan file vao dong, khong phai tai lai."""
    data = await file.read(c.settings.receipts_max_mb * 1024 * 1024 + 1)
    mime = sniff_mime(data)
    if mime not in OCR_MIME:
        raise AppError("Đọc tự động nhận ảnh JPG, PNG, WEBP hoặc file PDF.")
    if mime == "application/pdf":
        await asyncio.to_thread(pdf_text_pages, data)  # PDF hong / co mat khau: bao loi ngay, khong luu file
    r = await _receipts(s, me, c).save(data, file.filename)
    receipt = {"receipt_id": str(r.id)}
    try:
        svc = OcrService(c.llm)
        out = await (svc.read_pdf(data, nam) if mime == "application/pdf" else svc.read(data, r.mime, nam))
        return {**out, **receipt, "loi_doc_anh": None}
    except AppError as exc:
        return {"loai": None, "rows": [], "tong_cac_dong": 0, "tong_ghi_tren_so": None, "canh_bao_tong": None,
                "so_dong_can_kiem_tra": 0, **receipt, "loi_doc_anh": exc.detail}
    except Exception as exc:
        log.warning("Đọc ảnh chứng từ lỗi: %s", exc)
        known = describe_llm_error(exc)
        msg = known[1] if known else "Model đọc ảnh gặp lỗi. Ảnh đã được lưu, bạn có thể nhập tay rồi gắn ảnh."
        return {"loai": None, "rows": [], "tong_cac_dong": 0, "tong_ghi_tren_so": None, "canh_bao_tong": None,
                "so_dong_can_kiem_tra": 0, **receipt, "loi_doc_anh": msg}


@router.get("/forms")
async def list_forms(me: CurrentUser = Depends(current_user), s: AsyncSession = Depends(db_session)):
    forms = await TaxFormRepository(s, me.household.id).list()
    return [{"id": str(f.id), "mau": f.mau, "nam": f.nam, "quy": f.quy, "phuong_phap": f.phuong_phap,
             "doanh_thu": f.doanh_thu, "thue_gtgt": f.thue_gtgt, "thue_tncn": f.thue_tncn,
             "trang_thai": f.trang_thai, "created_at": f.created_at} for f in forms]


async def _own_form(s: AsyncSession, me: CurrentUser, form_id: uuid.UUID):
    f = await TaxFormRepository(s, me.household.id).get(form_id)  # ho khac -> khong thay
    if not f:
        raise NotFound("Không tìm thấy tờ khai.")
    return f


@router.get("/forms/{form_id}")
async def form_preview(form_id: uuid.UUID, me: CurrentUser = Depends(current_user),
                       s: AsyncSession = Depends(db_session)):
    """Noi dung to khai theo bo cuc Mau 01/CNKD (TT 50/2026/TT-BTC) de xem truoc; cung nguon voi file PDF."""
    return tax_form_doc.build(await _own_form(s, me, form_id), me.household)


@router.get("/forms/{form_id}/pdf")
async def form_pdf(form_id: uuid.UUID, me: CurrentUser = Depends(current_user), s: AsyncSession = Depends(db_session)):
    f = await _own_form(s, me, form_id)
    data = await asyncio.to_thread(tax_form_pdf.render, tax_form_doc.build(f, me.household))  # dung CPU: khong chan loop
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="to-khai-01CNKD-Q{f.quy}-{f.nam}.pdf"',
        "Cache-Control": "private, no-store"})


@router.get("/forms/{form_id}/export")
async def export_form(form_id: uuid.UUID, me: CurrentUser = Depends(current_user),
                      s: AsyncSession = Depends(db_session)):
    f = await _own_form(s, me, form_id)
    body = {"mau": f.mau, "ky": f"Q{f.quy}/{f.nam}", "ten_ho": me.household.ten_ho, "mst": me.household.mst,
            "phuong_phap_tncn": f.phuong_phap, "doanh_thu": f.doanh_thu, "thue_gtgt": f.thue_gtgt,
            "thue_tncn": f.thue_tncn,
            "ghi_chu": "Bản nháp do TaxMate HKD lập; chủ hộ tự kiểm tra và nộp trên cổng thuế điện tử."}
    return Response(json.dumps(body, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="to-khai-Q{f.quy}-{f.nam}.json"'})
