"""FastAPI 인증(JWT/API Key) · RBAC · ES ACL pre-filter 및 dense 검색 단위 테스트."""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from doxa.api.app import create_app
from doxa.core.auth import Principal, create_access_token, decode_access_token, verify_api_key
from doxa.core.config import get_settings
from doxa.core.exceptions import AuthenticationError
from doxa.search.index import build_mapping
from doxa.search.store import (
    _acl_filter,
    files_matching,
    get_document,
    list_documents,
    search_bm25,
    search_dense,
    search_hybrid,
)
from doxa.services import documents as doc_svc


def test_jwt_roundtrip_and_invalid_cases():
    secret = "super-secret-test-key-32bytes!!"
    principal = Principal(username="alice", roles=("finance", "public"), department="finance")
    token = create_access_token(principal, secret=secret, expire_minutes=30)

    decoded = decode_access_token(token, secret=secret)
    assert decoded == principal
    assert not decoded.is_admin

    # 잘못된 서명 → 401
    with pytest.raises(AuthenticationError):
        decode_access_token(token, secret="wrong-secret")

    # 변조된 토큰 → 401
    h, p, s = token.split(".")
    with pytest.raises(AuthenticationError):
        decode_access_token(f"{h}.{p}.tampered", secret=secret)

    # 만료된 토큰 → 401
    expired = create_access_token(principal, secret=secret, expire_minutes=-1)
    with pytest.raises(AuthenticationError):
        decode_access_token(expired, secret=secret)

    # 잘못된 형식 → 401
    with pytest.raises(AuthenticationError):
        decode_access_token("not-a-jwt", secret=secret)


def test_verify_api_key():
    raw = json.dumps(
        {
            "key-fin": {"username": "fin-bot", "roles": ["finance", "public"], "department": "finance"},
            "key-admin": {"username": "ops", "roles": ["admin", "public"], "department": "all"},
        }
    )
    p = verify_api_key("key-fin", raw)
    assert p is not None and p.username == "fin-bot" and p.roles == ("finance", "public")
    assert verify_api_key("key-admin", raw).is_admin
    assert verify_api_key("unknown-key", raw) is None


def test_mapping_includes_acl_fields():
    m = build_mapping(768)
    assert m["properties"]["department"] == {"type": "keyword"}
    assert m["properties"]["access_roles"] == {"type": "keyword"}


def test_acl_filter_helper():
    assert _acl_filter(None) == []
    assert _acl_filter(["finance", "public"]) == [{"terms": {"access_roles": ["finance", "public"]}}]
    assert _acl_filter([]) == [{"terms": {"access_roles": []}}]


class _MockIndices:
    def exists(self, index: str) -> bool:
        return True


class _MockES:
    def __init__(self) -> None:
        self.indices = _MockIndices()
        self.calls: list[dict] = []

    def search(self, **kwargs) -> dict:
        self.calls.append(kwargs)
        if "aggs" in kwargs:
            if "docs" in kwargs["aggs"]:
                return {"aggregations": {"docs": {"buckets": []}}}
            return {"aggregations": {"files": {"buckets": []}}}
        return {
            "hits": {
                "hits": [
                    {
                        "_id": "doc.md#0",
                        "_score": 0.91,
                        "_source": {"filename": "doc.md", "text": "재무 보고서"},
                    }
                ]
            }
        }


def test_store_acl_pre_filters_applied_across_queries():
    es = _MockES()
    roles = ["finance", "public"]

    search_bm25(es, "idx", "매출", size=5, roles=roles)
    assert es.calls[-1]["query"]["bool"]["filter"] == [{"terms": {"access_roles": roles}}]

    search_dense(es, "idx", [0.1, 0.2], size=5, roles=roles)
    assert es.calls[-1]["knn"]["filter"] == [{"terms": {"access_roles": roles}}]

    search_hybrid(es, "idx", "매출", [0.1, 0.2], size=5, roles=roles)
    bm25_call, knn_call = es.calls[-2], es.calls[-1]
    assert bm25_call["query"]["bool"]["filter"] == [{"terms": {"access_roles": roles}}]
    assert knn_call["knn"]["filter"] == [{"terms": {"access_roles": roles}}]

    get_document(es, "idx", "doc.md", roles=roles)
    assert es.calls[-1]["query"]["bool"]["filter"] == [{"terms": {"access_roles": roles}}]

    list_documents(es, "idx", roles=roles)
    assert es.calls[-1]["query"] == {"bool": {"filter": [{"terms": {"access_roles": roles}}]}}

    files_matching(es, "idx", "매출", roles=roles)
    assert es.calls[-1]["query"]["bool"]["filter"] == [{"terms": {"access_roles": roles}}]


