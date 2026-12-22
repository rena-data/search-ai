"""검색·RAG 정량 평가(Eval) 모듈."""

from doxa.eval.metrics import (
    dedupe_order,
    evaluate_queries,
    latency_percentiles,
    mrr_at_k,
    ndcg_at_k,
    recall_at_k,
)

__all__ = [
    "dedupe_order",
    "recall_at_k",
    "mrr_at_k",
    "ndcg_at_k",
    "latency_percentiles",
    "evaluate_queries",
]
