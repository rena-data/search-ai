"""검색 색인 단위 — 청크(문서 조각) 모델."""

from __future__ import annotations

from pydantic import BaseModel


class Chunk(BaseModel):
    """문서에서 잘라낸 조각 1개(검색·임베딩의 최소 단위)."""

    filename: str   # 출처 문서
    index: int      # 문서 내 순번(0부터)
    text: str       # 조각 본문

    def id(self) -> str:
        """ES 문서 _id (출처+순번으로 유일)."""
        return f"{self.filename}#{self.index}"


def build_chunks(filename: str, texts: list[str]) -> list[Chunk]:
    """텍스트 조각 리스트를 Chunk 리스트로 변환한다."""
    return [Chunk(filename=filename, index=i, text=t) for i, t in enumerate(texts)]
