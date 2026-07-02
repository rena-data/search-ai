"""DOCX 파서 — python-docx.

문단 텍스트를 추출한다. Word는 렌더링된 페이지 수를 파일에 저장하지 않으므로
page_count는 1로 둔다(정확한 페이지 수는 실제 렌더링이 필요 → 필요 시 별도 처리).
표(table) 텍스트는 이후 필요 시 보강한다(YAGNI).
"""

from __future__ import annotations

from pathlib import Path

from docx import Document

from doxa.core.exceptions import ParserError
from doxa.models.document import ParsedDocument
from doxa.parsers.base import Parser, fs_created_at


class DocxParser(Parser):
    suffixes = (".docx",)

    def parse(self, path: Path) -> ParsedDocument:
        try:
            document = Document(str(path))
        except Exception as exc:
            raise ParserError(f"DOCX 열기 실패: {path.name}") from exc

        paragraphs = [p.text for p in document.paragraphs if p.text.strip()]
        text = "\n".join(paragraphs)
        created = document.core_properties.created  # datetime | None

        return ParsedDocument(
            filename=path.name,
            filetype="docx",
            created_at=created or fs_created_at(path),
            page_count=1,  # ponytail: Word는 페이지 수 미저장 → 1. 페이지 단위 검색이 필요해지면 headless 렌더링으로 산출.
            pages=[text],
            text=text,
        )
