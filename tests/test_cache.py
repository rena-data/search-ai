"""LRU/TTL 쿼리 캐시(doxa.core.cache) 및 API 캐시 격리·무효화 단위 테스트."""

from __future__ import annotations

import json
import unicodedata
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from doxa.api.app import create_app
from doxa.core.auth import Principal
from doxa.core.cache import (
    TTLCache,
    get_query_cache,
    invalidate_query_cache,
    make_query_cache_key,
    normalize_query,
    principal_acl_tuple,
)
from doxa.core.config import get_settings
from doxa.services import documents as doc_svc
from doxa.services import rag as rag_svc


class _FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_ttl_cache_expiry_and_stats():
    clock = _FakeClock()
    cache = TTLCache(max_size=4, ttl_seconds=10.0, clock=clock)

    assert cache.get("missing") is None
    cache.set("k1", {"value": 1})
    assert cache.get("k1") == {"value": 1}

    # TTL 경과 전에는 히트
    clock.advance(9.5)
    assert cache.get("k1") == {"value": 1}

    # TTL 경과 후에는 만료 → 미스
    clock.advance(1.0)
    assert cache.get("k1") is None

    st = cache.stats()
    assert st["size"] == 0
    assert st["hits"] == 2
    assert st["misses"] == 2
    assert st["hit_rate"] == pytest.approx(0.5)


def test_ttl_cache_lru_eviction_order():
    clock = _FakeClock()
    cache = TTLCache(max_size=2, ttl_seconds=60.0, clock=clock)

    cache.set("a", 1)
    cache.set("b", 2)
    # "a"를 조회해 최근 사용으로 갱신 → "b"가 가장 오래 미사용(LRU)
    assert cache.get("a") == 1

    cache.set("c", 3)
    assert cache.get("b") is None  # LRU 축출됨
    assert cache.get("a") == 1
    assert cache.get("c") == 3
    assert cache.stats()["evictions"] == 1


def test_ttl_cache_defensive_copy_and_invalidation():
    clock = _FakeClock()
    cache = TTLCache(max_size=4, ttl_seconds=60.0, clock=clock)

    payload = {"items": [1, 2]}
    cache.set("k", payload)
    payload["items"].append(999)

    got = cache.get("k")
    assert got == {"items": [1, 2]}
    got["items"].append(888)
    assert cache.get("k") == {"items": [1, 2]}

    assert cache.invalidate("nonexistent") == 0
    assert cache.invalidate("k") == 1
    assert cache.get("k") is None

    cache.set("k1", 1)
    cache.set("k2", 2)
    assert cache.invalidate() == 2
    assert len(cache) == 0
    assert cache.stats()["invalidations"] == 3


def test_ttl_cache_validation_and_zero_capacity():
    with pytest.raises(ValueError):
        TTLCache(max_size=-1)
    with pytest.raises(ValueError):
        TTLCache(ttl_seconds=-0.1)

    disabled = TTLCache(max_size=0, ttl_seconds=60.0)
    disabled.set("k", "v")
    assert disabled.get("k") is None
    assert len(disabled) == 0


def test_ttl_cache_thread_safety():
    cache = TTLCache(max_size=32, ttl_seconds=60.0)

    def _worker(tid: int) -> None:
        for i in range(40):
            key = f"k-{tid % 5}-{i % 10}"
            cache.set(key, {"tid": tid, "i": i})
            _ = cache.get(key)
            if i % 15 == 0:
                cache.invalidate(key)

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(_worker, tid) for tid in range(8)]
        for f in futures:
            f.result()

    st = cache.stats()
    assert st["size"] <= 32
    assert st["hits"] + st["misses"] > 0


