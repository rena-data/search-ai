"""검색 품질 회귀 히스토리(`doxa.eval_history`) 단위 테스트."""

from __future__ import annotations

import json

import pytest

from doxa.eval_history import (
    BASELINE_EVAL_HISTORY,
    DEFAULT_HISTORY_PATH,
    LATENCY_SLA_MS,
    append_eval_snapshot,
    compute_regression_deltas,
    eval_history_changelog_rows,
    load_eval_history,
    normalize_eval_snapshot,
)


def test_default_seeded_history_file_loads_real_sprints():
    history, source = load_eval_history(DEFAULT_HISTORY_PATH)
    assert source == str(DEFAULT_HISTORY_PATH)
    assert len(history) == 5
    assert history[0]["sprint"] == "Sprint 2"
    assert history[-1]["sprint"] == "Sprint 10"
    # CI 기준선 핵심 수치 일관성 검증
    assert history[0]["mrr@5"] == pytest.approx(0.9808)
    assert history[0]["p95_ms"] == pytest.approx(17.9)
    assert history[2]["p95_ms"] == pytest.approx(72.8)
    assert history[3]["recall@3"] == pytest.approx(1.0)
    assert history[3]["p95_ms"] == pytest.approx(977.4)
    assert history[-1]["recall@3"] == pytest.approx(1.0)
    assert history[-1]["mrr@5"] == pytest.approx(0.9808)


def test_normalize_eval_snapshot_supports_nested_latency_and_defaults():
    raw = {
        "sprint": "Sprint 12",
        "recall@3": 0.99123,
        "mrr@5": 0.98456,
        "ndcg@5": 0.98888,
        "latency": {"p50": 42.34, "p95": 65.78},
    }
    norm = normalize_eval_snapshot(raw)
    assert norm is not None
    assert norm["sprint"] == "Sprint 12"
    assert norm["mode"] == "hybrid_rrf"
    assert norm["recall@3"] == pytest.approx(0.9912)
    assert norm["mrr@5"] == pytest.approx(0.9846)
    assert norm["ndcg@5"] == pytest.approx(0.9889)
    assert norm["p50_ms"] == pytest.approx(42.3)
    assert norm["p95_ms"] == pytest.approx(65.8)
    assert norm["date"]  # ISO 날짜 기본값 채워짐


def test_normalize_eval_snapshot_rejects_invalid_inputs():
    assert normalize_eval_snapshot("not-a-dict") is None  # type: ignore[arg-type]
    assert normalize_eval_snapshot({"sprint": "", "recall@3": 1.0, "mrr@5": 1.0, "ndcg@5": 1.0, "p95_ms": 10}) is None
    assert normalize_eval_snapshot({"sprint": "S1", "recall@3": 1.0, "mrr@5": 1.0}) is None
    assert (
        normalize_eval_snapshot(
            {"sprint": "S1", "recall@3": "bad", "mrr@5": 0.9, "ndcg@5": 0.9, "p95_ms": 12.0}
        )
        is None
    )
    assert (
        normalize_eval_snapshot(
            {"sprint": "S1", "recall@3": True, "mrr@5": 0.9, "ndcg@5": 0.9, "p95_ms": 12.0}
        )
        is None
    )


def test_load_eval_history_missing_file_falls_back_to_baseline(tmp_path):
    missing = tmp_path / "missing.jsonl"
    history, source = load_eval_history(missing)
    assert source == "built-in baseline"
    assert len(history) == len(BASELINE_EVAL_HISTORY)
    # 반환본이 원본 상수를 오염시키지 않는지 확인
    history[0]["sprint"] = "MUTATED"
    assert BASELINE_EVAL_HISTORY[0]["sprint"] == "Sprint 2"

    empty_no_fb, src = load_eval_history(missing, fallback_to_baseline=False)
    assert empty_no_fb == []
    assert src == str(missing)


def test_load_eval_history_skips_corrupt_jsonl_lines(tmp_path):
    p = tmp_path / "mixed.jsonl"
    valid = {
        "sprint": "Sprint 1",
        "recall@3": 0.92,
        "mrr@5": 0.91,
        "ndcg@5": 0.90,
        "p95_ms": 22.5,
    }
    p.write_text(
        "\n"
        "{corrupt-json\n"
        '{"sprint": "Incomplete"}\n'
        + json.dumps(valid)
        + "\n",
        encoding="utf-8",
    )
    history, source = load_eval_history(p)
    assert source == str(p)
    assert len(history) == 1
    assert history[0]["sprint"] == "Sprint 1"


def test_load_eval_history_all_corrupt_or_empty_falls_back(tmp_path):
    empty_file = tmp_path / "empty.jsonl"
    empty_file.write_text("   \n\n", encoding="utf-8")
    h1, s1 = load_eval_history(empty_file)
    assert s1 == "built-in baseline"
    assert len(h1) == len(BASELINE_EVAL_HISTORY)

    bad_file = tmp_path / "bad.jsonl"
    bad_file.write_text("{broken\nnot json\n", encoding="utf-8")
    h2, s2 = load_eval_history(bad_file)
    assert s2 == "built-in baseline"
    assert len(h2) == len(BASELINE_EVAL_HISTORY)


