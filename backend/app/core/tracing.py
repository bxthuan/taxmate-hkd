"""Span Langfuse (SDK v5, OpenTelemetry) cho cac buoc khong phai LLM: retrieval, pipeline upload, job nen.

Du lieu duoc che PII truoc khi roi khoi he thong. Tat Langfuse / loi SDK -> no-op:
tracing KHONG BAO GIO duoc lam hong luong chinh.

    with span("rag.rerank", input={"so_ung_vien": 15}, as_type="retriever") as sp:
        ...
        sp.update(output={"top": ids})
"""
import logging
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from functools import lru_cache
from typing import Any

from app.core.config import get_settings
from app.guardrails.guards import PiiMaskGuard

log = logging.getLogger(__name__)
_masker = PiiMaskGuard()


class _NoopSpan:
    def update(self, **_: Any) -> "_NoopSpan":
        return self


NOOP = _NoopSpan()


class _SafeSpan:
    """Boc span that: loi khi update (vd du lieu khong serialize duoc) chi ghi log."""

    def __init__(self, inner):
        self._inner = inner

    def update(self, **kw: Any) -> "_SafeSpan":
        try:
            self._inner.update(**kw)
        except Exception as exc:  # pragma: no cover - phu thuoc SDK
            log.debug("Langfuse span.update lỗi: %s", exc)
        return self


def _mask(data, **_):
    if isinstance(data, str):
        return _masker.check(data).text
    if isinstance(data, dict):
        return {k: _mask(v) for k, v in data.items()}
    if isinstance(data, list):
        return [_mask(v) for v in data]
    return data


@lru_cache
def _langfuse():
    s = get_settings()
    if not s.langfuse_enabled:
        return None
    from langfuse import Langfuse
    return Langfuse(public_key=s.langfuse_public_key, secret_key=s.langfuse_secret_key, host=s.langfuse_host, mask=_mask)


def _client():
    try:
        return _langfuse()
    except Exception as exc:  # thieu cau hinh / SDK loi -> tat tracing
        log.debug("Langfuse không sẵn sàng: %s", exc)
        return None


@contextmanager
def span(name: str, *, input: Any = None, metadata: Any = None, as_type: str = "span") -> Iterator[Any]:
    """Mo mot observation con cua trace hien tai (neu co). Khong cau hinh Langfuse -> span rong."""
    client = _client()
    if client is None:
        yield NOOP
        return
    try:
        cm = client.start_as_current_observation(name=name, as_type=as_type, input=input, metadata=metadata)
        inner = cm.__enter__()
    except Exception as exc:  # pragma: no cover - phu thuoc SDK
        log.debug("Không mở được span %s: %s", name, exc)
        yield NOOP
        return
    try:
        yield _SafeSpan(inner)
    except BaseException as exc:
        with suppress(Exception):
            inner.update(level="ERROR", status_message=str(exc)[:500])
        if not cm.__exit__(type(exc), exc, exc.__traceback__):
            raise
    else:
        try:
            cm.__exit__(None, None, None)
        except Exception as exc:  # pragma: no cover
            log.debug("Không đóng được span %s: %s", name, exc)
