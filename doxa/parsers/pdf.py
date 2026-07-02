"""PDF 파서 — PyMuPDF(fitz).

빠르고 텍스트 레이어 추출에 강하다. 스캔본(이미지) PDF의 글자 인식은 OCR 단계(Phase 4)에서
처리한다. 표 추출이 필요해지면 pdfplumber를 여기서 보강한다(지금은 YAGNI).
"""

from __future__ import annotations

from pathlib import Path

import fitz  # PyMuPDF

from doxa.core.exceptions import ParserError
from doxa.domain.document import ParsedDocument
from doxa.parsers.base import Parser, fs_created_at, parse_pdf_date


class PdfParser(Parser):
    suffixes = (".pdf",)

    def parse(self, path: Path) -> ParsedDocument:
        try:
            doc = fitz.open(str(path))
        except Exception as exc:  # 손상/암호화 파일 등
            raise ParserError(f"PDF 열기 실패: {path.name}") from exc

        try:
            pages = [page.get_text() for page in doc]
            created = parse_pdf_date(doc.metadata.get("creationDate"))
            page_count = doc.page_count
        finally:
            doc.close()

        return ParsedDocument(
            filename=path.name,
            filetype="pdf",
            created_at=created or fs_created_at(path),
            page_count=page_count,
            pages=pages,
            text="\n".join(pages),
        )
