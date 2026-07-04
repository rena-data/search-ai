"""파서 레지스트리 — 확장자로 알맞은 파서를 고른다.

호출부는 :func:`parse_document` 하나만 알면 된다(포맷 분기 은닉). 새 포맷은
``_PARSERS`` 에 한 줄 추가하면 끝(개방-폐쇄 원칙).
"""

from __future__ import annotations

from pathlib import Path

from doxa.core.exceptions import ParserError
from doxa.models.document import ParsedDocument
from doxa.parsers.base import Parser
from doxa.parsers.csv import CsvParser
from doxa.parsers.docx import DocxParser
from doxa.parsers.hwp import HwpParser
from doxa.parsers.image import ImageParser
from doxa.parsers.markdown import MarkdownParser
from doxa.parsers.notebook import NotebookParser
from doxa.parsers.pdf import PdfParser
from doxa.parsers.pptx import PptxParser
from doxa.parsers.xlsx import XlsxParser

_PARSERS: list[Parser] = [
    PdfParser(),
    DocxParser(),
    PptxParser(),
    XlsxParser(),
    CsvParser(),
    MarkdownParser(),
    NotebookParser(),
    HwpParser(),
    ImageParser(),
]


def get_parser(path: str | Path) -> Parser:
    """파일에 맞는 파서를 반환한다. 없으면 ParserError."""
    path = Path(path)
    for parser in _PARSERS:
        if parser.supports(path):
            return parser
    raise ParserError(f"지원하지 않는 형식입니다: {path.suffix or '(확장자 없음)'}")


def parse_document(path: str | Path) -> ParsedDocument:
    """경로의 문서를 파싱해 표준 ParsedDocument 로 반환한다."""
    path = Path(path)
    return get_parser(path).parse(path)


def supported_suffixes() -> set[str]:
    """지원하는 확장자 집합(폴더 스캔 등에서 대상 파일 판별용)."""
    return {suffix for parser in _PARSERS for suffix in parser.suffixes}
