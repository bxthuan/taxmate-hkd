"""Gioi han tan suat API theo user: token bucket trong tien trinh, khong phu thuoc thu vien ngoai.

Moi user co mot "xo" `capacity` token, nap lai deu `capacity` token / `per_seconds` giay. Moi request ton 1 token;
het token -> 429 application/problem+json kem header Retry-After.

Dung trong route (FastAPI dependency):
    upload_limit = RateLimit("upload", lambda s: s.rate_limit_uploads_per_minute)

    @router.post("/x")
    async def x(_: None = Depends(upload_limit)): ...

Gioi han nay ap dung cho MOT tien trinh API; chay nhieu replica thi can kho chung (Redis) - ghi chu cho ban scale.
"""
import math
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, FastAPI, Request

from app.api.deps import authenticated
from app.core.config import Settings, get_settings
from app.core.errors import AppError, problem
from app.db.models import User


class RateLimited(AppError):
    status, title = 429, "Quá nhiều yêu cầu"

    def __init__(self, detail: str, retry_after: float):
        super().__init__(detail)
        self.retry_after = max(1, math.ceil(retry_after))


@dataclass
class _Bucket:
    tokens: float
    updated: float


class TokenBucketLimiter:
    def __init__(self, capacity: int, per_seconds: float = 60.0, clock: Callable[[], float] = time.monotonic,
                 max_keys: int = 10_000):
        self.capacity, self.rate, self.clock, self.max_keys = capacity, capacity / per_seconds, clock, max_keys
        self._buckets: OrderedDict[str, _Bucket] = OrderedDict()

    def acquire(self, key: str, cost: float = 1.0) -> tuple[bool, float]:
        """(duoc phep?, so giay can doi neu bi tu choi). capacity <= 0 nghia la khong gioi han."""
        if self.capacity <= 0:
            return True, 0.0
        now = self.clock()
        b = self._buckets.get(key)
        if b is None:
            b = self._buckets[key] = _Bucket(float(self.capacity), now)
            if len(self._buckets) > self.max_keys:  # chan ro ri bo nho: bo user lau khong goi
                self._buckets.popitem(last=False)
        self._buckets.move_to_end(key)
        b.tokens = min(self.capacity, b.tokens + (now - b.updated) * self.rate)
        b.updated = now
        if b.tokens >= cost:
            b.tokens -= cost
            return True, 0.0
        return False, (cost - b.tokens) / self.rate


class RateLimit:
    """FastAPI dependency: gioi han theo user dang nhap. Moi ten (`name`) mot bo dem rieng."""

    def __init__(self, name: str, capacity: Callable[[Settings], int], per_seconds: float = 60.0):
        self.name, self._capacity, self.per_seconds = name, capacity, per_seconds
        self._limiter: TokenBucketLimiter | None = None

    @property
    def limiter(self) -> TokenBucketLimiter:
        if self._limiter is None:  # tao tre: doc Settings luc chay (test doi duoc cau hinh)
            self._limiter = TokenBucketLimiter(self._capacity(get_settings()), self.per_seconds)
        return self._limiter

    def check(self, key: str) -> None:
        ok, wait = self.limiter.acquire(key)
        if not ok:
            raise RateLimited(f"Bạn đã gửi quá nhiều yêu cầu ({self.name}). Thử lại sau {math.ceil(wait)} giây.", wait)

    async def __call__(self, user: User = Depends(authenticated)) -> None:
        self.check(str(user.id))


def client_ip(request) -> str:
    """IP nguoi goi. Sau Caddy (deploy production) lay muc CUOI cua X-Forwarded-For: Caddy ghi de header do client
    gui len va them IP that vao cuoi, nen muc cuoi khong gia mao duoc."""
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


class AnonymousRateLimit(RateLimit):
    """Gioi han cho endpoint chua dang nhap (dang nhap, dang ky): theo IP, va theo email neu co (chong do mat khau
    mot tai khoan tu nhieu IP)."""

    def check_request(self, request, email: str | None = None) -> None:
        self.check(f"ip:{client_ip(request)}")
        if email:
            self.check(f"email:{email.strip().lower()}")


login_limit = AnonymousRateLimit("đăng nhập", lambda s: s.rate_limit_login_per_minute)
upload_limit = RateLimit("upload", lambda s: s.rate_limit_uploads_per_minute)


def register_rate_limit_handler(app: FastAPI) -> None:
    @app.exception_handler(RateLimited)
    async def _limited(request: Request, exc: RateLimited):
        resp = problem(exc.status, exc.title, exc.detail, request.url.path)
        resp.headers["Retry-After"] = str(exc.retry_after)
        return resp
