"""파싱 결과 표준 모델(엔티티).

파서가 어떤 포맷을 읽든 **동일한 형태**(ParsedDocument)로 반환한다 → 뒤 단계(전처리·
청킹·색인)는 원본 포맷을 몰라도 된다. 이것이 파서 계층을 두는 핵심 이유.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ParsedDocument(BaseModel):
    """파싱된 문서 1건의 표준 표현."""

    filename: str                         # 파일명
    filetype: str                         # pdf / docx / pptx / xlsx
    created_at: datetime | None = None    # 생성일(문서 메타 → 없으면 파일시스템 폴백)
    page_count: int                       # 페이지/슬라이드/시트 수
    pages: list[str] = Field(default_factory=list)  # 페이지별 본문(청킹에서 활용)
    text: str                             # 전체 본문(pages를 합친 것)

    @property
    def char_count(self) -> int:
        """전체 본문 글자 수."""
        return len(self.text)
