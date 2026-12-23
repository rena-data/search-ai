"""스레드 안전 LRU + TTL 쿼리 캐시 및 ACL 격리 캐시 키 생성기.

검색(`/search`)과 RAG 질의응답(`/ask`)의 반복 질의 지연을 줄이되,
캐시 키에 주체(Principal)의 `(department, sorted(roles))` ACL 튜플을 반드시 포함해
부서·권한이 다른 사용자 간 캐시 유출을 원천 차단한다.
"""

from __future__ import annotations

import copy
import threading
import time
import unicodedata
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any

from doxa.core.auth import Principal
from doxa.core.config import get_settings


class TTLCache:
    """스레드 안전(RLock) LRU + TTL 인메모리 캐시."""

    def __init__(
        self,
        max_size: int = 256,
        ttl_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_size < 0:
            raise ValueError("max_size must be >= 0")
        if ttl_seconds < 0:
            raise ValueError("ttl_seconds must be >= 0")
        self._max_size = int(max_size)
        self._ttl_seconds = float(ttl_seconds)
        self._clock = clock
        self._lock = threading.RLock()
        self._store: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._invalidations = 0
        self._generation = 0

    @property
    def generation(self) -> int:
        """무효화 시 단조 증가하는 세대 번호(in-flight stale write 방지용)."""
        with self._lock:
            return self._generation

    def _prune_expired_locked(self, now: float) -> int:
        expired = [k for k, (exp, _) in self._store.items() if now >= exp]
        for k in expired:
            del self._store[k]
        return len(expired)

    def get(self, key: Hashable, default: Any = None) -> Any:
        """키에 해당하는 값을 조회한다. 미스·만료 시 ``default`` 반환."""
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return default
            expires_at, value = entry
            if self._clock() >= expires_at:
                del self._store[key]
                self._misses += 1
                return default
            self._store.move_to_end(key)
            self._hits += 1
            return copy.deepcopy(value)

    def set(
        self,
        key: Hashable,
        value: Any,
        ttl_seconds: float | None = None,
        *,
        expected_generation: int | None = None,
    ) -> bool:
        """값을 저장한다. 용량 초과 시 만료 항목을 먼저 비우고 가장 오래 미사용(LRU) 항목을 제거한다.

        ``expected_generation`` 이 지정된 경우 현재 세대(``generation``)와 다르면
        무효화 이전의 오래된(stale) 쓰기로 간주해 저장하지 않고 ``False`` 를 반환한다.
        """
        ttl = self._ttl_seconds if ttl_seconds is None else float(ttl_seconds)
        if ttl < 0:
            raise ValueError("ttl_seconds must be >= 0")
        if self._max_size <= 0 or ttl == 0:
            return False
        with self._lock:
            if expected_generation is not None and expected_generation != self._generation:
                return False
            now = self._clock()
            expires_at = now + ttl
            payload = copy.deepcopy(value)
            if key in self._store:
                self._store[key] = (expires_at, payload)
                self._store.move_to_end(key)
                return True
            if len(self._store) >= self._max_size:
                self._prune_expired_locked(now)
            while len(self._store) >= self._max_size:
                self._store.popitem(last=False)
                self._evictions += 1
            self._store[key] = (expires_at, payload)
            return True

    def invalidate(self, key: Hashable | None = None) -> int:
        """특정 키 또는 전체 캐시(``key=None``)를 무효화하고 제거된 항목 수를 반환한다."""
        with self._lock:
            self._invalidations += 1
            self._generation += 1
            if key is None:
                removed = len(self._store)
                self._store.clear()
                return removed
            return 1 if self._store.pop(key, None) is not None else 0

    def stats(self) -> dict[str, Any]:
        """현재 캐시 크기와 hit/miss/eviction/invalidation/generation 통계를 반환한다."""
        with self._lock:
            self._prune_expired_locked(self._clock())
            total = self._hits + self._misses
            return {
                "size": len(self._store),
                "max_size": self._max_size,
                "ttl_seconds": self._ttl_seconds,
                "hits": self._hits,
                "misses": self._misses,
                "evictions": self._evictions,
                "invalidations": self._invalidations,
                "generation": self._generation,
                "hit_rate": round(self._hits / total, 4) if total else 0.0,
            }

    def reset_stats(self) -> None:
        """누적 통계 카운터만 초기화한다."""
        with self._lock:
            self._hits = 0
            self._misses = 0
            self._evictions = 0
            self._invalidations = 0

    def __len__(self) -> int:
        with self._lock:
            self._prune_expired_locked(self._clock())
            return len(self._store)


def normalize_query(query: str) -> str:
    """질의 문자열을 NFC 정규화 + 소문자 + 다중 공백 축약으로 표준화한다."""
    normalized = unicodedata.normalize("NFC", query or "").strip().lower()
    return " ".join(normalized.split())


def principal_acl_tuple(principal: Principal) -> tuple[str, tuple[str, ...]]:
    """주체(Principal)의 ACL 격리 튜플 ``(department, tuple(sorted(roles)))`` 를 생성한다.

    역할·부서 문자열의 대소문자와 공백을 정규화하지 않고 원형 그대로 보존하여,
    대소문자·공백만 다른 별개 ACL 주체 간 캐시 충돌을 방지한다.
    """
    dept = str(principal.department)
    roles = tuple(sorted({str(r) for r in principal.roles}))
    return (dept, roles)


def make_query_cache_key(
    query: str,
    mode: str,
    principal: Principal,
    *,
    size: int = 5,
    endpoint: str = "search",
) -> tuple[str, str, int, str, tuple[str, tuple[str, ...]]]:
    """정규화된 질의 + 모드 + 크기 + 주체 ACL 튜플로 캐시 키를 조립한다."""
    return (
        endpoint.strip().lower(),
        mode.strip().lower(),
        int(size),
        normalize_query(query),
        principal_acl_tuple(principal),
    )


_cache_lock = threading.Lock()
_query_cache: TTLCache | None = None


def get_query_cache() -> TTLCache:
    """앱 전역 쿼리 캐시 싱글턴을 반환한다."""
    global _query_cache
    with _cache_lock:
        if _query_cache is None:
            settings = get_settings()
            _query_cache = TTLCache(
                max_size=settings.query_cache_max_size,
                ttl_seconds=settings.query_cache_ttl_seconds,
            )
        return _query_cache


def reset_query_cache(
    *,
    max_size: int | None = None,
    ttl_seconds: float | None = None,
) -> TTLCache:
    """쿼리 캐시를 새 설정으로 재생성한다(앱 초기화 및 테스트 격리용)."""
    global _query_cache
    settings = get_settings()
    with _cache_lock:
        _query_cache = TTLCache(
            max_size=settings.query_cache_max_size if max_size is None else max_size,
            ttl_seconds=settings.query_cache_ttl_seconds if ttl_seconds is None else ttl_seconds,
        )
        return _query_cache


def invalidate_query_cache() -> int:
    """문서 색인·삭제·복구 시 쿼리 캐시 전체를 무효화한다."""
    with _cache_lock:
        if _query_cache is None:
            return 0
        return _query_cache.invalidate()
