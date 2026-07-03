"""Markdown 파서 — 마크다운은 사람이 읽는 텍스트라 그대로 읽는다."""

from __future__ import annotations

from pathlib import Path

from doxa.core.exceptions import ParserError
from doxa.models.document import ParsedDocument
from doxa.parsers.base import Parser, fs_created_at


class MarkdownParser(Parser):
    suffixes = (".md", ".markdown")

    def parse(self, path: Path) -> ParsedDocument:
        try:
            text = path.read_text(encoding="utf-8")
        except Exception as exc:
            raise ParserError(f"Markdown 열기 실패: {path.name}") from exc
        return ParsedDocument(
            filename=path.name,
            filetype="markdown",
            created_at=fs_created_at(path),
            page_count=1,
            pages=[text],
            text=text,
        )
