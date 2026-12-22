"""OCR 계층: Tesseract 엔진 + 후처리.

구현이 지금은 Tesseract 하나뿐이라 추상 인터페이스는 두지 않는다(llm/embedding과 동일한
YAGNI 원칙). PaddleOCR 등 두 번째 백엔드가 실제로 필요해지면 그때 포트를 추출한다.
"""

from functools import lru_cache

from doxa.ocr.postprocess import clean_ocr_text
from doxa.ocr.tesseract import (
    TesseractEngine,
    extract_text_with_layout,
    reconstruct_layout_from_data,
)


@lru_cache
def get_ocr_engine() -> TesseractEngine:
    """기본 OCR 엔진(캐시된 싱글턴)."""
    return TesseractEngine()


__all__ = [
    "TesseractEngine",
    "clean_ocr_text",
    "extract_text_with_layout",
    "get_ocr_engine",
    "reconstruct_layout_from_data",
]
