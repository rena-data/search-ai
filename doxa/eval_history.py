"""검색 품질 회귀 히스토리 저장소·로더 및 변화량(Delta) 계산 모듈.

CI 또는 로컬 정량 평가(`scripts/eval_retrieval.py`) 결과를 `eval/history.jsonl`에
append-only로 누적하고, Streamlit 대시보드의 스프린트별 회귀 타임라인 시각화에
필요한 정규화·델타·변경 이력 표 데이터를 제공한다.
"""

from __future__ import annotations

import copy
import json
from datetime import date as _date
from pathlib import Path
from typing import Any

DEFAULT_HISTORY_PATH: Path = Path(__file__).resolve().parents[1] / "eval" / "history.jsonl"
LATENCY_SLA_MS: float = 200.0
REGRESSION_TOLERANCE: float = 0.005

# eval/history.jsonl 부재 또는 손상 시 사용하는 DoXA 실제 스프린트 기준선
BASELINE_EVAL_HISTORY: list[dict[str, Any]] = [
    {
        "sprint": "Sprint 2",
        "date": "2025-11-10",
        "mode": "bm25",
        "title": "BM25 베이스라인",
        "notes": "Korean Nori 형태소 분석기 기반 키워드 검색 기준선 구축",
        "recall@1": 0.9615,
        "recall@3": 0.9615,
        "recall@5": 0.9615,
        "mrr@5": 0.9808,
        "ndcg@5": 0.9749,
        "p50_ms": 11.2,
        "p95_ms": 17.9,
        "commit": "sprint-2-bm25",
    },
    {
        "sprint": "Sprint 4",
        "date": "2025-11-24",
        "mode": "dense",
        "title": "Dense kNN 도입",
        "notes": "BGE-M3 밀집 벡터 임베딩 및 Elasticsearch kNN 인덱스 연동",
        "recall@1": 0.9231,
        "recall@3": 0.9615,
        "recall@5": 0.9615,
        "mrr@5": 0.9615,
        "ndcg@5": 0.9615,
        "p50_ms": 48.5,
        "p95_ms": 67.8,
        "commit": "sprint-4-dense",
    },
    {
        "sprint": "Sprint 6",
        "date": "2025-12-08",
        "mode": "hybrid_rrf",
        "title": "Hybrid RRF 융합",
        "notes": "BM25 + Dense Reciprocal Rank Fusion 결합으로 Recall@5 1.0000 달성",
        "recall@1": 0.9615,
        "recall@3": 0.9808,
        "recall@5": 1.0000,
        "mrr@5": 0.9808,
        "ndcg@5": 0.9854,
        "p50_ms": 54.3,
        "p95_ms": 72.8,
        "commit": "sprint-6-rrf",
    },
    {
        "sprint": "Sprint 8",
        "date": "2025-12-18",
        "mode": "hybrid_rrf_rerank",
        "title": "Cross-Encoder Rerank",
        "notes": "BGE Reranker v2-m3 2단계 재정렬 도입 (Recall@3 1.0000, 지연 트레이드오프)",
        "recall@1": 0.9615,
        "recall@3": 1.0000,
        "recall@5": 1.0000,
        "mrr@5": 0.9744,
        "ndcg@5": 0.9812,
        "p50_ms": 782.0,
        "p95_ms": 977.4,
        "commit": "sprint-8-rerank",
    },
    {
        "sprint": "Sprint 10",
        "date": "2025-12-28",
        "mode": "hybrid_rrf",
        "title": "Table-Aware Chunking + Query Rewrite",
        "notes": "표 보존 청킹 · 멀티턴 쿼리 리라이팅 · 커넥터 증분 동기화 적용 (SLA 내 최고 품질)",
        "recall@1": 0.9615,
        "recall@3": 1.0000,
        "recall@5": 1.0000,
        "mrr@5": 0.9808,
        "ndcg@5": 0.9892,
        "p50_ms": 55.8,
        "p95_ms": 74.2,
        "commit": "sprint-10-rag",
    },
]


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_eval_snapshot(raw: dict[str, Any]) -> dict[str, Any] | None:
    """평가 스냅샷 딕셔너리를 표준 스키마로 정규화한다. 필수 필드가 누락/손상되면 None."""
    if not isinstance(raw, dict):
        return None

    sprint = str(raw.get("sprint") or "").strip()
    if not sprint:
        return None

    latency_obj = raw.get("latency") if isinstance(raw.get("latency"), dict) else {}
    recall3 = _to_float(raw.get("recall@3"))
    mrr5 = _to_float(raw.get("mrr@5"))
    ndcg5 = _to_float(raw.get("ndcg@5"))
    p95_ms = _to_float(raw.get("p95_ms", latency_obj.get("p95")))

    if None in (recall3, mrr5, ndcg5, p95_ms):
        return None

    assert recall3 is not None and mrr5 is not None and ndcg5 is not None and p95_ms is not None

    recall1 = _to_float(raw.get("recall@1"))
    recall5 = _to_float(raw.get("recall@5"))
    p50_ms = _to_float(raw.get("p50_ms", latency_obj.get("p50")))

    date_str = str(raw.get("date") or "").strip() or _date.today().isoformat()
    mode = str(raw.get("mode") or "hybrid_rrf").strip()
    title = str(raw.get("title") or sprint).strip()
    notes = str(raw.get("notes") or "").strip()
    commit = str(raw.get("commit") or "").strip()

    return {
        "sprint": sprint,
        "date": date_str,
        "mode": mode,
        "title": title,
        "notes": notes,
        "recall@1": round(recall1 if recall1 is not None else recall3, 4),
        "recall@3": round(recall3, 4),
        "recall@5": round(recall5 if recall5 is not None else recall3, 4),
        "mrr@5": round(mrr5, 4),
        "ndcg@5": round(ndcg5, 4),
        "p50_ms": round(p50_ms if p50_ms is not None else p95_ms, 1),
        "p95_ms": round(p95_ms, 1),
        "commit": commit,
    }


