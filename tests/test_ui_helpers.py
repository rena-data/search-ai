"""Streamlit UI 순수 헬퍼(인용 카드·XSS 안전 강조·부서/ACL 배지·4-Way 벤치마크) 단위 테스트."""

from __future__ import annotations

import json

import pytest

from doxa.schemas.document import SearchHit
from ui.helpers import (
    ALL_DEPARTMENTS,
    ALL_FORMATS,
    BASELINE_BENCHMARK_RESULTS,
    UNASSIGNED_DEPARTMENT,
    UNKNOWN_FORMAT,
    benchmark_rows,
    extract_departments,
    extract_formats,
    file_extension,
    filter_hits,
    filter_hits_by_department,
    filter_hits_by_format,
    format_score,
    highlight_terms_html,
    linkify_citations_html,
    load_benchmark_report,
    render_acl_badges_html,
    render_citation_inspector_html,
    render_filter_chip_bar_html,
    snippet,
    summarize_benchmark_tradeoff,
)


def test_highlight_terms_html_escapes_xss_and_avoids_nested_mark():
    raw = '<script>alert("xss")</script> mark 매출 142억 원'
    out = highlight_terms_html(raw, "mark 매출 <script>")
    assert "<script>" not in out
    assert "&lt;script&gt;" in out
    assert "<mark>mark</mark>" in out
    assert "<mark>매출</mark>" in out
    # <mark> 태그 자체가 재치환되어 깨지지 않아야 함
    assert "<<mark>" not in out
    assert "</<mark>" not in out


def test_snippet_extracts_matching_line_and_falls_back():
    text = "머리말 줄\n3분기 매출은 142억 원입니다.\n기타 내용"
    assert snippet(text, "매출", width=80).startswith("3분기 매출은 142억")
    assert snippet("짧은 본문", "없는단어", width=80) == "짧은 본문"


def test_linkify_citations_html_creates_clickable_anchors():
    out = linkify_citations_html("매출은 142억 원입니다 [1][2].", msg_id=3)
    assert 'href="#cite-3-1"' in out
    assert 'data-cite-target="cite-3-1"' in out
    assert 'aria-label="근거 1로 이동"' in out
    assert 'href="#cite-3-2"' in out

    scoped = linkify_citations_html("근거 [1] 및 [9].", msg_id=4, valid_indices={1})
    assert 'data-cite-target="cite-4-1"' in scoped
    assert 'data-cite-target="cite-4-9"' not in scoped
    assert "[9]" in scoped


def test_render_citation_inspector_html_cards_score_highlight_and_escaping():
    sources = [
        {
            "id": "fin#0",
            "filename": "q3_<finance>.md",
            "text": "3분기 매출은 142억 원이며 <b>핵심</b> 지표입니다.",
            "score": 0.9512,
            "department": "finance",
            "access_roles": ["finance", "admin"],
        },
        {
            "id": "hr#0",
            "filename": "hr_policy.md",
            "text": "연차는 15일 부여됩니다.",
            "score": 0.412,
        },
    ]
    citations = [
        {
            "index": 1,
            "chunk_id": "fin#0",
            "filename": "q3_<finance>.md",
            "snippet": "3분기 매출은 142억 원",
            "score": 0.9512,
        }
    ]

    html_out = render_citation_inspector_html(sources, citations, query="매출 142억", msg_id=2)
    assert 'id="cite-2-1"' in html_out
    assert 'id="cite-2-2"' in html_out
    assert "q3_&lt;finance&gt;.md" in html_out
    assert "<finance>" not in html_out
    assert "<b>핵심</b>" not in html_out
    assert "&lt;b&gt;핵심&lt;/b&gt;" in html_out
    assert "score 0.951" in html_out
    assert "<mark>매출</mark>" in html_out
    assert "<mark>142억</mark>" in html_out
    assert "인용됨" in html_out
    assert "근거 2건 (인용 1건)" in html_out
    assert "🏢 finance" in html_out
    assert 'class="kk-cite-jumpbar"' in html_out
    assert 'data-cite-target="cite-2-1"' in html_out
    assert 'data-cite-target="cite-2-2"' in html_out


def test_render_citation_inspector_html_empty_and_citation_only():
    assert render_citation_inspector_html([], []) == ""
    out = render_citation_inspector_html(
        sources=[],
        citations=[{"index": 1, "chunk_id": "a#0", "filename": "a.md", "snippet": "영업이익 증가", "score": 0.8}],
        query="영업이익",
        msg_id=0,
    )
    assert 'id="cite-0-1"' in out
    assert "score 0.800" in out
    assert "<mark>영업이익</mark>" in out


def test_render_acl_badges_html_and_escaping():
    out = render_acl_badges_html("재무<팀>", ["finance", "public"])
    assert "🏢 재무&lt;팀&gt;" in out
    assert "<팀>" not in out
    assert "🔐 finance" in out
    assert "🔓 public" in out

    fallback = render_acl_badges_html(None, None)
    assert f"🏢 {UNASSIGNED_DEPARTMENT}" in fallback
    assert "🔓 public" in fallback


