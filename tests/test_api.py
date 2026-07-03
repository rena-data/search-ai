"""API 통합 테스트 — upload→search→document→delete 전체 흐름.

ES가 안 떠 있으면 스킵.  띄우기: docker compose up -d elasticsearch
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from doxa.api.app import create_app
from doxa.search import get_client
from scripts.generate_samples import make_docx

FILENAME = "api_test.docx"


@pytest.fixture()
def client():
    try:
        if not get_client().ping():
            pytest.skip("Elasticsearch 미실행")
    except Exception:
        pytest.skip("Elasticsearch 미실행")
    return TestClient(create_app())


def test_full_document_flow(client, tmp_path):
    path = make_docx(tmp_path / FILENAME)  # 본문에 '매출' 포함

    # 1) 업로드 → 색인
    with open(path, "rb") as f:
        r = client.post("/upload", files={"file": (FILENAME, f, "application/octet-stream")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["filename"] == FILENAME
    assert body["filetype"] == "docx"
    assert body["chunk_count"] >= 1

    # 2) 검색(BM25) → 방금 올린 문서가 결과에 있어야
    r = client.get("/search", params={"q": "매출", "mode": "bm25"})
    assert r.status_code == 200
    assert any(h["filename"] == FILENAME for h in r.json()["results"])

    # 3) 문서 목록에 포함
    r = client.get("/documents")
    assert r.status_code == 200
    assert FILENAME in [x["filename"] for x in r.json()["documents"]]

    # 4) 문서 조회
    r = client.get(f"/document/{FILENAME}")
    assert r.status_code == 200
    assert r.json()["chunk_count"] >= 1

    # 4) 삭제 → 이후 조회는 404
    r = client.delete(f"/document/{FILENAME}")
    assert r.status_code == 200 and r.json()["deleted"] >= 1
    assert client.get(f"/document/{FILENAME}").status_code == 404


def test_upload_unsupported_type_returns_422(client, tmp_path):
    path = tmp_path / "note.txt"
    path.write_text("hi")
    with open(path, "rb") as f:
        r = client.post("/upload", files={"file": ("note.txt", f, "text/plain")})
    assert r.status_code == 422  # ParserError → DoxaError 핸들러
    assert r.json()["code"] == "parser_error"
