"""검색 품질 정량 지표 — Recall@K, MRR@K, NDCG@K, Latency 백분위수.

순수 Python 표준 라이브러리만으로 구현해 외부 의존성 없이 단위 테스트·CI 게이트에서 실행된다.
문서 단위 평가에서 같은 파일의 여러 청크가 중복 등장할 수 있으므로 순위를 유지한 중복 제거 후 계산한다.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence


def dedupe_order(items: Iterable[str]) -> list[str]:
    """처음 등장한 순서를 유지하며 중복 항목을 제거한다."""
    return list(dict.fromkeys(items))


def recall_at_k(retrieved: Sequence[str], relevant: Iterable[str], k: int) -> float:
    """상위 K개 고유 검색 결과에 포함된 정답 문서 비율을 반환한다."""
    rel = set(relevant)
    if k <= 0 or not rel:
        return 0.0
    top_k = dedupe_order(retrieved)[:k]
    hits = sum(1 for doc in top_k if doc in rel)
    return hits / len(rel)


def mrr_at_k(retrieved: Sequence[str], relevant: Iterable[str], k: int) -> float:
    """상위 K개 고유 검색 결과에서 첫 정답 문서의 역순위(1/rank)를 반환한다."""
    rel = set(relevant)
    if k <= 0 or not rel:
        return 0.0
    top_k = dedupe_order(retrieved)[:k]
    for rank, doc in enumerate(top_k, start=1):
        if doc in rel:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(retrieved: Sequence[str], relevant: Iterable[str], k: int) -> float:
    """이진 관련도 기준 NDCG@K를 계산한다."""
    rel = set(relevant)
    if k <= 0 or not rel:
        return 0.0
    top_k = dedupe_order(retrieved)[:k]
    dcg = sum(
        1.0 / math.log2(rank + 1)
        for rank, doc in enumerate(top_k, start=1)
        if doc in rel
    )
    ideal_hits = min(k, len(rel))
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    return dcg / idcg if idcg > 0 else 0.0


def _percentile(sorted_vals: Sequence[float], p: float) -> float:
    """선형 보간 방식 백분위수(p in [0, 100])."""
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = (p / 100.0) * (len(sorted_vals) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac)


def latency_percentiles(latencies_ms: Sequence[float]) -> dict[str, float]:
    """응답 지연(ms) 목록에서 p50, p95, mean을 계산한다."""
    if not latencies_ms:
        return {"p50": 0.0, "p95": 0.0, "mean": 0.0}
    vals = sorted(float(x) for x in latencies_ms)
    return {
        "p50": round(_percentile(vals, 50.0), 2),
        "p95": round(_percentile(vals, 95.0), 2),
        "mean": round(sum(vals) / len(vals), 2),
    }


def evaluate_queries(
    records: Sequence[dict],
    ks: tuple[int, ...] = (1, 3, 5),
) -> dict:
    """쿼리별 검색 결과 레코드 목록을 집계한다.

    각 레코드는 다음 키를 가진다:
    - ``retrieved``: list[str] (검색된 파일명 목록)
    - ``relevant``: list[str] (정답 파일명 목록, negative 쿼리는 빈 리스트)
    - ``latency_ms``: float (선택)
    - ``category``: str (선택, 예: keyword/semantic/multi_hop/negative)
    """
    pos = [r for r in records if r.get("relevant")]
    neg = [r for r in records if not r.get("relevant")]
    latencies = [float(r["latency_ms"]) for r in records if "latency_ms" in r]

    summary: dict[str, object] = {
        "total_queries": len(records),
        "positive_queries": len(pos),
        "negative_queries": len(neg),
        "latency": latency_percentiles(latencies),
    }
    unique_ks = list(dict.fromkeys(ks)) if ks else [5]
    max_k = max(unique_ks)
    for k in unique_ks:
        summary[f"recall@{k}"] = (
            round(sum(recall_at_k(r["retrieved"], r["relevant"], k) for r in pos) / len(pos), 4)
            if pos
            else 0.0
        )
        summary[f"mrr@{k}"] = (
            round(sum(mrr_at_k(r["retrieved"], r["relevant"], k) for r in pos) / len(pos), 4)
            if pos
            else 0.0
        )
        summary[f"ndcg@{k}"] = (
            round(sum(ndcg_at_k(r["retrieved"], r["relevant"], k) for r in pos) / len(pos), 4)
            if pos
            else 0.0
        )

    by_category: dict[str, dict[str, float | int]] = {}
    categories = sorted({r.get("category", "unknown") for r in pos})
    for cat in categories:
        cat_recs = [r for r in pos if r.get("category", "unknown") == cat]
        by_category[cat] = {
            "count": len(cat_recs),
            f"recall@{max_k}": round(
                sum(recall_at_k(r["retrieved"], r["relevant"], max_k) for r in cat_recs) / len(cat_recs),
                4,
            ),
            f"mrr@{max_k}": round(
                sum(mrr_at_k(r["retrieved"], r["relevant"], max_k) for r in cat_recs) / len(cat_recs),
                4,
            ),
        }
    summary["by_category"] = by_category
    return summary
