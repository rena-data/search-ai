"""전처리 테스트."""

from __future__ import annotations

from doxa.preprocess import (
    clean_text,
    dedup_consecutive_lines,
    normalize_whitespace,
    preprocess_pages,
    remove_headers_footers,
    remove_special_chars,
    split_paragraphs,
)


def test_remove_special_chars_keeps_korean():
    assert remove_special_chars("한글\x00abc\x07 정상") == "한글abc 정상"


def test_normalize_whitespace():
    assert normalize_whitespace("a   b\n\n\n\nc  ") == "a b\n\nc"


def test_dedup_consecutive_lines():
    assert dedup_consecutive_lines("x\nx\ny\nx") == "x\ny\nx"


def test_split_paragraphs():
    assert split_paragraphs("A\n\nB\n\n\nC") == ["A", "B", "C"]


def test_remove_headers_footers():
    pages = [
        "회사기밀\n1페이지 내용\n- 1 -",
        "회사기밀\n2페이지 내용\n- 2 -",
        "회사기밀\n3페이지 내용\n- 3 -",
    ]
    cleaned = remove_headers_footers(pages)
    assert all("회사기밀" not in c for c in cleaned)  # 모든 페이지 반복 → 제거
    assert "1페이지 내용" in cleaned[0]                # 고유 내용은 유지


def test_remove_headers_footers_skips_short_docs():
    pages = ["헤더\n내용1", "헤더\n내용2"]  # 3장 미만 → 판단 보류
    assert remove_headers_footers(pages) == pages


def test_clean_text_pipeline():
    assert clean_text("  제목\x00  \n\n\n\n  본문  ") == "제목\n\n본문"


def test_preprocess_pages_removes_repeated_header():
    pages = ["헤더\n실제 내용 1", "헤더\n실제 내용 2", "헤더\n실제 내용 3"]
    out = preprocess_pages(pages)
    assert "헤더" not in out
    assert "실제 내용 1" in out
