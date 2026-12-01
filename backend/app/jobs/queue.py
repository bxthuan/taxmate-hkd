"""Hang doi job ben vung tren Postgres (bang `jobs`), khong can broker rieng.

    enqueue()  : them job trong CUNG transaction voi du lieu nghiep vu (vd ban ghi legal_documents) -> nguyen tu.
    claim()    : UPDATE ... WHERE id = (SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING -> moi job chi
                 mot worker nhan, ke ca khi chay nhieu tien trinh API.
    finish()   : done, hoac thu lai sau backoff (10s, 40s, ...) den max_attempts roi failed.
    recover()  : job "running" mat heartbeat qua job_stale_seconds (tien trinh chet / restart) -> queued lai.
"""
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Update, case, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Job

QUEUED, RUNNING, DONE, FAILED = "queued", "running", "done", "failed"
BACKOFF_BASE_S, BACKOFF_MAX_S = 10, 600


@dataclass(frozen=True)
class ClaimedJob:
    id: uuid.UUID
    kind: str
    payload: dict
    attempts: int
    max_attempts: int


def backoff_seconds(attempts: int, base: int = BACKOFF_BASE_S, cap: int = BACKOFF_MAX_S) -> int:
    """Luy thua 4: lan 1 loi -> 10s, lan 2 -> 40s, lan 3 -> 160s ... toi da cap."""
    return min(cap, base * 4 ** max(attempts - 1, 0))


def after_failure(attempts: int, max_attempts: int, now: datetime) -> tuple[str, datetime | None]:
    """Trang thai sau mot lan chay loi: (queued, run_after) neu con luot, (failed, None) neu het."""
    if attempts >= max_attempts:
        return FAILED, None
    return QUEUED, now + timedelta(seconds=backoff_seconds(attempts))


def claim_statement(worker_id: str) -> Update:
    """Cau lenh nhan job (tach rieng de test SQL sinh ra co FOR UPDATE SKIP LOCKED)."""
    nxt = (select(Job.id)
           .where(Job.status == QUEUED, Job.run_after <= func.now())
           .order_by(Job.run_after, Job.created_at)
           .limit(1)
           .with_for_update(skip_locked=True)
           .scalar_subquery())
    return (update(Job)
            .where(Job.id == nxt)
            .values(status=RUNNING, locked_at=func.now(), locked_by=worker_id, attempts=Job.attempts + 1,
                    updated_at=func.now())
            .returning(Job.id, Job.kind, Job.payload, Job.attempts, Job.max_attempts))


def recover_statement(stale_seconds: int, owner: str | None = None) -> Update:
    """Job running qua han heartbeat -> queued (con luot) hoac failed (het luot).

    owner: khi khoi dong, job con khoa boi CHINH worker_id nay (hostname:pid cua lan chay truoc, vd container
    restart) chac chan da chet -> tra ve ngay, khong doi het stale_seconds."""
    stale = Job.locked_at < func.now() - timedelta(seconds=stale_seconds)
    if owner is not None:
        stale = or_(stale, Job.locked_by == owner)
    return (update(Job)
            .where(Job.status == RUNNING, stale)
            .values(status=case((Job.attempts >= Job.max_attempts, FAILED), else_=QUEUED),
                    locked_at=None, locked_by=None, run_after=func.now(),
                    error=func.coalesce(Job.error, "Worker mất kết nối (restart?) khi đang chạy job."),
                    updated_at=func.now())
            .returning(Job.id, Job.kind, Job.payload, Job.status))


async def enqueue(s: AsyncSession, kind: str, payload: dict, max_attempts: int = 3,
                  delay_seconds: float = 0) -> Job:
    job = Job(kind=kind, payload=payload, max_attempts=max_attempts, status=QUEUED)
    if delay_seconds:
        job.run_after = datetime.now(UTC) + timedelta(seconds=delay_seconds)
    s.add(job)
    await s.flush()
    return job


async def has_active(s: AsyncSession, kind: str, key: str, value: str) -> bool:
    """Da co job cung loai, cung payload[key] dang cho / dang chay? (tranh chay trung khi bam Xu ly lai)."""
    return await s.scalar(select(func.count()).select_from(Job).where(
        Job.kind == kind, Job.status.in_((QUEUED, RUNNING)), Job.payload[key].as_string() == value)) > 0


async def claim(s: AsyncSession, worker_id: str) -> ClaimedJob | None:
    row = (await s.execute(claim_statement(worker_id))).first()
    return ClaimedJob(row.id, row.kind, row.payload or {}, row.attempts, row.max_attempts) if row else None


async def heartbeat(s: AsyncSession, job_id: uuid.UUID) -> None:
    await s.execute(update(Job).where(Job.id == job_id, Job.status == RUNNING).values(locked_at=func.now()))


async def finish(s: AsyncSession, job: ClaimedJob, error: str | None = None) -> str:
    """Ghi ket qua mot lan chay. Tra ve trang thai moi."""
    if error is None:
        status, run_after = DONE, None
    else:
        status, run_after = after_failure(job.attempts, job.max_attempts, datetime.now(UTC))
    values: dict = {"status": status, "locked_at": None, "locked_by": None, "error": error, "updated_at": func.now()}
    if run_after is not None:
        values["run_after"] = run_after
    await s.execute(update(Job).where(Job.id == job.id).values(**values))
    return status


async def release(s: AsyncSession, job: ClaimedJob) -> None:
    """Tra job dang chay ve hang doi (tat app giua chung) va hoan lai luot thu."""
    await s.execute(update(Job).where(Job.id == job.id, Job.status == RUNNING).values(
        status=QUEUED, attempts=Job.attempts - 1, locked_at=None, locked_by=None, updated_at=func.now()))


async def recover(s: AsyncSession, stale_seconds: int, owner: str | None = None) -> list:
    return list((await s.execute(recover_statement(stale_seconds, owner))).all())
