"""OCR 계층: 엔진(포트) + Tesseract 구현 + 후처리."""

from functools import lru_cache

from doxa.ocr.base import OCREngine
from doxa.ocr.postprocess import clean_ocr_text
from doxa.ocr.tesseract import TesseractEngine


@lru_cache
def get_ocr_engine() -> OCREngine:
    """기본 OCR 엔진(캐시된 싱글턴). 나중에 PaddleOCR 등으로 교체 지점."""
    return TesseractEngine()


__all__ = ["OCREngine", "TesseractEngine", "clean_ocr_text", "get_ocr_engine"]
