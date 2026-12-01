"""Cac loai job nen. Them loai moi = them mot Handler vao HANDLERS (Open/Closed)."""
import uuid

from app.db.session import unit_of_work
from app.jobs.queue import ClaimedJob
from app.jobs.worker import Handler
from app.repositories.repos import LegalDocumentRepository

LEGAL_INGEST = "legal.ingest"


async def _legal_ingest(c, job: ClaimedJob) -> None:
    from app.services.legal_pipeline import LegalIngestionPipeline  # import tre: tranh vong import
    await LegalIngestionPipeline(c).run(uuid.UUID(job.payload["doc_id"]),
                                        final_attempt=job.attempts >= job.max_attempts)


async def _legal_give_up(c, payload: dict, error: str) -> None:
    """Het luot thu: van ban khong duoc ket o "dang_xu_ly" (UI hien loi + nut Xu ly lai)."""
    async with unit_of_work(c.sessions) as s:
        doc = await LegalDocumentRepository(s).get(uuid.UUID(payload["doc_id"]))
        if doc and doc.trang_thai == "dang_xu_ly":
            doc.trang_thai = "loi"
            doc.report = {**(doc.report or {}), "job_error": error[:500]}


HANDLERS: dict[str, Handler] = {LEGAL_INGEST: Handler(_legal_ingest, _legal_give_up)}
