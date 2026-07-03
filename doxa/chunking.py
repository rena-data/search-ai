"""청킹 — 긴 본문을 검색·임베딩에 알맞은 조각으로 나눈다.

슬라이딩 윈도우(chunk_by_window): 고정 크기로 자르되 조각끼리 overlap 만큼 겹쳐
경계에서 문맥이 끊기는 문제를 줄인다. (= 'Token/Sliding Window' 요구를 문자 기준으로 구현)

지금은 문자 기준. 임베딩 토크나이저로 '토큰 정확' 청킹이 필요해지면 그때 교체.
"""

from __future__ import annotations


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
