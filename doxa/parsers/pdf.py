"""PDF 파서 — PyMuPDF(fitz).

빠르고 텍스트 레이어 추출에 강하다. **텍스트 레이어가 없는 스캔 페이지**는 이미지로
렌더링해 OCR로 폴백한다. 표 추출이 필요해지면 pdfplumber를 여기서 보강한다(지금은 YAGNI).
"""

from __future__ import annotations

from pathlib import Path

import fitz  # PyMuPDF

from doxa.core.exceptions import ParserError
from doxa.models.document import ParsedDocument
from doxa.parsers.base import Parser, fs_created_at, parse_pdf_date


class PdfParser(Parser):
    suffixes = (".pdf",)

    def parse(self, path: Path) -> ParsedDocument:
        try:
            doc = fitz.open(str(path))
        except Exception as exc:  # 손상/암호화 파일 등
            raise ParserError(f"PDF 열기 실패: {path.name}") from exc

        try:
            pages: list[str] = []
            for page in doc:
                text = page.get_text()
                if not text.strip():  # 텍스트 레이어 없음 = 스캔 페이지 → OCR 폴백
                    text = _ocr_page(page)
                pages.append(text)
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


def _ocr_page(page) -> str:
    """스캔 PDF 페이지를 이미지로 렌더링해 OCR 한다(필요할 때만 OCR 로드)."""
    import io

    from PIL import Image

    from doxa.ocr import clean_ocr_text, get_ocr_engine

    pix = page.get_pixmap(dpi=200)  # 200dpi: 인식률과 속도의 무난한 절충
    image = Image.open(io.BytesIO(pix.tobytes("png")))
    return clean_ocr_text(get_ocr_engine().image_to_text(image))