def test_department_extract_and_filter():
    hits = [
        {"id": "1", "filename": "a.md", "text": "x", "department": "finance"},
        {"id": "2", "filename": "b.md", "text": "y", "department": "hr"},
        {"id": "3", "filename": "c.md", "text": "z"},
    ]
    opts = extract_departments(hits)
    assert opts == [ALL_DEPARTMENTS, "finance", "hr", UNASSIGNED_DEPARTMENT]
    assert len(filter_hits_by_department(hits, ALL_DEPARTMENTS)) == 3
    assert [h["id"] for h in filter_hits_by_department(hits, "finance")] == ["1"]
    assert [h["id"] for h in filter_hits_by_department(hits, UNASSIGNED_DEPARTMENT)] == ["3"]


def test_format_and_combined_filter_chip_bar():
    hits = [
        {"id": "1", "filename": "finance/q3.PDF", "text": "x", "department": "finance"},
        {"id": "2", "filename": "hr/guide.md", "text": "y", "department": "hr"},
        {"id": "3", "filename": "finance/notes.md", "text": "z", "department": "finance"},
        {"id": "4", "filename": "README", "text": "w", "department": "hr"},
    ]
    assert file_extension("finance/q3.PDF") == "pdf"
    assert file_extension("README") == UNKNOWN_FORMAT
    assert extract_formats(hits) == [ALL_FORMATS, "md", "pdf", UNKNOWN_FORMAT]

    assert [h["id"] for h in filter_hits_by_format(hits, "md")] == ["2", "3"]
    assert [h["id"] for h in filter_hits(hits, department="finance", file_format="md")] == ["3"]
    assert len(filter_hits(hits, department=ALL_DEPARTMENTS, file_format=ALL_FORMATS)) == 4

    bar = render_filter_chip_bar_html(
        active_department="finance<1>",
        active_format="pdf",
        filtered_count=1,
        total_count=4,
    )
    assert 'class="doxa-filter-bar"' in bar
    assert "🗂️ 형식: .PDF" in bar
    assert "🏢 부서: finance&lt;1&gt;" in bar
    assert "<1>" not in bar
    assert "1 / 4건" in bar


def test_load_benchmark_report_fallback_to_ci_baseline(tmp_path):
    missing = tmp_path / "does_not_exist.json"
    data, source = load_benchmark_report(search_paths=[missing])
    assert source == "CI baseline"
    assert set(data.keys()) == {"bm25", "dense", "hybrid_rrf", "hybrid_rrf_rerank"}
    assert data["bm25"]["mrr@5"] == pytest.approx(0.9808)
    assert data["bm25"]["latency"]["p95"] == pytest.approx(17.9)
    assert data["dense"]["mrr@5"] == pytest.approx(0.9615)
    assert data["dense"]["latency"]["p95"] == pytest.approx(67.8)
    assert data["hybrid_rrf"]["mrr@5"] == pytest.approx(0.9808)
    assert data["hybrid_rrf"]["latency"]["p95"] == pytest.approx(72.8)
    assert data["hybrid_rrf_rerank"]["recall@3"] == pytest.approx(1.0)
    assert data["hybrid_rrf_rerank"]["mrr@5"] == pytest.approx(0.9744)
    assert data["hybrid_rrf_rerank"]["latency"]["p95"] == pytest.approx(977.4)


def test_load_benchmark_report_reads_json_and_handles_corrupt(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not-json", encoding="utf-8")
    good = tmp_path / "eval_report.json"
    custom = {
        "bm25": {
            "recall@1": 0.8,
            "recall@3": 0.9,
            "recall@5": 0.95,
            "mrr@5": 0.85,
            "ndcg@5": 0.87,
            "latency": {"p50": 10.0, "p95": 15.0},
        }
    }
    good.write_text(json.dumps(custom), encoding="utf-8")

    data, source = load_benchmark_report(search_paths=[bad, good])
    assert source == str(good)
    assert data["bm25"]["mrr@5"] == 0.85


def test_benchmark_rows_and_tradeoff_summary():
    rows = benchmark_rows(BASELINE_BENCHMARK_RESULTS, top_k=5)
    assert len(rows) == 4
    summary = summarize_benchmark_tradeoff(BASELINE_BENCHMARK_RESULTS, top_k=5)
    assert summary["best_mrr"] == pytest.approx(0.9808)
    assert summary["best_mrr_mode"] == "bm25"  # 동점 시 더 낮은 P95 우선
    assert summary["best_recall3"] == pytest.approx(1.0)
    assert summary["best_recall3_mode"] == "hybrid_rrf_rerank"
    assert summary["fastest_mode"] == "bm25"
    assert summary["fastest_p95_ms"] == pytest.approx(17.9)
    assert "hybrid_rrf_rerank" in summary["summary_text"]


def test_format_score_and_search_hit_acl_fields():
    assert format_score(0.91234) == "0.912"
    assert format_score(None) == "-"
    hit = SearchHit(
        id="doc#0",
        score=0.9,
        filename="doc.md",
        text="본문",
        department="finance",
        access_roles=["finance", "admin"],
    )
    assert hit.department == "finance"
    assert hit.access_roles == ["finance", "admin"]
