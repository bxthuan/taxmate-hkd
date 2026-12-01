"""Kho van ban: danh muc, upload PDF -> pipeline RAG (job nen ben vung) -> duyet va nap / xoa. Bo quy tac thue.

Upload / xu ly lai chi ghi ban ghi + job `legal.ingest` vao Postgres trong CUNG transaction; worker (app/jobs)
chay pipeline. Restart API giua chung -> job duoc nhan lai, van ban khong bi ket o "dang_xu_ly".
"""
import hashlib
import uuid

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import authenticated, budget_guard, db_session, require_admin
from app.container import Container, get_container
from app.core.errors import AppError, Conflict, NotFound
from app.core.ratelimit import upload_limit
from app.db.models import LegalDocument, User
from app.jobs import queue
from app.jobs.handlers import LEGAL_INGEST
from app.jobs.worker import notify_workers
from app.repositories.repos import LegalDocumentRepository
from app.services.legal_docs import catalog
from app.services.legal_pipeline import TEXT_DIR, UPLOAD_DIR, link_amendments

router = APIRouter(tags=["legal"], dependencies=[Depends(require_admin)])  # kho van ban: chi admin
public_router = APIRouter(tags=["legal"], dependencies=[Depends(authenticated)])
MAX_PDF = 30 * 1024 * 1024


def _out(d: LegalDocument) -> dict:
    return {"id": str(d.id), "so_hieu": d.so_hieu, "ten": d.ten, "loai": d.loai, "ngay_ban_hanh": d.ngay_ban_hanh,
            "hieu_luc_tu": d.hieu_luc_tu, "hieu_luc_den": d.hieu_luc_den, "file_name": d.file_name,
            "trang_thai": d.trang_thai, "report": d.report, "created_at": d.created_at}


async def _enqueue(s: AsyncSession, c: Container, doc_id: uuid.UUID) -> None:
    """Ghi job cung transaction voi van ban: commit thanh cong thi chac chan co job (khong mat khi restart)."""
    await queue.enqueue(s, LEGAL_INGEST, {"doc_id": str(doc_id)}, max_attempts=c.settings.job_max_attempts)


async def _get(s: AsyncSession, doc_id: uuid.UUID) -> LegalDocument:
    d = await LegalDocumentRepository(s).get(doc_id)
    if not d:
        raise NotFound("Không tìm thấy văn bản.")
    return d


@router.get("/legal-docs")
async def legal_docs(s: AsyncSession = Depends(db_session)):
    return {"he_thong": catalog(), "upload": [_out(d) for d in await LegalDocumentRepository(s).list()]}


@router.post("/legal-docs/uploads", status_code=202, dependencies=[Depends(upload_limit), Depends(budget_guard)])
async def upload(file: UploadFile = File(...), admin: User = Depends(require_admin),
                 s: AsyncSession = Depends(db_session), c: Container = Depends(get_container)):
    """Chi can file PDF; so hieu, ten, ngay hieu luc... do pipeline tu nhan dien tu noi dung."""
    data = await file.read()
    if not data.startswith(b"%PDF"):
        raise AppError("File không phải PDF.")
    if len(data) > MAX_PDF:
        raise AppError("File lớn hơn 30 MB.")
    sha = hashlib.sha256(data).hexdigest()
    repo = LegalDocumentRepository(s)
    if await repo.by_sha(sha):
        raise Conflict("File này đã được upload trước đó.")
    doc = await repo.add(LegalDocument(file_name=file.filename or "van-ban.pdf", sha256=sha, uploaded_by=admin.id))
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    (UPLOAD_DIR / f"{doc.id}.pdf").write_bytes(data)
    await _enqueue(s, c, doc.id)
    await s.commit()  # commit truoc khi bao worker de worker doc duoc ban ghi + job
    notify_workers()
    return _out(doc)


@router.get("/legal-docs/uploads/{doc_id}")
async def detail(doc_id: uuid.UUID, s: AsyncSession = Depends(db_session)):
    return _out(await _get(s, doc_id))


@router.get("/legal-docs/uploads/{doc_id}/text", response_class=PlainTextResponse)
async def text(doc_id: uuid.UUID, s: AsyncSession = Depends(db_session)):
    await _get(s, doc_id)
    path = TEXT_DIR / f"upload-{doc_id}.md"
    if not path.exists():
        raise NotFound("Chưa trích xuất xong văn bản.")
    return path.read_text(encoding="utf-8")


@router.get("/legal-docs/uploads/{doc_id}/file")
async def original(doc_id: uuid.UUID, s: AsyncSession = Depends(db_session)):
    d = await _get(s, doc_id)
    return FileResponse(UPLOAD_DIR / f"{doc_id}.pdf", media_type="application/pdf", filename=d.file_name)


@router.post("/legal-docs/uploads/{doc_id}/reprocess", status_code=202,
             dependencies=[Depends(upload_limit), Depends(budget_guard)])
async def reprocess(doc_id: uuid.UUID, s: AsyncSession = Depends(db_session), c: Container = Depends(get_container)):
    d = await _get(s, doc_id)
    if await queue.has_active(s, LEGAL_INGEST, "doc_id", str(doc_id)):
        raise Conflict("Văn bản đang được xử lý, chờ xong rồi thử lại.")
    if c.amendments is not None:
        await c.amendments.remove_upload(doc_id)
    d.trang_thai, d.report = "dang_xu_ly", {}
    await _enqueue(s, c, doc_id)
    await s.commit()
    notify_workers()
    return _out(d)


@router.post("/legal-docs/uploads/{doc_id}/publish")
async def publish(doc_id: uuid.UUID, s: AsyncSession = Depends(db_session), c: Container = Depends(get_container)):
    """Nap thu cong van ban chua dat nguong truy xuat (nguoi dung chu dong chap nhan)."""
    d = await _get(s, doc_id)
    if d.trang_thai != "can_xem_lai":
        raise AppError("Chỉ nạp thủ công được văn bản ở trạng thái cần xem lại.")
    await c.retriever.set_published(f"upload-{doc_id}", True)
    d.trang_thai = "da_nap"
    impact = next((st.get("metrics") or {} for st in (d.report or {}).get("steps", []) if st.get("name") == "impact"), {})
    await link_amendments(c, d.id, d.so_hieu, d.hieu_luc_tu, impact)
    await s.commit()
    return _out(d)


@router.delete("/legal-docs/uploads/{doc_id}", status_code=204)
async def delete(doc_id: uuid.UUID, s: AsyncSession = Depends(db_session), c: Container = Depends(get_container)):
    d = await _get(s, doc_id)
    if c.amendments is not None:
        await c.amendments.remove_upload(doc_id)
    await c.retriever.delete_doc(f"upload-{doc_id}")
    for p in (UPLOAD_DIR / f"{doc_id}.pdf", TEXT_DIR / f"upload-{doc_id}.md"):
        p.unlink(missing_ok=True)
    await LegalDocumentRepository(s).delete(d)


@public_router.get("/tax-rules")
async def tax_rules(c: Container = Depends(get_container)):
    return [{"id": r.id, "ten": r.ten, "hieu_luc_tu": r.hieu_luc_tu, "hieu_luc_den": r.hieu_luc_den,
             "nguong_mien_thue": r.nguong_mien_thue, "can_cu": r.can_cu} for r in c.rules.all()]


@public_router.get("/legal-docs/amendments")
async def amendments(c: Container = Depends(get_container)):
    """Graph sua doi: moi canh = Dieu nao cua van ban nao bi sua boi van ban nao, tu ngay nao."""
    return c.amendments.all() if c.amendments is not None else []
