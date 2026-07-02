"""XLSX 파서 — openpyxl.

시트별로 셀 값을 행 단위로 모은다(탭 구분). 시트 1개 = 1페이지.
``read_only``+``data_only``로 큰 파일도 가볍게, 수식은 계산된 값으로 읽는다.
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from doxa.core.exceptions import ParserError
from doxa.domain.document import ParsedDocument
from doxa.parsers.base import Parser, fs_created_at


class XlsxParser(Parser):
    suffixes = (".xlsx",)

    def parse(self, path: Path) -> ParsedDocument:
        try:
            wb = load_workbook(str(path), read_only=True, data_only=True)
        except Exception as exc:
            raise ParserError(f"XLSX 열기 실패: {path.name}") from exc

        try:
            pages: list[str] = []
            for ws in wb.worksheets:
                rows = []
                for row in ws.iter_rows(values_only=True):
                    cells = [str(c) for c in row if c is not None]
                    if cells:
                        rows.append("\t".join(cells))
                pages.append("\n".join(rows))
            created = wb.properties.created
        finally:
            wb.close()

        return ParsedDocument(
            filename=path.name,
            filetype="xlsx",
            created_at=created or fs_created_at(path),
            page_count=len(pages),
            pages=pages,
            text="\n".join(pages),
        )
