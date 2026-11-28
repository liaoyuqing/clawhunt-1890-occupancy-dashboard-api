"""进程内 TTL 缓存（演示用的最小实现，生产替换为 Redis）。

缓存键必须带口径版本：口径定义一改，旧键自然失效，不会出现
驾驶舱与业务员工作台读到不同口径的缓存副本。
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Hashable


def _ttl_from_env() -> int:
    raw = os.environ.get("OCCUPANCY_CACHE_TTL_SECONDS", "60")
    try:
        return max(0, int(raw))
    except ValueError:
        return 60


@dataclass
class _Entry:
    value: Any
    expires_at: float


class TTLCache:
    def __init__(self, ttl: int | None = None) -> None:
        self._ttl = _ttl_from_env() if ttl is None else ttl
        self._store: dict[Hashable, _Entry] = {}
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    @property
    def ttl(self) -> int:
        return self._ttl

    def key(self, *parts: Hashable) -> Hashable:
        return parts

    def get(self, key: Hashable) -> Any | None:
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            if entry.expires_at <= now:
                self._store.pop(key, None)
                return None
            self.hits += 1
            return entry.value

    def set(self, key: Hashable, value: Any) -> None:
        if self._ttl <= 0:
            return
        with self._lock:
            self._store[key] = _Entry(value=value, expires_at=time.monotonic() + self._ttl)

    def get_or_set(self, key: Hashable, factory: Callable[[], Any]) -> tuple[Any, str]:
        cached = self.get(key)
        if cached is not None:
            return cached, "hit"
        with self._lock:
            self.misses += 1
        value = factory()
        self.set(key, value)
        return value, "miss"

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self.hits = 0
            self.misses = 0

    def stats(self) -> dict:
        with self._lock:
            total = self.hits + self.misses
            return {
                "hits": self.hits,
                "misses": self.misses,
                "hit_rate": round(self.hits / total, 4) if total else None,
                "entries": len(self._store),
                "ttl_seconds": self._ttl,
            }


occupancy_cache = TTLCache()