def test_query_cache_key_normalization_and_acl_isolation():
    nfd = unicodedata.normalize("NFD", "매출 보고서")
    nfc = unicodedata.normalize("NFC", "매출 보고서")
    assert normalize_query(f"  {nfd}   Q3  ") == normalize_query(f"{nfc} q3")

    fin_a = Principal(username="alice", roles=("public", "finance"), department="finance")
    fin_b = Principal(username="bob", roles=("finance", "public"), department="finance")
    fin_upper_dept = Principal(username="dave", roles=("finance", "public"), department="Finance")
    fin_upper_role = Principal(username="erin", roles=("Finance", "public"), department="finance")
    fin_spaced_role = Principal(username="frank", roles=(" finance ", "public"), department="finance")
    hr_user = Principal(username="carol", roles=("hr", "public"), department="hr")
    fin_admin = Principal(username="boss", roles=("admin", "finance", "public"), department="finance")

    assert principal_acl_tuple(fin_a) == ("finance", ("finance", "public"))
    assert principal_acl_tuple(fin_a) == principal_acl_tuple(fin_b)
    # 대소문자 또는 공백이 다른 부서/역할은 별개의 ACL 주체로 엄격 격리
    assert principal_acl_tuple(fin_a) != principal_acl_tuple(fin_upper_dept)
    assert principal_acl_tuple(fin_a) != principal_acl_tuple(fin_upper_role)
    assert principal_acl_tuple(fin_a) != principal_acl_tuple(fin_spaced_role)

    k_fin_a = make_query_cache_key("  매출  어때? ", "hybrid", fin_a, size=5, endpoint="search")
    k_fin_b = make_query_cache_key("매출 어때?", "HYBRID", fin_b, size=5, endpoint="search")
    k_upper_dept = make_query_cache_key("매출 어때?", "hybrid", fin_upper_dept, size=5, endpoint="search")
    k_upper_role = make_query_cache_key("매출 어때?", "hybrid", fin_upper_role, size=5, endpoint="search")
    k_spaced_role = make_query_cache_key("매출 어때?", "hybrid", fin_spaced_role, size=5, endpoint="search")
    k_hr = make_query_cache_key("매출 어때?", "hybrid", hr_user, size=5, endpoint="search")
    k_admin = make_query_cache_key("매출 어때?", "hybrid", fin_admin, size=5, endpoint="search")
    k_bm25 = make_query_cache_key("매출 어때?", "bm25", fin_a, size=5, endpoint="search")

    assert k_fin_a == k_fin_b
    assert k_fin_a != k_upper_dept
    assert k_fin_a != k_upper_role
    assert k_fin_a != k_spaced_role
    assert k_fin_a != k_hr
    assert k_fin_a != k_admin
    assert k_fin_a != k_bm25


def test_ttl_cache_rejects_stale_write_after_invalidation():
    clock = _FakeClock()
    cache = TTLCache(max_size=8, ttl_seconds=60.0, clock=clock)

    gen0 = cache.generation
    assert gen0 == 0
    assert cache.set("k1", {"v": "fresh"}, expected_generation=gen0) is True

    # 무효화 발생 → 세대 증가
    cache.invalidate()
    assert cache.generation == gen0 + 1

    # 무효화 이전 세대(gen0)로 시도한 in-flight 쓰기는 거부되어야 함
    assert cache.set("k1", {"v": "stale"}, expected_generation=gen0) is False
    assert cache.get("k1") is None

    # 최신 세대로 쓴 값은 정상 저장
    gen1 = cache.generation
    assert cache.set("k1", {"v": "new"}, expected_generation=gen1) is True
    assert cache.get("k1") == {"v": "new"}
    assert cache.stats()["generation"] == gen1


