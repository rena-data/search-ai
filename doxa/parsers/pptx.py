"""PPTX 파서 — python-pptx.

슬라이드별로 텍스트 도형(text frame)의 글자를 모은다. 슬라이드 1장 = 1페이지.
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation

from doxa.core.exceptions import ParserError
from doxa.domain.document import ParsedDocument
from doxa.parsers.base import Parser, fs_created_at


class PptxParser(Parser):
    suffixes = (".pptx",)

    def parse(self, path: Path) -> ParsedDocument:
        try:
            prs = Presentation(str(path))
        except Exception as exc:
            raise ParserError(f"PPTX 열기 실패: {path.name}") from exc

        pages: list[str] = []
        for slide in prs.slides:
            texts = [
                shape.text
                for shape in slide.shapes
                if shape.has_text_frame and shape.text.strip()
            ]
            pages.append("\n".join(texts))

        created = prs.core_properties.created
        return ParsedDocument(
            filename=path.name,
            filetype="pptx",
            created_at=created or fs_created_at(path),
            page_count=len(pages),
            pages=pages,
            text="\n".join(pages),
        )
