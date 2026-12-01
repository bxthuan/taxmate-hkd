"""Token bucket + 429 problem+json; kiem tra migration Alembic phu het cac bang trong models (khong DB)."""
import re
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.errors import register_error_handlers
from app.core.ratelimit import RateLimit, RateLimited, TokenBucketLimiter, register_rate_limit_handler
from app.db.models import Base
from app.db.session import BASELINE_TABLES, is_legacy_schema


def test_token_bucket_allows_capacity_then_blocks_and_refills():
    now = [0.0]
    lim = TokenBucketLimiter(capacity=20, per_seconds=60, clock=lambda: now[0])
    assert all(lim.acquire("u1")[0] for _ in range(20))
    ok, wait = lim.acquire("u1")
    assert not ok and wait == pytest.approx(3.0)        # 20 token/60s -> 1 token moi 3s
    assert lim.acquire("u2")[0]                          # user khac co xo rieng
    now[0] = 3.0
    assert lim.acquire("u1")[0] and not lim.acquire("u1")[0]


def test_zero_capacity_means_unlimited():
    lim = TokenBucketLimiter(capacity=0)
    assert all(lim.acquire("u")[0] for _ in range(100))


def test_rate_limited_returns_problem_json_with_retry_after():
    limit = RateLimit("upload", lambda s: 2)
    app = FastAPI()
    register_error_handlers(app)
    register_rate_limit_handler(app)

    @app.post("/x")
    async def x(_: None = Depends(lambda: limit.check("user-1"))):
        return {"ok": True}

    client = TestClient(app)
    assert [client.post("/x").status_code for _ in range(2)] == [200, 200]
    r = client.post("/x")
    assert r.status_code == 429 and r.headers["content-type"] == "application/problem+json"
    assert int(r.headers["retry-after"]) >= 1 and r.json()["status"] == 429
    assert issubclass(RateLimited, Exception)


def test_legacy_schema_detection():
    assert is_legacy_schema({"users", "threads"})
    assert not is_legacy_schema({"users", "alembic_version"})
    assert not is_legacy_schema(set())


def test_every_model_table_has_a_migration():
    versions = Path(__file__).resolve().parents[1] / "alembic" / "versions"
    created = set()
    for f in versions.glob("*.py"):
        created |= set(re.findall(r'create_table\(\s*"(\w+)"', f.read_text(encoding="utf-8")))
    missing = set(Base.metadata.tables) - created
    assert not missing, f"Bảng chưa có migration: {missing} -> alembic revision --autogenerate"
    assert set(BASELINE_TABLES) <= created and "jobs" in created


def test_login_rate_limited_per_ip_and_email():
    from types import SimpleNamespace

    import pytest as _pt

    from app.core.ratelimit import AnonymousRateLimit, RateLimited, TokenBucketLimiter, client_ip
    lim = AnonymousRateLimit("đăng nhập", lambda s: 3)
    lim._limiter = TokenBucketLimiter(3, 60.0)

    def req(ip, xff=""):
        return SimpleNamespace(headers={"x-forwarded-for": xff} if xff else {}, client=SimpleNamespace(host=ip))
    assert client_ip(req("10.0.0.1", "1.2.3.4, 9.9.9.9")) == "9.9.9.9"  # muc cuoi do Caddy them
    for _ in range(3):
        lim.check_request(req("1.1.1.1"))
    with _pt.raises(RateLimited):
        lim.check_request(req("1.1.1.1"))
    lim.check_request(req("2.2.2.2"), "a@x.vn")  # IP khac van vao duoc
    lim.check_request(req("3.3.3.3"), "a@x.vn")
    with _pt.raises(RateLimited):  # cung email tu IP khac: lan thu 4 theo email bi chan
        lim.check_request(req("4.4.4.4"), "A@x.vn")
        lim.check_request(req("5.5.5.5"), "a@x.vn")
