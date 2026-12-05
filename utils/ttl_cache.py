"""
utils/ttl_cache.py
------------------
Lightweight 15-second in-memory TTL cache for /profile and /leaderboard queries.
Invalidated automatically when matches finish or admins edit/reset stats.
"""

import time
from typing import Any, Dict, Generic, Hashable, Optional, Tuple, TypeVar

T = TypeVar("T")


class TTLCache(Generic[T]):
    """Minimal in-memory TTL cache keyed by any hashable key."""

    def __init__(self, ttl_seconds: float = 15.0) -> None:
        self.ttl_seconds = ttl_seconds
        self._store: Dict[Hashable, Tuple[T, float]] = {}

    def get(self, key: Hashable) -> Optional[T]:
        entry = self._store.get(key)
        if entry is None:
            return None
        value, expires_at = entry
        if time.monotonic() >= expires_at:
            self._store.pop(key, None)
            return None
        return value

    def set(self, key: Hashable, value: T) -> T:
        self._store[key] = (value, time.monotonic() + self.ttl_seconds)
        return value

    def delete(self, key: Hashable) -> None:
        self._store.pop(key, None)

    def clear(self) -> None:
        self._store.clear()


# Shared 15-second TTL caches for /profile and /leaderboard
wordyan_profile_cache: TTLCache[Tuple[Any, int]] = TTLCache(ttl_seconds=15.0)
abacus_profile_cache: TTLCache[Tuple[Any, int]] = TTLCache(ttl_seconds=15.0)
user_lookup_cache: TTLCache[Optional[Dict[str, Any]]] = TTLCache(ttl_seconds=15.0)

wordyan_lb_cache: TTLCache[Any] = TTLCache(ttl_seconds=15.0)
abacus_lb_cache: TTLCache[Any] = TTLCache(ttl_seconds=15.0)

# Passive auto-registration caches (5-minute TTL avoids DB writes on every message)
seen_user_cache: TTLCache[Tuple[Optional[str], Optional[str]]] = TTLCache(ttl_seconds=300.0)
seen_chat_cache: TTLCache[Tuple[str, Optional[str], Optional[str]]] = TTLCache(ttl_seconds=300.0)


def invalidate_wordyan_caches(user_id: Optional[int] = None) -> None:
    if user_id is not None:
        wordyan_profile_cache.delete(user_id)
        user_lookup_cache.delete(str(user_id))
    else:
        wordyan_profile_cache.clear()
        user_lookup_cache.clear()
    wordyan_lb_cache.clear()


def invalidate_abacus_caches(user_id: Optional[int] = None) -> None:
    if user_id is not None:
        abacus_profile_cache.delete(user_id)
        user_lookup_cache.delete(str(user_id))
    else:
        abacus_profile_cache.clear()
        user_lookup_cache.clear()
    abacus_lb_cache.clear()


def invalidate_all_stats_caches(user_id: Optional[int] = None) -> None:
    invalidate_wordyan_caches(user_id)
    invalidate_abacus_caches(user_id)
