"""ES 통합 테스트 — Elasticsearch가 안 떠 있으면 스킵.

띄우려면:  docker compose up -d elasticsearch
"""

from __future__ import annotations

import pytest

from doxa.models.chunk import build_chunks
from doxa.search import (
    create_index,
    delete_document,
    delete_index,
    get_client,
    index_chunks,
    search_bm25,
)

INDEX = "doxa-test-index"


@pytest.fixture()
def es_client():
    client = get_client()
    try:
        if not client.ping():
            pytest.skip("Elasticsearch 미실행 (docker compose up -d elasticsearch)")
    except Exception:
        pytest.skip("Elasticsearch 미실행")
    return client


def test_bm25_roundtrip(es_client):
    delete_index(es_client, INDEX)
    create_index(es_client, INDEX, dim=384)
    chunks = build_chunks("report.pdf", ["작년 매출은 크게 증가했다", "회의는 3층에서 열린다"])
    assert index_chunks(es_client, INDEX, chunks) == 2

    results = search_bm25(es_client, INDEX, "매출", size=5)
    assert results and "매출" in results[0]["text"]

    assert delete_document(es_client, INDEX, "report.pdf") == 2
    delete_index(es_client, INDEX)