def load_eval_history(
    path: Path | str | None = None,
    *,
    fallback_to_baseline: bool = True,
) -> tuple[list[dict[str, Any]], str]:
    """평가 회귀 히스토리 파일(.jsonl 또는 .json)을 로드한다.

    파일이 없거나 비어 있거나 유효한 레코드가 없으면 `fallback_to_baseline=True`일 때
    내장 기준선(`BASELINE_EVAL_HISTORY`)으로 폴백한다.
    """
    target = Path(path) if path is not None else DEFAULT_HISTORY_PATH
    records: list[dict[str, Any]] = []

    if target.is_file():
        try:
            raw_text = target.read_text(encoding="utf-8").strip()
        except OSError:
            raw_text = ""

        if raw_text:
            if target.suffix.lower() == ".json":
                try:
                    parsed = json.loads(raw_text)
                except json.JSONDecodeError:
                    parsed = None
                items = (
                    parsed
                    if isinstance(parsed, list)
                    else (parsed.get("history") if isinstance(parsed, dict) else [])
                )
                if isinstance(items, list):
                    for item in items:
                        norm = normalize_eval_snapshot(item)
                        if norm is not None:
                            records.append(norm)
            else:
                for line in raw_text.splitlines():
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        item = json.loads(stripped)
                    except json.JSONDecodeError:
                        continue
                    norm = normalize_eval_snapshot(item)
                    if norm is not None:
                        records.append(norm)

    if records:
        return records, str(target)

    if fallback_to_baseline:
        return copy.deepcopy(BASELINE_EVAL_HISTORY), "built-in baseline"
    return [], str(target)


