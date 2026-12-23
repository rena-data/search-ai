"""오프라인 대규모 코퍼스 스트레스 벤치마크(scripts.benchmark_scale) 단위 테스트."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.benchmark_scale import (
    InMemoryHybridIndex,
    format_summary_table,
    generate_enterprise_corpus,
    generate_queries,
    main,
    percentile,
    run_scale_benchmark,
)


def test_generate_enterprise_corpus_deterministic_and_dedup_ratio():
    c1 = generate_enterprise_corpus(num_docs=100, dup_ratio=0.1, seed=7)
    c2 = generate_enterprise_corpus(num_docs=100, dup_ratio=0.1, seed=7)
    assert c1 == c2
    assert len(c1) == 100

    unique_texts = {doc["text"] for doc in c1}
    assert len(unique_texts) == 90

    with pytest.raises(ValueError):
        generate_enterprise_corpus(num_docs=0)
    with pytest.raises(ValueError):
        generate_enterprise_corpus(num_docs=10, dup_ratio=1.0)


def test_generate_queries_deterministic():
    q1 = generate_queries(num_queries=20, seed=42)
    q2 = generate_queries(num_queries=20, seed=42)
    assert q1 == q2
    assert len(q1) == 20
    assert all(isinstance(q, str) and q.strip() for q in q1)


def test_in_memory_hybrid_index_bm25_and_rrf():
    idx = InMemoryHybridIndex()
    idx.build(
        [
            ("sec.md#0", "OIDC JWKS 접근 제어 정책 및 RBAC 권한 관리"),
            ("fin.md#0", "법인카드 정산 및 분기 예산 집행 가이드"),
            ("eng.md#0", "Elasticsearch BM25 RRF 하이브리드 검색 파이프라인"),
        ]
    )
    bm25_hits = idx.search_bm25("OIDC JWKS 권한", top_k=2)
    assert bm25_hits[0] == "sec.md#0"

    rrf_hits = idx.search_hybrid_rrf("Elasticsearch BM25 RRF", top_k=2)
    assert rrf_hits[0] == "eng.md#0"


def test_percentile_helper():
    vals = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert percentile(vals, 50.0) == pytest.approx(3.0)
    assert percentile(vals, 0.0) == pytest.approx(1.0)
    assert percentile(vals, 100.0) == pytest.approx(5.0)
    assert percentile([], 95.0) == 0.0
    assert percentile([7.5], 99.0) == 7.5


def test_run_scale_benchmark_metrics_and_summary():
    report = run_scale_benchmark(num_docs=120, num_queries=15, top_k=5, dup_ratio=0.1, seed=42)

    ing = report["ingestion"]
    assert ing["total_docs"] == 120
    assert ing["duplicate_docs"] == 12
    assert ing["unique_docs"] == 108
    assert ing["total_chunks"] > ing["unique_docs"]
    assert ing["docs_per_sec"] > 0
    assert ing["chunks_per_sec"] > 0

    for mode in ("bm25", "hybrid_rrf"):
        lat = report["retrieval"][mode]
        assert lat["p50_ms"] <= lat["p95_ms"] <= lat["p99_ms"]
        assert lat["queries_per_sec"] > 0

    assert report["retrieval"]["hybrid_rrf"]["hit_rate"] == 1.0
    assert report["memory"]["peak_mb"] > 0

    table = format_summary_table(report)
    assert "DoXA Scale Benchmark Report" in table
    assert "BM25 Latency (P50 / P95 / P99)" in table
    assert "Hybrid RRF Latency (P50 / P95 / P99)" in table
    assert "Peak Memory (`tracemalloc`)" in table


def test_cli_main_writes_json_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    out_file = tmp_path / "reports" / "scale.json"
    rc = main(["--docs", "80", "--queries", "10", "--json-out", str(out_file)])
    assert rc == 0

    stdout = capsys.readouterr().out
    assert "DoXA Scale Benchmark Report" in stdout

    assert out_file.exists()
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["config"]["num_docs"] == 80
    assert data["config"]["num_queries"] == 10
    assert data["ingestion"]["total_docs"] == 80
