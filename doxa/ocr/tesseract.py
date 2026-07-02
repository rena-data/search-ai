"""Tesseract OCR 엔진.

설정된 언어(기본 kor+eng) 중 **실제 설치된 언어팩만** 사용하고, 없는 언어는
경고 로그와 함께 제외한다(예: kor 미설치 시 eng로 폴백). 그래서 언어팩이 빠져도
앱이 죽지 않는다.
"""

from __future__ import annotations

import logging

import pytesseract
from PIL import Image

from doxa.core.config import get_settings
from doxa.core.exceptions import OCRError
from doxa.ocr.base import OCREngine

logger = logging.getLogger(__name__)


class TesseractEngine(OCREngine):
    def __init__(self, lang: str | None = None) -> None:
        requested = (lang or get_settings().ocr_lang).split("+")
        try:
            available = set(pytesseract.get_languages(config=""))
        except Exception:  # tesseract 미설치/오류 → eng 로 시도
            available = set()

        usable = [x for x in requested if x in available] or ["eng"]
        missing = [x for x in requested if x not in available]
        if missing:
            logger.warning(
                "Tesseract 언어팩 없음: %s → 사용 언어: %s "
                "(한글은 `brew install tesseract-lang` 또는 kor.traineddata 설치 필요)",
                missing,
                usable,
            )
        self.lang = "+".join(usable)

    def image_to_text(self, image: Image.Image) -> str:
        try:
            return pytesseract.image_to_string(image, lang=self.lang)
        except Exception as exc:
            raise OCRError(f"OCR 실패: {exc}") from exc
