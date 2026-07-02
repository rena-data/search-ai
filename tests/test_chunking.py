"""청킹 테스트."""

from __future__ import annotations

import pytest

from doxa.chunking import chunk_by_paragraph, chunk_by_window


def test_chunk_by_paragraph_splits_on_size():
    text = "AAA\n\nBBB\n\nCCC"
    assert len(chunk_by_paragraph(text, max_chars=5)) == 3   # 각 문단 따로
    assert len(chunk_by_paragraph(text, max_chars=10)) == 2  # 두 문단 묶임


def test_chunk_by_window_overlap():
    chunks = chunk_by_window("abcdefghij", size=4, overlap=2)
    assert chunks == ["abcd", "cdef", "efgh", "ghij"]
    # 이웃 조각은 overlap(2)만큼 겹친다
    assert chunks[0][-2:] == chunks[1][:2]


def test_chunk_by_window_short_text_single_chunk():
    assert chunk_by_window("짧다", size=100, overlap=10) == ["짧다"]


def test_chunk_by_window_empty():
    assert chunk_by_window("   ", size=10, overlap=2) == []


def test_chunk_by_window_rejects_bad_size():
    with pytest.raises(ValueError):
        chunk_by_window("abc", size=0)
