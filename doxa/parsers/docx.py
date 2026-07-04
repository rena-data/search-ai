"""DOCX 파서 — python-docx.

문단 + 표(table) 셀 텍스트를 추출한다. 페이지 수는 Word가 저장한
``docProps/app.xml``의 ``<Pages>`` 값을 읽어 정확도를 높인다(Word 저장 문서에 존재,
없으면 1로 폴백 — 정확한 렌더 페이지 수는 실제 렌더링이 필요하나 그건 과함).
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree

from docx import Document

from doxa.core.config import get_settings
from doxa.core.exceptions import ParserError
from doxa.models.document import ParsedDocument
from doxa.parsers.base import Parser


class DocxParser(Parser):
    suffixes = (".docx",)

    def parse(self, path: Path) -> ParsedDocument:
        try:
            document = Document(str(path))
        except Exception as exc:
            raise ParserError(f"DOCX 열기 실패: {path.name}") from exc

        blocks = [p.text for p in document.paragraphs if p.text.strip()]
        if get_settings().extract_tables:
            blocks += [_table_text(t) for t in document.tables]
        text = "\n".join(b for b in blocks if b.strip())

        return ParsedDocument(
            filename=path.name,
            filetype="docx",
            page_count=_docx_page_count(path),
            pages=[text],
        )


def _table_text(table) -> str:
    """표를 행별 탭 구분 텍스트로 변환(셀 내부 공백은 정규화)."""
    rows = []
    for row in table.rows:
        cells = [" ".join(c.text.split()) for c in row.cells]
        if any(cells):
            rows.append("\t".join(cells))
    return "\n".join(rows)


def _docx_page_count(path: Path) -> int:
    """Word가 저장한 docProps/app.xml의 <Pages>를 읽는다. 없으면(예: 프로그램 생성) 1."""
    try:
        with zipfile.ZipFile(path) as z:
            root = ElementTree.fromstring(z.read("docProps/app.xml"))
    except (KeyError, OSError, zipfile.BadZipFile, ElementTree.ParseError):
        return 1
    for el in root.iter():  # 네임스페이스가 붙으므로 로컬명으로 매칭
        if el.tag.rsplit("}", 1)[-1] == "Pages" and (el.text or "").strip().isdigit():
            return int(el.text)
    return 1
