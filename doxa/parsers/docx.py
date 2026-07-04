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
    """표를 행별 탭 구분 텍스트로 변환. 병합 셀은 row.cells에서 같은 셀 객체가 반복되므로
    내부 요소(_tc) 기준으로 중복을 제거한다(안 하면 병합 셀 내용이 여러 번 색인됨)."""
    rows = []
    for row in table.rows:
        seen, cells = set(), []
        for c in row.cells:
            if c._tc in seen:  # 병합으로 반복된 동일 셀 → 스킵
                continue
            seen.add(c._tc)
            cells.append(" ".join(c.text.split()))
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
        if el.tag.rsplit("}", 1)[-1] == "Pages":
            val = (el.text or "").strip()
            if val.isdecimal():  # isdecimal: 0~9만(위첨자 등 int() 불가 문자 배제)
                return int(val)
    return 1