def test_service_search_dense_and_rerank_override(monkeypatch):
    es = _MockES()
    monkeypatch.setattr(doc_svc, "get_client", lambda: es)

    class _FakeEmbedder:
        def embed_query(self, q: str) -> list[float]:
            return [0.25, 0.75]

    monkeypatch.setattr(doc_svc, "get_embedder", lambda: _FakeEmbedder())
    rerank_called = {"n": 0}

    def _fake_rerank(q, hits, size):
        rerank_called["n"] += 1
        return hits[:size]

    monkeypatch.setattr(doc_svc, "rerank", _fake_rerank)

    res = doc_svc.search("질문", mode="dense", size=3, roles=["hr"], rerank_override=False)
    assert len(res) == 1
    assert rerank_called["n"] == 0
    assert es.calls[-1]["knn"]["filter"] == [{"terms": {"access_roles": ["hr"]}}]


def test_api_auth_disabled_is_backward_compatible(monkeypatch):
    monkeypatch.setenv("DOXA_API_AUTH_ENABLED", "false")
    get_settings.cache_clear()
    monkeypatch.setattr(doc_svc, "list_documents", lambda roles=None: [])
    monkeypatch.setattr(doc_svc, "remove_document", lambda filename: 1)

    client = TestClient(create_app())
    assert client.get("/documents").status_code == 200
    assert client.delete("/document/test.txt").status_code == 200
    get_settings.cache_clear()


def test_api_auth_enabled_enforces_401_403_and_acl_roles(monkeypatch):
    secret = "test-jwt-secret-for-api-auth-check"
    users = {
        "alice": {"password": "pw1", "roles": ["finance", "public"], "department": "finance"},
        "boss": {"password": "pw2", "roles": ["admin", "public"], "department": "all"},
    }
    api_keys = {
        "k-hr": {"username": "hr-svc", "roles": ["hr", "public"], "department": "hr"},
    }
    monkeypatch.setenv("DOXA_API_AUTH_ENABLED", "true")
    monkeypatch.setenv("DOXA_JWT_SECRET", secret)
    monkeypatch.setenv("DOXA_AUTH_USERS_JSON", json.dumps(users))
    monkeypatch.setenv("DOXA_API_KEYS_JSON", json.dumps(api_keys))
    get_settings.cache_clear()

    seen_roles: list[list[str] | None] = []
    monkeypatch.setattr(
        doc_svc,
        "list_documents",
        lambda roles=None: (seen_roles.append(roles) or []),
    )
    monkeypatch.setattr(doc_svc, "remove_document", lambda filename: 2)

    client = TestClient(create_app())

    # 1) 무인증 → 401
    r = client.get("/documents")
    assert r.status_code == 401
    assert r.json()["code"] == "authentication_error"

    # 2) 잘못된 API Key → 401
    assert client.get("/documents", headers={"X-API-Key": "bad"}).status_code == 401

    # 3) 유효한 API Key → 200 + 역할 전달
    r = client.get("/documents", headers={"X-API-Key": "k-hr"})
    assert r.status_code == 200
    assert seen_roles[-1] == ["hr", "public"]

    # 4) /auth/token 발급 → /auth/me & /documents 호출 + DELETE 403
    tr = client.post("/auth/token", json={"username": "alice", "password": "pw1"})
    assert tr.status_code == 200
    alice_token = tr.json()["access_token"]
    alice_headers = {"Authorization": f"Bearer {alice_token}"}

    me = client.get("/auth/me", headers=alice_headers)
    assert me.status_code == 200
    assert me.json()["username"] == "alice"
    assert me.json()["is_admin"] is False

    assert client.get("/documents", headers=alice_headers).status_code == 200
    assert seen_roles[-1] == ["finance", "public"]

    del_resp = client.delete("/document/secret.pdf", headers=alice_headers)
    assert del_resp.status_code == 403
    assert del_resp.json()["code"] == "authorization_error"

    # 5) 관리자 토큰 → DELETE 200, /documents 역할은 None(전체 열람)
    boss_token = client.post("/auth/token", json={"username": "boss", "password": "pw2"}).json()[
        "access_token"
    ]
    boss_headers = {"Authorization": f"Bearer {boss_token}"}
    assert client.get("/documents", headers=boss_headers).status_code == 200
    assert seen_roles[-1] is None
    assert client.delete("/document/secret.pdf", headers=boss_headers).status_code == 200

    # cleanup
    assert time.time() > 0
    get_settings.cache_clear()


