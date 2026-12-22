"""검색 계층의 '인프라 없이 되는' 순수 로직 테스트 (매핑·RRF·청크)."""

from __future__ import annotations

from doxa.models.chunk import Chunk, build_chunks
from doxa.search.index import build_mapping
from doxa.search.store import rrf_merge


def test_chunk_id():
    assert Chunk(filename="a.pdf", index=2, text="x").id() == "a.pdf#2"


def test_build_chunks():
    chunks = build_chunks("a.pdf", ["첫째", "둘째"])
    assert [c.index for c in chunks] == [0, 1]
    assert chunks[1].text == "둘째"


def test_build_mapping():
    m = build_mapping(384)
    assert m["properties"]["embedding"]["dims"] == 384
    assert m["properties"]["embedding"]["similarity"] == "cosine"
    assert m["properties"]["text"]["type"] == "text"
    assert m["properties"]["filename"]["type"] == "keyword"


def test_rrf_merge_prefers_agreement():
    # 'b'는 두 순위 모두 상위 → 최종 1등
    assert rrf_merge(["a", "b", "c"], ["b", "d", "a"])[0] == "b"


def test_rrf_merge_single_ranking():
    assert rrf_merge(["x", "y"], []) == ["x", "y"]


def test_rerank_reorders_by_cross_encoder_score(monkeypatch):
    """cross-encoder 점수 순으로 재정렬하고 top_k만 남긴다(실제 모델 없이 mock)."""
    from doxa import rerank as rr

    class _Fake:
        def predict(self, pairs):
            return [0.1, 0.9, 0.5]  # 2번째가 최고, 3번째가 차선

    monkeypatch.setattr(rr, "get_reranker", lambda: _Fake())
    hits = [{"text": "a", "score": 5.0}, {"text": "b", "score": 4.0}, {"text": "c", "score": 3.0}]
    out = rr.rerank("질문", hits, top_k=2)
    assert [h["text"] for h in out] == ["b", "c"]
    assert [h["score"] for h in out] == [0.9, 0.5]  # 옛 BM25 점수 대신 재랭킹 점수로 갱신(순서와 일치)
    assert rr.rerank("q", [{"text": "x"}], top_k=5) == [{"text": "x"}]  # 후보 1개 → 그대로


def test_rerank_falls_back_on_error(monkeypatch):
    """재랭커 로드/추론 실패 시 원래 상위 결과로 폴백한다(검색이 죽지 않음)."""
    import pytest

    from doxa import rerank as rr

    class _Boom:
        def predict(self, pairs):
            raise RuntimeError("model unavailable")

    monkeypatch.setattr(rr, "get_reranker", lambda: _Boom())
    hits = [{"text": "a"}, {"text": "b"}, {"text": "c"}]
    assert rr.rerank("q", hits, top_k=2) == hits[:2]  # 폴백: 원래 순서 상위 2개
    with pytest.raises(RuntimeError, match="model unavailable"):
        rr.rerank("q", hits, top_k=2, raise_on_error=True)
