"""임베딩 테스트 — sentence-transformers 없으면 스킵(무거운 모델 다운로드 회피)."""

from __future__ import annotations

import pytest

pytest.importorskip("sentence_transformers")

import numpy as np  # noqa: E402

from doxa.embedding import get_embedder  # noqa: E402


def test_embed_dimension_and_semantics():
    emb = get_embedder()
    vecs = emb.embed(
        [
            "강아지가 마당에서 뛰어논다",
            "개가 밖에서 달린다",
            "주식 시장이 크게 하락했다",
        ]
    )
    assert len(vecs) == 3
    assert len(vecs[0]) == emb.dimension

    arr = np.array(vecs)
    # 관련 문장(개/강아지)이 무관 문장(주식)보다 가깝다(정규화 벡터라 내적=코사인).
    assert arr[0] @ arr[1] > arr[0] @ arr[2]
