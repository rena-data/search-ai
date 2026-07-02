"""이미지 파서 — OCR로 이미지(.png/.jpg 등)에서 글자를 뽑는다.

레지스트리에 등록되어 다른 파서들과 동일하게 ``parse_document("스캔.png")`` 로 쓰인다.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from doxa.core.exceptions import ParserError
from doxa.models.document import ParsedDocument
from doxa.ocr import clean_ocr_text, get_ocr_engine
from doxa.parsers.base import Parser, fs_created_at


class ImageParser(Parser):
    suffixes = (".png", ".jpg", ".jpeg", ".tiff", ".bmp")

    def parse(self, path: Path) -> ParsedDocument:
        try:
            image = Image.open(path)
        except Exception as exc:
            raise ParserError(f"이미지 열기 실패: {path.name}") from exc

        text = clean_ocr_text(get_ocr_engine().image_to_text(image))
        return ParsedDocument(
            filename=path.name,
            filetype="image",
            created_at=fs_created_at(path),
            page_count=1,
            pages=[text],
            text=text,
        )
