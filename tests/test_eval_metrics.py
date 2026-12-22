"""검색 정량 평가 지표(Recall@K, MRR@K, NDCG@K, Latency) 및 골든 QA 데이터셋 검증."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from doxa.eval.metrics import (
    dedupe_order,
    evaluate_queries,
    latency_percentiles,
    mrr_at_k,
    ndcg_at_k,
    recall_at_k,
)
from scripts.eval_retrieval import format_markdown_report, load_golden_qa

ROOT = Path(__file__).resolve().parents[1]


def test_dedupe_order_preserves_first_rank():
    assert dedupe_order(["a.md", "b.md", "a.md", "c.md", "b.md"]) == ["a.md", "b.md", "c.md"]


def test_recall_at_k_handles_duplicates_and_bounds():
    # 같은 문서 청크가 여러 번 나와도 문서 단위로 1회만 카운트
    retrieved = ["a.md", "a.md", "b.md", "c.md"]
    assert recall_at_k(retrieved, {"a.md", "c.md"}, k=2) == 0.5
    assert recall_at_k(retrieved, {"a.md", "c.md"}, k=3) == 1.0
    assert recall_at_k(retrieved, set(), k=5) == 0.0
    assert recall_at_k(retrieved, {"a.md"}, k=0) == 0.0


def test_mrr_at_k():
    assert mrr_at_k(["x.md", "target.md", "y.md"], {"target.md"}, k=5) == pytest.approx(0.5)
    assert mrr_at_k(["x.md", "x.md", "target.md"], {"target.md"}, k=5) == pytest.approx(0.5)
    assert mrr_at_k(["x.md", "y.md"], {"target.md"}, k=2) == 0.0


def test_ndcg_at_k():
    # 완벽한 순위 → 1.0
    assert ndcg_at_k(["a.md", "b.md"], {"a.md", "b.md"}, k=2) == pytest.approx(1.0)
    # 2위에만 정답 1건 → (1 / log2(3)) / (1 / log2(2))
    expected = (1.0 / math.log2(3)) / 1.0
    assert ndcg_at_k(["x.md", "a.md"], {"a.md"}, k=2) == pytest.approx(expected)
    assert ndcg_at_k([], {"a.md"}, k=5) == 0.0


def test_latency_percentiles():
    assert latency_percentiles([]) == {"p50": 0.0, "p95": 0.0, "mean": 0.0}
    assert latency_percentiles([42.5]) == {"p50": 42.5, "p95": 42.5, "mean": 42.5}
    stats = latency_percentiles([10.0, 20.0, 30.0, 40.0, 100.0])
    assert stats["p50"] == 30.0
    assert stats["p95"] == 88.0
    assert stats["mean"] == 40.0


def test_evaluate_queries_and_markdown_report():
    records = [
        {"category": "keyword", "relevant": ["a.md"], "retrieved": ["a.md", "b.md"], "latency_ms": 12.0},
        {"category": "semantic", "relevant": ["b.md"], "retrieved": ["c.md", "b.md"], "latency_ms": 28.0},
        {"category": "negative", "relevant": [], "retrieved": ["c.md"], "latency_ms": 15.0},
    ]
    summary = evaluate_queries(records, ks=(1, 3, 5))
    assert summary["total_queries"] == 3
    assert summary["positive_queries"] == 2
    assert summary["negative_queries"] == 1
    assert summary["recall@1"] == 0.5
    assert summary["recall@5"] == 1.0
    assert summary["mrr@5"] == 0.75
    assert set(summary["by_category"].keys()) == {"keyword", "semantic"}

    md = format_markdown_report({"hybrid_rrf": summary}, top_k=5)
    assert "| `hybrid_rrf` |" in md
    assert "MRR@5" in md


def test_evaluate_queries_small_ks_computes_mrr_and_ndcg_for_each_k():
    records = [
        {"category": "keyword", "relevant": ["a.md"], "retrieved": ["a.md", "b.md"], "latency_ms": 10.0},
        {"category": "semantic", "relevant": ["b.md"], "retrieved": ["c.md", "b.md"], "latency_ms": 20.0},
    ]
    summary = evaluate_queries(records, ks=[1, 2])
    assert summary["recall@1"] == 0.5
    assert summary["recall@2"] == 1.0
    assert summary["mrr@1"] == 0.5
    assert summary["mrr@2"] == 0.75
    assert summary["ndcg@1"] == 0.5
    assert summary["ndcg@2"] == pytest.approx(round((1.0 + 1.0 / math.log2(3)) / 2, 4))

    md = format_markdown_report({"hybrid_rrf": summary}, top_k=2)
    assert "MRR@2" in md
    assert "0.7500" in md


def test_golden_qa_dataset_integrity():
    corpus_dir = ROOT / "eval" / "corpus"
    qa_path = ROOT / "eval" / "golden_qa.jsonl"
    assert corpus_dir.is_dir()
    assert qa_path.is_file()

    corpus_files = {p.name for p in corpus_dir.iterdir() if p.is_file() and p.suffix == ".md"}
    assert len(corpus_files) >= 10

    items = load_golden_qa(qa_path)
    assert len(items) >= 30
    categories = {it["category"] for it in items}
    assert {"keyword", "semantic", "multi_hop", "negative"}.issubset(categories)

    ids = [it["id"] for it in items]
    assert len(ids) == len(set(ids)), "중복 쿼리 ID가 있습니다"

    for it in items:
        assert it["query"].strip()
        rel = it["relevant_docs"]
        if it["category"] == "negative":
            assert rel == []
        else:
            assert len(rel) >= 1
            for doc_name in rel:
                assert doc_name in corpus_files, f"코퍼스에 없는 문서 참조: {doc_name}"
