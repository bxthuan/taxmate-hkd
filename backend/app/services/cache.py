"""Cache trong tien trinh (TTL + LRU) cho RAG: embedding truy van, viet lai truy van, kiem tra du can cu, rerank.

Khong phu thuoc thu vien ngoai. Dung trong mot event loop asyncio (khong can khoa).
Chi luu ket qua THANH CONG: loi LLM/rerank khong bi cache -> lan sau van thu lai.
"""
import re
import time
import unicodedata
from collections import OrderedDict
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field
from typing import Any

_SPACE = re.compile(r"\s+")
_MISSING = object()


def normalize(text: str, lower: bool = True) -> str:
    """Khoa cache: NFC (dau tieng Viet go bang nhieu bo go khac nhau), bo khoang trang thua, chu thuong.

    lower=False cho embedding (giu nguyen chu hoa de vector giong het lan goi truoc)."""
    out = _SPACE.sub(" ", unicodedata.normalize("NFC", text)).strip()
    return out.lower() if lower else out


class TTLCache:
    def __init__(self, maxsize: int = 512, ttl: float = 3600.0, clock: Callable[[], float] = time.monotonic):
        self.maxsize, self.ttl, self.clock = maxsize, ttl, clock
        self._data: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()
        self.hits = self.misses = 0

    def get(self, key: Hashable, default: Any = None) -> Any:
        item = self._data.get(key, _MISSING)
        if item is _MISSING or item[0] <= self.clock():
            if item is not _MISSING:
                del self._data[key]  # het han
            self.misses += 1
            return default
        self._data.move_to_end(key)  # LRU: vua dung -> cuoi hang
        self.hits += 1
        return item[1]

    def set(self, key: Hashable, value: Any) -> None:
        if self.maxsize <= 0:
            return
        self._data[key] = (self.clock() + self.ttl, value)
        self._data.move_to_end(key)
        while len(self._data) > self.maxsize:
            self._data.popitem(last=False)  # bo phan tu lau nhat khong dung

    def __len__(self) -> int:
        return len(self._data)

    def stats(self) -> dict:
        total = self.hits + self.misses
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data),
                "hit_rate": round(self.hits / total, 3) if total else 0.0}


@dataclass
class RetrievalCache:
    """Bo cache cua LegalRetriever. ttl/maxsize lay tu Settings (rag_cache_*)."""
    embeddings: TTLCache = field(default_factory=lambda: TTLCache(2048, 24 * 3600))
    rewrites: TTLCache = field(default_factory=lambda: TTLCache(1024, 3600))
    verify: TTLCache = field(default_factory=lambda: TTLCache(1024, 3600))
    rerank: TTLCache = field(default_factory=lambda: TTLCache(1024, 3600))

    @classmethod
    def build(cls, maxsize: int, ttl: float, clock: Callable[[], float] = time.monotonic) -> "RetrievalCache":
        # Embedding la ham tat dinh cua text -> giu lau hon
        return cls(TTLCache(maxsize * 4, ttl * 24, clock), TTLCache(maxsize, ttl, clock),
                   TTLCache(maxsize, ttl, clock), TTLCache(maxsize, ttl, clock))

    def stats(self) -> dict:
        return {name: getattr(self, name).stats() for name in ("embeddings", "rewrites", "verify", "rerank")}


class CacheCounter:
    """Dem hit/miss trong MOT lan search (tra ve trong metadata ket qua)."""

    def __init__(self):
        self.c: dict[str, int] = {}

    def hit(self, name: str, n: int = 1) -> None:
        if n:
            self.c[f"{name}_hit"] = self.c.get(f"{name}_hit", 0) + n

    def miss(self, name: str, n: int = 1) -> None:
        if n:
            self.c[f"{name}_miss"] = self.c.get(f"{name}_miss", 0) + n

    def as_dict(self) -> dict:
        return dict(sorted(self.c.items()))
