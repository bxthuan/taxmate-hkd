"""Worker job nen chay trong lifespan cua API (N vong lap asyncio song song).

Moi vong lap: nhan job (SKIP LOCKED) -> chay handler theo `kind` (co heartbeat) -> done / thu lai / failed.
Khoi dong va dinh ky: tra job "running" mat heartbeat ve hang doi (restart giua chung khong lam ket job).
"""
import asyncio
import contextlib
import logging
import os
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.tracing import span
from app.db.session import unit_of_work
from app.jobs import queue
from app.jobs.queue import ClaimedJob

log = logging.getLogger(__name__)
RECOVER_EVERY_S = 60
_active: "JobWorker | None" = None


def notify_workers() -> None:
    """Goi sau khi commit job moi: danh thuc worker trong tien trinh nay (khong co worker -> bo qua)."""
    if _active is not None:
        _active.notify()


@dataclass(frozen=True)
class Handler:
    run: Callable[[object, ClaimedJob], Awaitable[None]]
    # Goi khi job het luot thu (failed): cap nhat trang thai nghiep vu, vd van ban -> "loi"
    on_give_up: Callable[[object, dict, str], Awaitable[None]] | None = None


class JobWorker:
    def __init__(self, container, handlers: dict[str, Handler], concurrency: int = 2, poll_seconds: float = 2.0,
                 stale_seconds: int = 300, heartbeat_seconds: int = 30):
        self.c, self.handlers = container, handlers
        self.sessions: async_sessionmaker[AsyncSession] = container.sessions
        self.concurrency, self.poll, self.stale, self.beat = concurrency, poll_seconds, stale_seconds, heartbeat_seconds
        self.worker_id = f"{socket.gethostname()}:{os.getpid()}"
        self._tasks: list[asyncio.Task] = []
        self._wake = asyncio.Event()
        self._recovered = asyncio.Event()  # worker khac cho buoc recover luc khoi dong xong moi nhan job

    def start(self) -> None:
        global _active
        _active = self
        if self.concurrency <= 0:
            log.info("Worker job nền tắt (job_workers=0).")
            return
        self._tasks = [asyncio.create_task(self._loop(i), name=f"job-worker-{i}") for i in range(self.concurrency)]
        log.info("Đã chạy %d worker job nền (%s).", self.concurrency, self.worker_id)

    def notify(self) -> None:
        """Danh thuc worker ngay khi vua enqueue (khong phai doi het chu ky poll)."""
        self._wake.set()

    async def stop(self) -> None:
        global _active
        if _active is self:
            _active = None
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        self._tasks = []

    async def recover(self, at_startup: bool = False) -> int:
        async with unit_of_work(self.sessions) as s:
            rows = await queue.recover(s, self.stale, owner=self.worker_id if at_startup else None)
        for r in rows:
            log.warning("Job %s (%s) mất heartbeat -> %s", r.id, r.kind, r.status)
            if r.status == queue.FAILED:
                await self._give_up(r.kind, r.payload or {}, "Mất heartbeat, hết lượt thử.")
        return len(rows)

    async def run_once(self) -> bool:
        """Nhan va chay toi da mot job. True neu da chay (de vong lap lay tiep ngay)."""
        async with unit_of_work(self.sessions) as s:
            job = await queue.claim(s, self.worker_id)
        if job is None:
            return False
        handler = self.handlers.get(job.kind)
        error: str | None = None
        with span(f"job.{job.kind}", input={"job_id": str(job.id), "payload": job.payload, "lan_thu": job.attempts}) as sp:
            beat = asyncio.create_task(self._heartbeat(job))
            try:
                if handler is None:
                    raise LookupError(f"Không có handler cho job '{job.kind}'")
                await handler.run(self.c, job)
            except asyncio.CancelledError:
                beat.cancel()
                # Tat app giua chung: tra job ve hang doi, khong tinh luot thu. Loi -> recover() xu ly sau.
                with contextlib.suppress(Exception):
                    async with unit_of_work(self.sessions) as s:
                        await queue.release(s, job)
                raise
            except Exception as exc:
                log.exception("Job %s (%s) lỗi ở lần thử %d", job.id, job.kind, job.attempts)
                error = f"{type(exc).__name__}: {exc}"[:2000]
            finally:
                beat.cancel()
            async with unit_of_work(self.sessions) as s:
                status = await queue.finish(s, job, error)
            sp.update(output={"trang_thai": status, "loi": error})
        if status == queue.FAILED:
            await self._give_up(job.kind, job.payload, error or "")
        return True

    async def _give_up(self, kind: str, payload: dict, error: str) -> None:
        h = self.handlers.get(kind)
        if h and h.on_give_up:
            try:
                await h.on_give_up(self.c, payload, error)
            except Exception:
                log.exception("on_give_up lỗi cho job %s", kind)

    async def _heartbeat(self, job: ClaimedJob) -> None:
        while True:
            await asyncio.sleep(self.beat)
            try:
                async with unit_of_work(self.sessions) as s:
                    await queue.heartbeat(s, job.id)
            except Exception as exc:
                log.warning("Heartbeat job %s lỗi: %s", job.id, exc)

    async def _loop(self, idx: int) -> None:
        loop = asyncio.get_running_loop()
        next_recover, first = 0.0, True
        if idx != 0:
            await self._recovered.wait()
        while True:
            try:
                if idx == 0 and loop.time() >= next_recover:
                    try:
                        await self.recover(at_startup=first)
                    finally:
                        first = False
                        self._recovered.set()
                    next_recover = loop.time() + RECOVER_EVERY_S
                if await self.run_once():
                    continue
            except asyncio.CancelledError:
                raise
            except Exception:  # loi DB tam thoi: ghi log, nghi roi thu lai
                log.exception("Vòng lặp worker %d lỗi", idx)
            self._wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=self.poll)
