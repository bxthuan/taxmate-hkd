"""Giam sat han muc chi tieu AI (OpenRouter) theo ngay.

So lieu lay tu OpenRouter GET /api/v1/key -> `effective_budget` (han muc dang ap dung: guardrail workspace hoac
han muc cua key; tinh CA chat, OCR, embedding, rerank) -> chinh xac hon tu dem token.
    - Admin thay chi phi hom nay / han muc / thoi diem reset (canh bao tu 80%).
    - Het han muc: chan som o API (OCR chung tu, xu ly van ban) bang thong bao tieng Viet,
      khong goi nha cung cap roi nhan loi 403.
Loi khi hoi OpenRouter -> khong chan (fail-open) de su co mang khong lam sap tro ly; cache 60 giay.
"""
import time
from datetime import datetime, timedelta, timezone

from app.core.errors import AppError

WARN_RATIO = 0.8
TTL_SECONDS = 60
VN = timezone(timedelta(hours=7))
PERIOD = {"daily": " trong ngày", "weekly": " trong tuần", "monthly": " trong tháng"}


class BudgetExceeded(AppError):
    status = 503
    title = "Trợ lý AI tạm hết hạn mức"


def summarize(data: dict) -> dict:
    b = data.get("effective_budget") or {}
    limit, spend = b.get("limit_usd"), b.get("spend_usd", data.get("usage_daily", 0)) or 0
    # limit None = khong gioi han; limit 0 = khong cho dung
    ratio = (spend / limit) if limit else (1.0 if limit == 0 else None)
    state = _state(limit, spend, ratio)
    return {"han_muc_usd": limit, "da_dung_usd": round(spend, 4), "con_lai_usd": round(limit - spend, 4) if limit else None,
            "ty_le": round(ratio, 3) if ratio is not None else None, "chu_ky": b.get("reset_interval"),
            "reset_luc": b.get("resets_at"), "trang_thai": state,
            "dung_thang_usd": round(data.get("usage_monthly") or 0, 4)}


def _state(limit: float | None, spend: float, ratio: float | None) -> str:
    if limit is not None and spend >= limit:
        return "het"
    return "canh_bao" if ratio is not None and ratio >= WARN_RATIO else "ok"


def reset_text(iso: str | None) -> str:
    if not iso:
        return "khi hạn mức được làm mới"
    at = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(VN)
    return f"lúc {at:%H:%M} ngày {at:%d/%m/%Y}"


class BudgetMonitor:
    def __init__(self, openrouter):
        self.openrouter = openrouter
        self._cache: tuple[float, dict] | None = None

    async def status(self, fresh: bool = False) -> dict | None:
        if self._cache and not fresh and time.monotonic() - self._cache[0] < TTL_SECONDS:
            return self._cache[1]
        try:
            r = await self.openrouter.http.get("/key", timeout=10)
            r.raise_for_status()
            st = summarize(r.json().get("data") or {})
        except Exception:  # noqa: BLE001 - fail-open
            return None
        self._cache = (time.monotonic(), st)
        return st

    async def guard(self) -> None:
        st = await self.status()
        if st and st["trang_thai"] == "het":
            period = PERIOD.get(st.get("chu_ky"), "")
            raise BudgetExceeded(f"Hệ thống đã dùng hết hạn mức AI{period}. Hạn mức tự làm mới "
                                 f"{reset_text(st['reset_luc'])}. Dữ liệu sổ sách và tờ khai không bị ảnh hưởng.")
