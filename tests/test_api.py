"""API 통합 테스트 — upload→search→document→delete 전체 흐름.

ES가 안 떠 있으면 스킵.  띄우기: docker compose up -d elasticsearch
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from doxa.api.app import create_app
from doxa.core.config import get_settings
from doxa.search import get_client
from scripts.generate_samples import make_docx

FILENAME = "api_test.docx"


@pytest.fixture()
def client(monkeypatch):
    try:
        if not get_client().ping():
            pytest.skip("Elasticsearch 미실행")
    except Exception:
        pytest.skip("Elasticsearch 미실행")
    # 실데이터(doxa-chunks)와 격리된 전용 테스트 인덱스 사용
    monkeypatch.setenv("DOXA_ES_INDEX", "doxa-test-chunks")
    get_settings.cache_clear()
    es, idx = get_client(), get_settings().es_index
    es.indices.delete(index=idx, ignore_unavailable=True)
    yield TestClient(create_app())
    es.indices.delete(index=idx, ignore_unavailable=True)
    get_settings.cache_clear()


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


def test_duplicate_content_is_skipped(client, tmp_path):
    from scripts.generate_samples import make_docx

    path = make_docx(tmp_path / "orig.docx")  # 같은 파일을 두 이름으로 업로드
    with open(path, "rb") as f:
        first = client.post("/upload", files={"file": ("orig.docx", f, "application/octet-stream")})
    assert first.json()["chunk_count"] >= 1
    with open(path, "rb") as f:
        dup = client.post("/upload", files={"file": ("copy.docx", f, "application/octet-stream")})
    assert dup.json()["chunk_count"] == 0  # 내용 동일 → 중복이라 색인 안 함
    client.delete("/document/orig.docx")


def test_empty_reparse_keeps_existing_index(client, tmp_path):
    """내용이 빈 재업로드가 기존 색인을 지우면 안 된다(빈 파싱 시 데이터 소실 방지)."""
    good = tmp_path / "keep.txt"
    good.write_text("한글 매출 보고서 내용입니다", encoding="utf-8")
    with open(good, "rb") as f:
        assert client.post("/upload", files={"file": ("keep.txt", f, "text/plain")}).json()["chunk_count"] >= 1

    empty = tmp_path / "empty.txt"
    empty.write_text("", encoding="utf-8")
    with open(empty, "rb") as f:  # 같은 이름, 빈 내용
        assert client.post("/upload", files={"file": ("keep.txt", f, "text/plain")}).json()["chunk_count"] == 0
    assert client.get("/document/keep.txt").status_code == 200  # 기존 색인 보존
    client.delete("/document/keep.txt")


def test_nfc_nfd_filename_lookup(client, tmp_path):
    """NFC로 저장돼도 NFD 형태(macOS)로 조회·삭제가 매칭돼야 한다."""
    import unicodedata

    name_nfc = unicodedata.normalize("NFC", "회의록.txt")
    name_nfd = unicodedata.normalize("NFD", name_nfc)
    assert name_nfd != name_nfc  # 한글은 두 형태가 실제로 다름
    p = tmp_path / "src.txt"
    p.write_text("회의 일정 내용", encoding="utf-8")
    with open(p, "rb") as f:
        client.post("/upload", files={"file": (name_nfc, f, "text/plain")})
    assert client.get(f"/document/{name_nfd}").status_code == 200  # NFD로 조회해도 매칭
    client.delete(f"/document/{name_nfc}")


def test_upload_unsupported_type_returns_422(client, tmp_path):
    path = tmp_path / "note.xyz"  # .txt는 이제 지원 → 진짜 미지원 확장자로
    path.write_text("hi")
    with open(path, "rb") as f:
        r = client.post("/upload", files={"file": ("note.xyz", f, "application/octet-stream")})
    assert r.status_code == 422  # ParserError → DoxaError 핸들러
    assert r.json()["code"] == "parser_error"
