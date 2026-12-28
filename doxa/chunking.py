"""청킹 — 긴 본문을 검색·임베딩에 알맞은 조각으로 나눈다.

슬라이딩 윈도우(chunk_by_window): 고정 크기로 자르되 조각끼리 overlap 만큼 겹쳐
경계에서 문맥이 끊기는 문제를 줄인다. (= 'Token/Sliding Window' 요구를 문자 기준으로 구현)

표 보존(Table-Aware Chunking): Markdown/추출 표 블록(연속된 `| ... |` 행)은 최대 청크
크기 이내라면 행 중간이 잘리지 않도록 원자적(atomic) 단위로 보존한다. 최대 크기를 초과하는
대형 표도 행 단위로 분할하며 헤더·구분선을 각 조각 상단에 유지한다.
"""

from __future__ import annotations

import re

_TABLE_SEP_RE = re.compile(r"^\|[\s:\-|]+\|$")


def _is_table_line(line: str) -> bool:
    """Markdown/추출 표 행(`| col1 | col2 |`) 여부를 판별한다."""
    stripped = line.strip()
    return stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2


def _window_slice(text: str, size: int, overlap: int) -> list[str]:
    """일반 본문에 대한 기존 슬라이딩 윈도우 분할."""
    text = text.strip()
    if not text:
        return []
    step = size - overlap
    chunks: list[str] = []
    for i in range(0, len(text), step):
        piece = text[i : i + size]
        if piece.strip():
            chunks.append(piece)
        if i + size >= len(text):  # 마지막 조각이 끝을 덮으면 중단(꼬리 중복 방지)
            break
    return chunks


def _split_table_segments(text: str) -> list[tuple[bool, str]]:
    """본문을 `(is_table, segment_text)` 시퀀스로 분리한다.

    연속 2줄 이상이 표 행(`| ... |`)일 때만 표 블록으로 인식한다.
    """
    lines = text.splitlines()
    segments: list[tuple[bool, str]] = []
    i = 0
    n = len(lines)
    prose_buf: list[str] = []

    def _flush_prose() -> None:
        if prose_buf:
            block = "\n".join(prose_buf).strip()
            if block:
                segments.append((False, block))
            prose_buf.clear()

    while i < n:
        if _is_table_line(lines[i]):
            j = i
            while j < n and _is_table_line(lines[j]):
                j += 1
            if j - i >= 2:
                _flush_prose()
                table_block = "\n".join(ln.strip() for ln in lines[i:j])
                segments.append((True, table_block))
                i = j
                continue
        prose_buf.append(lines[i])
        i += 1

    _flush_prose()
    return segments


def _split_oversized_table(table_text: str, size: int) -> list[str]:
    """최대 청크 크기(size)를 초과하는 대형 표를 행 경계에서만 분할한다."""
    rows = [ln for ln in table_text.splitlines() if ln.strip()]
    if not rows:
        return []
    header: list[str] = []
    body_start = 0
    if len(rows) >= 2 and _TABLE_SEP_RE.match(rows[1].strip()):
        header = rows[:2]
        body_start = 2

    header_text = "\n".join(header)
    chunks: list[str] = []
    current: list[str] = list(header)

    for row in rows[body_start:]:
        candidate = "\n".join([*current, row])
        if len(candidate) <= size or len(current) == len(header):
            current.append(row)
        else:
            chunks.append("\n".join(current))
            if header and len(header_text) + 1 + len(row) <= size:
                current = [*header, row]
            else:
                current = [row]

    if current:
        chunks.append("\n".join(current))
    return chunks


def chunk_by_window(
    text: str,
    size: int = 500,
    overlap: int = 100,
    *,
    preserve_tables: bool = True,
) -> list[str]:
    """고정 크기(size) 조각으로 자르되 이웃 조각과 overlap 글자만큼 겹치게 한다.

    ``preserve_tables=True``(기본값)일 때 연속된 Markdown 표 블록(`| ... |`)이 존재하면
    표가 청크 경계에서 중간에 잘리지 않도록 원자적 단위로 보존한다.
    표가 없는 일반 텍스트는 기존 슬라이딩 윈도우와 100% 동일하게 동작한다.
    """
    if size <= 0:
        raise ValueError("size must be > 0")
    if overlap >= size:
        overlap = size // 2  # ponytail: overlap>=size 방어(진행 안 함/무한루프 방지)

    text = text.strip()
    if not text:
        return []

    if not preserve_tables or "|" not in text:
        return _window_slice(text, size, overlap)

    segments = _split_table_segments(text)
    if not any(is_table for is_table, _ in segments):
        return _window_slice(text, size, overlap)

    chunks: list[str] = []
    for is_table, seg in segments:
        if is_table:
            if len(seg) <= size:
                chunks.append(seg)
            else:
                chunks.extend(_split_oversized_table(seg, size))
        else:
            chunks.extend(_window_slice(seg, size, overlap))
    return chunks