def test_inflight_search_and_ask_do_not_repopulate_cache_after_invalidation(monkeypatch):
    monkeypatch.setenv("DOXA_API_AUTH_ENABLED", "false")
    monkeypatch.setenv("DOXA_QUERY_CACHE_ENABLED", "true")
    get_settings.cache_clear()

    search_calls = {"n": 0}
    ask_calls = {"n": 0}

    def _stale_then_fresh_search(q: str, mode: str = "hybrid", size: int = 5, roles=None):
        search_calls["n"] += 1
        if search_calls["n"] == 1:
            # 1차 검색 실행 도중 문서 변경으로 캐시 무효화가 발생했다고 가정
            invalidate_query_cache()
            return [{"id": "old#0", "score": 0.5, "filename": "old.md", "text": "오래된 결과"}]
        return [{"id": "new#0", "score": 0.9, "filename": "new.md", "text": "최신 결과"}]

    def _stale_then_fresh_ask(q: str, size: int = 5, roles=None):
        ask_calls["n"] += 1
        if ask_calls["n"] == 1:
            invalidate_query_cache()
            return {"question": q, "answer": "오래된 답변", "files": [], "sources": [], "citations": []}
        return {"question": q, "answer": "최신 답변", "files": [], "sources": [], "citations": []}

    monkeypatch.setattr(doc_svc, "search", _stale_then_fresh_search)
    monkeypatch.setattr(rag_svc, "answer", _stale_then_fresh_ask)

    client = TestClient(create_app())

    # 1차 /search는 오래된 결과를 반환하지만, 실행 중 무효화되었으므로 캐시에 저장되면 안 됨
    s1 = client.get("/search", params={"q": "정책"})
    assert s1.status_code == 200
    assert s1.json()["results"][0]["filename"] == "old.md"

    # 2차 /search는 캐시 미스 → 최신 결과 조회 후 캐시됨
    s2 = client.get("/search", params={"q": "정책"})
    assert s2.status_code == 200
    assert s2.json()["results"][0]["filename"] == "new.md"
    assert search_calls["n"] == 2

    # 3차 /search는 최신 결과가 캐시 히트
    s3 = client.get("/search", params={"q": "정책"})
    assert s3.json()["results"][0]["filename"] == "new.md"
    assert search_calls["n"] == 2

    # /ask도 동일하게 in-flight stale write가 캐시를 오염시키지 않아야 함
    a1 = client.get("/ask", params={"q": "정책 요약"})
    assert a1.json()["answer"] == "오래된 답변"
    a2 = client.get("/ask", params={"q": "정책 요약"})
    assert a2.json()["answer"] == "최신 답변"
    assert ask_calls["n"] == 2
    a3 = client.get("/ask", params={"q": "정책 요약"})
    assert a3.json()["answer"] == "최신 답변"
    assert ask_calls["n"] == 2

    get_settings.cache_clear()


