"""Jupyter 노트북 파서 — .ipynb(JSON)의 마크다운·코드 셀 텍스트를 뽑는다(stdlib json)."""

from __future__ import annotations

import json
from pathlib import Path

from doxa.core.exceptions import ParserError
from doxa.models.document import ParsedDocument
from doxa.parsers.base import Parser, fs_created_at


class NotebookParser(Parser):
    suffixes = (".ipynb",)

    def parse(self, path: Path) -> ParsedDocument:
        try:
            nb = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # 손상/비정상 JSON
            raise ParserError(f"노트북 열기 실패: {path.name}") from exc
        if not isinstance(nb, dict):  # JSON이지만 노트북 구조 아님(배열 등)
            raise ParserError(f"노트북 형식이 아닙니다: {path.name}")

        pages: list[str] = []
        for cell in nb.get("cells", []):
            src = cell.get("source", "")
            text = "".join(src) if isinstance(src, list) else str(src)  # source는 줄 리스트
            if text.strip():
                pages.append(text)  # 마크다운·코드 셀만, 실행 결과(outputs)는 잡음이라 제외

        return ParsedDocument(
            filename=path.name,
            filetype="ipynb",
            created_at=fs_created_at(path),
            page_count=len(pages),
            pages=pages,
        )
