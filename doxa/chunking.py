"""청킹 — 긴 본문을 검색·임베딩에 알맞은 조각으로 나눈다.

두 가지 방식:
- 문단 기준(chunk_by_paragraph): 의미 경계를 살리며 크기 상한까지 묶음.
- 슬라이딩 윈도우(chunk_by_window): 고정 크기로 자르되 조각끼리 overlap 만큼 겹쳐
  경계에서 문맥이 끊기는 문제를 줄임. (= 'Token/Sliding Window' 요구를 문자 기준으로 구현)

지금은 문자 기준. 임베딩 모델 토크나이저로 '토큰 정확' 청킹이 필요해지면 Sprint 5에서 교체.
"""

from __future__ import annotations

from doxa.preprocess import split_paragraphs


def chunk_by_paragraph(text: str, max_chars: int = 1000) -> list[str]:
    """문단을 순서대로 묶되, 한 조각이 max_chars를 넘지 않게 나눈다."""
    chunks: list[str] = []
    current = ""
    for para in split_paragraphs(text):
        if current and len(current) + len(para) + 1 > max_chars:
            chunks.append(current)
            current = para
        else:
            current = f"{current}\n{para}" if current else para
    if current:
        chunks.append(current)
    return chunks


def chunk_by_window(text: str, size: int = 500, overlap: int = 100) -> list[str]:
    """고정 크기(size) 조각으로 자르되 이웃 조각과 overlap 글자만큼 겹치게 한다."""
    if size <= 0:
        raise ValueError("size must be > 0")
    if overlap >= size:
        overlap = size // 2  # ponytail: overlap>=size 방어(진행 안 함/무한루프 방지)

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