def test_api_search_and_ask_cache_acl_isolation_and_invalidation(monkeypatch):
    secret = "cache-acl-isolation-test-secret-key"
    users = {
        "alice": {"password": "pw1", "roles": ["finance", "public"], "department": "finance"},
        "carol": {"password": "pw2", "roles": ["hr", "public"], "department": "hr"},
        "boss": {"password": "pw3", "roles": ["admin", "public"], "department": "all"},
    }
    monkeypatch.setenv("DOXA_API_AUTH_ENABLED", "true")
    monkeypatch.setenv("DOXA_JWT_SECRET", secret)
    monkeypatch.setenv("DOXA_AUTH_USERS_JSON", json.dumps(users))
    monkeypatch.setenv("DOXA_QUERY_CACHE_ENABLED", "true")
    monkeypatch.setenv("DOXA_QUERY_CACHE_TTL_SECONDS", "60")
    get_settings.cache_clear()

    search_calls: list[list[str] | None] = []
    ask_calls: list[list[str] | None] = []

    def _fake_search(q: str, mode: str = "hybrid", size: int = 5, roles=None):
        search_calls.append(roles)
        dept = "finance" if roles and "finance" in roles else "hr"
        return [
            {
                "id": f"{dept}.md#0",
                "score": 0.9,
                "filename": f"{dept}.md",
                "text": f"{dept} 전용 기밀 문서",
                "department": dept,
                "access_roles": roles or ["public"],
            }
        ]

    def _fake_answer(q: str, size: int = 5, roles=None):
        ask_calls.append(roles)
        dept = "finance" if roles and "finance" in roles else "hr"
        return {
            "question": q,
            "answer": f"{dept} 요약 답변 [1]",
            "files": [{"filename": f"{dept}.md", "matches": 1}],
            "sources": [
                {
                    "id": f"{dept}.md#0",
                    "score": 0.9,
                    "filename": f"{dept}.md",
                    "text": f"{dept} 근거",
                }
            ],
            "citations": [
                {
                    "index": 1,
                    "chunk_id": f"{dept}.md#0",
                    "filename": f"{dept}.md",
                    "snippet": f"{dept} 근거",
                    "score": 0.9,
                }
            ],
        }

    monkeypatch.setattr(doc_svc, "search", _fake_search)
    monkeypatch.setattr(rag_svc, "answer", _fake_answer)
    monkeypatch.setattr(doc_svc, "fetch_document", lambda fn, roles=None: [])
    monkeypatch.setattr(
        doc_svc,
        "ingest_file",
        lambda path, fn, department=None, access_roles=None: {
            "filename": fn,
            "filetype": "txt",
            "chunk_count": 1,
        },
    )
    monkeypatch.setattr(doc_svc, "remove_document", lambda fn: 1)

    client = TestClient(create_app())
    alice_h = {
        "Authorization": "Bearer "
        + client.post("/auth/token", json={"username": "alice", "password": "pw1"}).json()["access_token"]
    }
    carol_h = {
        "Authorization": "Bearer "
        + client.post("/auth/token", json={"username": "carol", "password": "pw2"}).json()["access_token"]
    }
    boss_h = {
        "Authorization": "Bearer "
        + client.post("/auth/token", json={"username": "boss", "password": "pw3"}).json()["access_token"]
    }

    # 1) Alice 반복 검색 → 2번째는 캐시 히트
    r1 = client.get("/search", params={"q": "예산", "mode": "hybrid"}, headers=alice_h)
    r2 = client.get("/search", params={"q": "  예산  ", "mode": "hybrid"}, headers=alice_h)
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["results"][0]["filename"] == "finance.md"
    assert len(search_calls) == 1

    # 2) Carol(HR)이 같은 질의 → Alice의 finance 캐시가 절대 유출되면 안 됨
    r3 = client.get("/search", params={"q": "예산", "mode": "hybrid"}, headers=carol_h)
    assert r3.status_code == 200
    assert r3.json()["results"][0]["filename"] == "hr.md"
    assert len(search_calls) == 2

    # 3) /ask 캐시 히트 및 ACL 격리
    a1 = client.get("/ask", params={"q": "예산 어때?"}, headers=alice_h)
    a2 = client.get("/ask", params={"q": "예산 어때?"}, headers=alice_h)
    a3 = client.get("/ask", params={"q": "예산 어때?"}, headers=carol_h)
    assert a1.json()["answer"] == "finance 요약 답변 [1]"
    assert a2.json()["answer"] == "finance 요약 답변 [1]"
    assert a3.json()["answer"] == "hr 요약 답변 [1]"
    assert len(ask_calls) == 2
    assert get_query_cache().stats()["hits"] >= 2

    # 4) 문서 업로드 시 캐시 무효화 → 다음 /search 재호출
    up = client.post(
        "/upload",
        files={"file": ("new.txt", b"hello", "text/plain")},
        headers=alice_h,
    )
    assert up.status_code == 200
    client.get("/search", params={"q": "예산", "mode": "hybrid"}, headers=alice_h)
    assert len(search_calls) == 3

    # 5) 문서 삭제 시 캐시 무효화 → 다음 /ask 재호출
    dl = client.delete("/document/new.txt", headers=boss_h)
    assert dl.status_code == 200
    client.get("/ask", params={"q": "예산 어때?"}, headers=alice_h)
    assert len(ask_calls) == 3

    get_settings.cache_clear()


def test_api_search_cache_disabled_flag(monkeypatch):
    monkeypatch.setenv("DOXA_API_AUTH_ENABLED", "false")
    monkeypatch.setenv("DOXA_QUERY_CACHE_ENABLED", "false")
    get_settings.cache_clear()

    calls = {"n": 0}

    def _fake_search(q: str, mode: str = "hybrid", size: int = 5, roles=None):
        calls["n"] += 1
        return []

    monkeypatch.setattr(doc_svc, "search", _fake_search)
    client = TestClient(create_app())

    assert client.get("/search", params={"q": "매출"}).status_code == 200
    assert client.get("/search", params={"q": "매출"}).status_code == 200
    assert calls["n"] == 2
    get_settings.cache_clear()
