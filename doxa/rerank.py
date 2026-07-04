"""검색 재랭킹(cross-encoder).

임베딩 kNN/BM25는 후보를 빠르게 좁히지만 (질문, 청크)의 미세한 관련도 판단은 약하다.
cross-encoder는 질문과 각 청크를 **함께** 넣어 재채점하므로 상위 결과의 정밀도가 오른다.
이미 쓰는 sentence-transformers를 재사용해 신규 의존성이 없고, 모델은 최초 사용 시 lazy 로드.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from doxa.core.config import get_settings


@lru_cache(maxsize=1)
def get_reranker():
    """cross-encoder 재랭커(설정형 모델, 프로세스당 1회 로드)."""
    from sentence_transformers import CrossEncoder

    return CrossEncoder(get_settings().rerank_model)


def rerank(query: str, hits: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    """(query, hit["text"]) 쌍을 cross-encoder로 재채점해 상위 top_k를 반환한다.

    후보가 0~1개면 재정렬 의미가 없어 그대로 잘라 반환(모델 로드도 생략).
    """
    if len(hits) <= 1:
        return hits[:top_k]
    scores = get_reranker().predict([(query, h.get("text", "")) for h in hits])
    order = sorted(range(len(hits)), key=lambda i: float(scores[i]), reverse=True)
    return [hits[i] for i in order[:top_k]]
