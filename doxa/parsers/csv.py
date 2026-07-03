"""CSV 파서 — stdlib csv. 한글 CSV(cp949)도 폴백 처리."""

from __future__ import annotations

import csv as _csv
from pathlib import Path

from doxa.core.exceptions import ParserError
from doxa.models.document import ParsedDocument
from doxa.parsers.base import Parser, fs_created_at


class CsvParser(Parser):
    suffixes = (".csv",)

    def parse(self, path: Path) -> ParsedDocument:
        rows: list[str] | None = None
        for encoding in ("utf-8-sig", "cp949"):  # 엑셀 한글 CSV 대응
            try:
                with open(path, newline="", encoding=encoding) as f:
                    rows = ["\t".join(str(c) for c in row) for row in _csv.reader(f)]
                break
            except UnicodeDecodeError:
                continue
            except Exception as exc:
                raise ParserError(f"CSV 열기 실패: {path.name}") from exc
        if rows is None:
            raise ParserError(f"CSV 인코딩을 읽을 수 없습니다: {path.name}")

        text = "\n".join(r for r in rows if r.strip())
        return ParsedDocument(
            filename=path.name,
            filetype="csv",
            created_at=fs_created_at(path),
            page_count=1,
            pages=[text],
            text=text,
        )
