"""Hang doi job: SQL nhan job, backoff/thu lai, vong doi job trong worker (fake session, khong DB)."""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.dialects import postgresql

from app.jobs import queue, worker
from app.jobs.queue import ClaimedJob, after_failure, backoff_seconds, claim_statement, recover_statement
from app.jobs.worker import Handler, JobWorker


def sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect())).upper()


def test_claim_uses_skip_locked_and_returning():
    s = sql(claim_statement("host:1"))
    assert "FOR UPDATE SKIP LOCKED" in s and "RETURNING" in s and "LIMIT" in s
    assert "ATTEMPTS + " in s.replace("JOBS.", "")


def test_recover_statement_owner_clause():
    assert "LOCKED_BY" not in sql(recover_statement(300)).split("WHERE")[1]
    assert "LOCKED_BY" in sql(recover_statement(300, owner="host:1")).split("WHERE")[1]


def test_backoff_grows_and_is_capped():
    assert [backoff_seconds(n) for n in (1, 2, 3)] == [10, 40, 160]
    assert backoff_seconds(10) == 600


def test_after_failure_retries_until_max_attempts():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    assert after_failure(1, 3, now) == ("queued", now + timedelta(seconds=10))
    assert after_failure(2, 3, now) == ("queued", now + timedelta(seconds=40))
    assert after_failure(3, 3, now) == ("failed", None)


# ---------- worker voi fake session ----------

class FakeSession:
    async def commit(self):
        pass

    async def rollback(self):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class FakeContainer:
    sessions = staticmethod(lambda: FakeSession())


def job(attempts=1, max_attempts=3, kind="k"):
    return ClaimedJob(uuid.uuid4(), kind, {"doc_id": "x"}, attempts, max_attempts)


def patch_queue(monkeypatch, claimed):
    finished: list = []

    async def claim(s, wid):
        return claimed.pop(0) if claimed else None

    async def finish(s, j, error=None):
        status = "done" if error is None else after_failure(j.attempts, j.max_attempts, datetime.now(UTC))[0]
        finished.append((j, status, error))
        return status

    monkeypatch.setattr(queue, "claim", claim)
    monkeypatch.setattr(queue, "finish", finish)
    return finished


async def test_worker_success_marks_done(monkeypatch):
    ran = []

    async def run(c, j):
        ran.append(j.payload)
    finished = patch_queue(monkeypatch, [job()])
    w = JobWorker(FakeContainer(), {"k": Handler(run)}, heartbeat_seconds=60)
    assert await w.run_once() is True
    assert ran == [{"doc_id": "x"}] and finished[0][1] == "done"
    assert await w.run_once() is False  # het job


async def test_worker_failure_retries_then_gives_up(monkeypatch):
    gave_up = []

    async def run(c, j):
        raise RuntimeError("OpenRouter 503")

    async def give_up(c, payload, error):
        gave_up.append((payload, error))

    finished = patch_queue(monkeypatch, [job(attempts=1), job(attempts=3)])
    w = JobWorker(FakeContainer(), {"k": Handler(run, give_up)}, heartbeat_seconds=60)
    await w.run_once()
    assert finished[-1][1] == "queued" and "OpenRouter 503" in finished[-1][2] and not gave_up
    await w.run_once()
    assert finished[-1][1] == "failed" and gave_up == [({"doc_id": "x"}, "RuntimeError: OpenRouter 503")]


async def test_unknown_kind_fails_without_crashing(monkeypatch):
    finished = patch_queue(monkeypatch, [job(kind="la", attempts=3)])
    w = JobWorker(FakeContainer(), {}, heartbeat_seconds=60)
    assert await w.run_once() is True
    assert finished[0][1] == "failed" and "LookupError" in finished[0][2]


def test_notify_without_active_worker_is_noop():
    worker._active = None
    worker.notify_workers()


def test_pipeline_retry_classification():
    from app.services.legal_pipeline import is_retryable
    assert is_retryable(RuntimeError("timeout")) and is_retryable(ConnectionError())
    assert not is_retryable(ValueError("Không cắt được đoạn nào"))