def test_upload_blocks_non_admin_overwrite_of_existing_document(monkeypatch):
    secret = "test-jwt-secret-for-upload-overwrite-guard"
    users = {
        "alice": {"password": "pw1", "roles": ["finance", "public"], "department": "finance"},
        "boss": {"password": "pw2", "roles": ["admin", "public"], "department": "all"},
    }
    monkeypatch.setenv("DOXA_API_AUTH_ENABLED", "true")
    monkeypatch.setenv("DOXA_JWT_SECRET", secret)
    monkeypatch.setenv("DOXA_AUTH_USERS_JSON", json.dumps(users))
    get_settings.cache_clear()

    def _fake_fetch(filename: str, roles=None):
        if filename == "secret.txt":
            return [
                {
                    "id": "secret.txt#0",
                    "score": None,
                    "filename": "secret.txt",
                    "text": "기밀 내용",
                    "department": "hr",
                    "access_roles": ["hr", "admin"],
                }
            ]
        return []

    ingested: list[str] = []

    def _fake_ingest(path, filename, department=None, access_roles=None):
        ingested.append(filename)
        return {"filename": filename, "filetype": "txt", "chunk_count": 1}

    monkeypatch.setattr(doc_svc, "fetch_document", _fake_fetch)
    monkeypatch.setattr(doc_svc, "ingest_file", _fake_ingest)

    client = TestClient(create_app())
    alice_token = client.post("/auth/token", json={"username": "alice", "password": "pw1"}).json()[
        "access_token"
    ]
    boss_token = client.post("/auth/token", json={"username": "boss", "password": "pw2"}).json()[
        "access_token"
    ]
    alice_headers = {"Authorization": f"Bearer {alice_token}"}
    boss_headers = {"Authorization": f"Bearer {boss_token}"}

    # 1) 비관리자가 기존 문서 덮어쓰기 시도 → 403, ingest_file 호출 안 됨
    resp = client.post(
        "/upload",
        files={"file": ("secret.txt", b"overwrite attempt", "text/plain")},
        headers=alice_headers,
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "authorization_error"
    assert ingested == []

    # 2) 비관리자가 새 파일 업로드 → 200 허용
    resp_new = client.post(
        "/upload",
        files={"file": ("new.txt", b"brand new", "text/plain")},
        headers=alice_headers,
    )
    assert resp_new.status_code == 200
    assert ingested == ["new.txt"]

    # 3) 관리자가 기존 문서 덮어쓰기 → 200 허용
    resp_admin = client.post(
        "/upload",
        files={"file": ("secret.txt", b"admin update", "text/plain")},
        headers=boss_headers,
    )
    assert resp_admin.status_code == 200
    assert ingested == ["new.txt", "secret.txt"]
    get_settings.cache_clear()


def test_document_backup_and_restore_preserves_acl_metadata(monkeypatch):
    monkeypatch.setenv("DOXA_API_AUTH_ENABLED", "false")
    get_settings.cache_clear()

    # 1) get_document(store) + GET /document/{filename}가 department/access_roles를 반환하는지 검증
    class _DocES(_MockES):
        def search(self, **kwargs) -> dict:
            self.calls.append(kwargs)
            return {
                "hits": {
                    "hits": [
                        {
                            "_id": "payroll.md#0",
                            "_score": None,
                            "_source": {
                                "filename": "payroll.md",
                                "text": "임원 급여 정책",
                                "department": "finance",
                                "access_roles": ["finance", "admin"],
                            },
                        }
                    ]
                }
            }

    es = _DocES()
    monkeypatch.setattr(doc_svc, "get_client", lambda: es)

    client = TestClient(create_app())
    get_resp = client.get("/document/payroll.md")
    assert get_resp.status_code == 200
    doc_payload = get_resp.json()
    assert doc_payload["department"] == "finance"
    assert doc_payload["access_roles"] == ["finance", "admin"]

    # 2) POST /restore가 원본 department/access_roles를 index_chunks까지 보존하는지 검증
    indexed: dict = {}

    class _FakeEmbedder:
        dimension = 2

        def embed(self, texts):
            return [[0.1, 0.2] for _ in texts]

    monkeypatch.setattr(doc_svc, "get_embedder", lambda: _FakeEmbedder())
    monkeypatch.setattr(doc_svc, "create_index", lambda client, idx, dim: None)
    monkeypatch.setattr(doc_svc, "delete_document", lambda client, idx, fn: 0)

    def _fake_index_chunks(client, idx, chunks, vectors, department=None, access_roles=None, **kw):
        indexed["department"] = department
        indexed["access_roles"] = access_roles
        return len(chunks)

    monkeypatch.setattr(doc_svc, "index_chunks", _fake_index_chunks)

    restore_resp = client.post(
        "/restore",
        json={
            "filename": "payroll.md",
            "texts": [c["text"] for c in doc_payload["chunks"]],
            "department": doc_payload["department"],
            "access_roles": doc_payload["access_roles"],
        },
    )
    assert restore_resp.status_code == 200
    assert indexed["department"] == "finance"
    assert indexed["access_roles"] == ["finance", "admin"]
    get_settings.cache_clear()