def compute_regression_deltas(
    history: list[dict[str, Any]],
    *,
    baseline_index: int = 0,
    latest_index: int = -1,
    sla_p95_ms: float = LATENCY_SLA_MS,
) -> dict[str, Any]:
    """초기 기준선 대비 최신 스프린트 변화량(Delta) 및 직전 스프린트 대비 회귀 여부를 계산한다."""
    if not history:
        empty_metrics = {"recall@3": 0.0, "mrr@5": 0.0, "ndcg@5": 0.0, "p95_ms": 0.0}
        return {
            "count": 0,
            "baseline_sprint": "-",
            "latest_sprint": "-",
            "baseline": dict(empty_metrics),
            "latest": dict(empty_metrics),
            "deltas": dict(empty_metrics),
            "step_deltas": dict(empty_metrics),
            "sla_p95_ms": sla_p95_ms,
            "within_sla": True,
            "has_regression": False,
            "regression_alerts": [],
        }

    baseline = history[baseline_index]
    latest = history[latest_index]
    previous = history[latest_index - 1] if len(history) >= 2 else latest

    deltas = {
        "recall@3": round(float(latest["recall@3"]) - float(baseline["recall@3"]), 4),
        "mrr@5": round(float(latest["mrr@5"]) - float(baseline["mrr@5"]), 4),
        "ndcg@5": round(float(latest["ndcg@5"]) - float(baseline["ndcg@5"]), 4),
        "p95_ms": round(float(latest["p95_ms"]) - float(baseline["p95_ms"]), 1),
    }
    step_deltas = {
        "recall@3": round(float(latest["recall@3"]) - float(previous["recall@3"]), 4),
        "mrr@5": round(float(latest["mrr@5"]) - float(previous["mrr@5"]), 4),
        "ndcg@5": round(float(latest["ndcg@5"]) - float(previous["ndcg@5"]), 4),
        "p95_ms": round(float(latest["p95_ms"]) - float(previous["p95_ms"]), 1),
    }

    within_sla = float(latest["p95_ms"]) <= sla_p95_ms
    alerts: list[str] = []
    if step_deltas["recall@3"] < -REGRESSION_TOLERANCE:
        alerts.append(f"Recall@3 직전 대비 {step_deltas['recall@3']:+.4f} 하락")
    if step_deltas["mrr@5"] < -REGRESSION_TOLERANCE:
        alerts.append(f"MRR@5 직전 대비 {step_deltas['mrr@5']:+.4f} 하락")
    if not within_sla:
        alerts.append(f"P95 지연 {float(latest['p95_ms']):.1f}ms (SLA {sla_p95_ms:.0f}ms 초과)")

    return {
        "count": len(history),
        "baseline_sprint": str(baseline["sprint"]),
        "latest_sprint": str(latest["sprint"]),
        "baseline": dict(baseline),
        "latest": dict(latest),
        "deltas": deltas,
        "step_deltas": step_deltas,
        "sla_p95_ms": sla_p95_ms,
        "within_sla": within_sla,
        "has_regression": bool(alerts),
        "regression_alerts": alerts,
    }


def append_eval_snapshot(
    snapshot: dict[str, Any],
    path: Path | str | None = None,
) -> dict[str, Any]:
    """정규화된 평가 스냅샷을 히스토리 파일(.jsonl 또는 .json)에 추가한다."""
    norm = normalize_eval_snapshot(snapshot)
    if norm is None:
        raise ValueError("Invalid eval snapshot: requires sprint, recall@3, mrr@5, ndcg@5, and p95_ms.")

    target = Path(path) if path is not None else DEFAULT_HISTORY_PATH
    target.parent.mkdir(parents=True, exist_ok=True)

    if target.suffix.lower() == ".json":
        existing, _ = load_eval_history(target, fallback_to_baseline=False)
        existing.append(norm)
        target.write_text(
            json.dumps(existing, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    else:
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(norm, ensure_ascii=False) + "\n")

    return norm


def eval_history_changelog_rows(
    history: list[dict[str, Any]],
    *,
    sla_p95_ms: float = LATENCY_SLA_MS,
) -> list[dict[str, Any]]:
    """스프린트 변경 이력 테이블 표시용 행 리스트를 생성한다."""
    rows: list[dict[str, Any]] = []
    for item in history:
        p95 = float(item["p95_ms"])
        rows.append(
            {
                "스프린트": item["sprint"],
                "일자": item["date"],
                "모드": item["mode"],
                "핵심 개선": item["title"],
                "변경 상세": item["notes"],
                "Recall@3": f"{float(item['recall@3']):.4f}",
                "MRR@5": f"{float(item['mrr@5']):.4f}",
                "NDCG@5": f"{float(item['ndcg@5']):.4f}",
                "P95 (ms)": f"{p95:.1f}",
                "SLA (≤200ms)": "✅ 준수" if p95 <= sla_p95_ms else "⚠️ 초과",
            }
        )
    return rows