def test_load_eval_history_supports_json_array_and_wrapped_object(tmp_path):
    entry = {
        "sprint": "Sprint 3",
        "recall@3": 0.95,
        "mrr@5": 0.94,
        "ndcg@5": 0.945,
        "p95_ms": 50.0,
    }
    arr_file = tmp_path / "history.json"
    arr_file.write_text(json.dumps([entry]), encoding="utf-8")
    h_arr, src_arr = load_eval_history(arr_file)
    assert src_arr == str(arr_file)
    assert len(h_arr) == 1
    assert h_arr[0]["sprint"] == "Sprint 3"

    obj_file = tmp_path / "wrapped.json"
    obj_file.write_text(json.dumps({"history": [entry]}), encoding="utf-8")
    h_obj, _ = load_eval_history(obj_file)
    assert len(h_obj) == 1
    assert h_obj[0]["mrr@5"] == pytest.approx(0.94)


def test_compute_regression_deltas_baseline_progression():
    reg = compute_regression_deltas(BASELINE_EVAL_HISTORY)
    assert reg["count"] == 5
    assert reg["baseline_sprint"] == "Sprint 2"
    assert reg["latest_sprint"] == "Sprint 10"
    assert reg["deltas"]["recall@3"] == pytest.approx(0.0385)
    assert reg["deltas"]["mrr@5"] == pytest.approx(0.0)
    assert reg["deltas"]["ndcg@5"] == pytest.approx(0.0143)
    assert reg["deltas"]["p95_ms"] == pytest.approx(56.3)
    assert reg["within_sla"] is True
    assert reg["has_regression"] is False
    assert reg["regression_alerts"] == []


def test_compute_regression_deltas_empty_and_single_entry():
    empty = compute_regression_deltas([])
    assert empty["count"] == 0
    assert empty["baseline_sprint"] == "-"
    assert empty["deltas"]["recall@3"] == 0.0
    assert empty["has_regression"] is False

    single = compute_regression_deltas([BASELINE_EVAL_HISTORY[0]])
    assert single["count"] == 1
    assert single["deltas"]["recall@3"] == 0.0
    assert single["deltas"]["p95_ms"] == 0.0
    assert single["within_sla"] is True


def test_compute_regression_deltas_detects_quality_drop_and_sla_breach():
    regressed = [
        {
            "sprint": "Sprint 10",
            "recall@3": 1.0,
            "mrr@5": 0.9808,
            "ndcg@5": 0.9892,
            "p95_ms": 74.2,
        },
        {
            "sprint": "Sprint 11",
            "recall@3": 0.96,
            "mrr@5": 0.95,
            "ndcg@5": 0.955,
            "p95_ms": 245.0,
        },
    ]
    res = compute_regression_deltas(regressed, sla_p95_ms=LATENCY_SLA_MS)
    assert res["within_sla"] is False
    assert res["has_regression"] is True
    assert len(res["regression_alerts"]) == 3
    assert any("Recall@3" in a for a in res["regression_alerts"])
    assert any("MRR@5" in a for a in res["regression_alerts"])
    assert any("SLA" in a for a in res["regression_alerts"])


def test_append_eval_snapshot_jsonl_and_json(tmp_path):
    jsonl_path = tmp_path / "sub" / "history.jsonl"
    s1 = append_eval_snapshot(
        {
            "sprint": "Sprint 11",
            "date": "2026-01-05",
            "mode": "hybrid_rrf",
            "title": "Cache Warmup",
            "notes": "Redis 캐시 적중률 개선",
            "recall@3": 1.0,
            "mrr@5": 0.985,
            "ndcg@5": 0.991,
            "p50_ms": 38.0,
            "p95_ms": 52.4,
        },
        path=jsonl_path,
    )
    assert s1["sprint"] == "Sprint 11"
    append_eval_snapshot(
        {
            "sprint": "Sprint 12",
            "recall@3": 1.0,
            "mrr@5": 0.99,
            "ndcg@5": 0.994,
            "p95_ms": 48.0,
        },
        path=jsonl_path,
    )
    loaded, _ = load_eval_history(jsonl_path, fallback_to_baseline=False)
    assert [r["sprint"] for r in loaded] == ["Sprint 11", "Sprint 12"]

    json_path = tmp_path / "history.json"
    append_eval_snapshot(
        {
            "sprint": "Sprint 1",
            "recall@3": 0.95,
            "mrr@5": 0.94,
            "ndcg@5": 0.94,
            "p95_ms": 40.0,
        },
        path=json_path,
    )
    loaded_json, _ = load_eval_history(json_path, fallback_to_baseline=False)
    assert len(loaded_json) == 1
    assert loaded_json[0]["p95_ms"] == pytest.approx(40.0)


def test_append_eval_snapshot_raises_on_invalid_payload(tmp_path):
    with pytest.raises(ValueError):
        append_eval_snapshot({"sprint": "Broken"}, path=tmp_path / "h.jsonl")


def test_eval_history_changelog_rows_formats_sla_and_metrics():
    rows = eval_history_changelog_rows(BASELINE_EVAL_HISTORY, sla_p95_ms=200.0)
    assert len(rows) == 5
    assert rows[0]["스프린트"] == "Sprint 2"
    assert rows[0]["SLA (≤200ms)"] == "✅ 준수"
    assert rows[3]["스프린트"] == "Sprint 8"
    assert rows[3]["P95 (ms)"] == "977.4"
    assert rows[3]["SLA (≤200ms)"] == "⚠️ 초과"
    assert rows[4]["Recall@3"] == "1.0000"
    assert rows[4]["SLA (≤200ms)"] == "✅ 준수"
