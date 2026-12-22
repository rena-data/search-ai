"""검색 재랭킹(cross-encoder).

임베딩 kNN/BM25는 후보를 빠르게 좁히지만 (질문, 청크)의 미세한 관련도 판단은 약하다.
cross-encoder는 질문과 각 청크를 **함께** 넣어 재채점하므로 상위 결과의 정밀도가 오른다.
이미 쓰는 sentence-transformers를 재사용해 신규 의존성이 없고, 모델은 최초 사용 시 lazy 로드.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

from doxa.core.config import get_settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_reranker():
    """cross-encoder 재랭커(설정형 모델, 프로세스당 1회 로드)."""
    from sentence_transformers import CrossEncoder

    return CrossEncoder(get_settings().rerank_model)


def rerank(
    query: str,
    hits: list[dict[str, Any]],
    top_k: int,
    raise_on_error: bool = False,
) -> list[dict[str, Any]]:
    """(query, hit["text"]) 쌍을 cross-encoder로 재채점해 상위 top_k를 반환한다.

    재정렬한 순서와 노출 점수가 어긋나지 않도록 각 hit의 ``score``를 cross-encoder 점수로
    덮어쓴다(기존 BM25/RRF 점수를 그대로 두면 순서와 점수가 불일치). 후보 0~1개면 그대로 반환.
    ``raise_on_error=True``이면 모델 로드/추론 실패 시 폴백하지 않고 예외를 그대로 전파한다.
    """
    if len(hits) <= 1:
        return hits[:top_k]
    try:
        scores = get_reranker().predict([(query, h.get("text", "")) for h in hits])
    except Exception:  # 모델 다운로드 실패·추론 오류 등 → 재랭킹 스킵(원래 상위 결과 유지)
        if raise_on_error:
            raise
        logger.warning("재랭킹 실패 → 원래 순서로 폴백", exc_info=True)
        return hits[:top_k]
    order = sorted(range(len(hits)), key=lambda i: float(scores[i]), reverse=True)
    return [{**hits[i], "score": float(scores[i])} for i in order[:top_k]]
