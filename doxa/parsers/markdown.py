"""마크다운·일반 텍스트 파서(.md/.markdown/.txt) — 사람이 읽는 텍스트라 그대로 읽는다."""

from __future__ import annotations

from pathlib import Path

from doxa.core.exceptions import ParserError
from doxa.models.document import ParsedDocument
from doxa.parsers.base import Parser, fs_created_at


class MarkdownParser(Parser):
    suffixes = (".md", ".markdown", ".txt")

    def parse(self, path: Path) -> ParsedDocument:
        text = None
        for encoding in ("utf-8", "cp949"):  # 한글 txt(cp949)도 대응
            try:
                text = path.read_text(encoding=encoding)
                break
            except UnicodeDecodeError:
                continue
            except Exception as exc:
                raise ParserError(f"텍스트 열기 실패: {path.name}") from exc
        if text is None:
            raise ParserError(f"텍스트 인코딩을 읽을 수 없습니다: {path.name}")
        return ParsedDocument(
            filename=path.name,
            filetype=path.suffix.lstrip(".").lower() or "text",
            created_at=fs_created_at(path),
            page_count=1,
            pages=[text],
        )
