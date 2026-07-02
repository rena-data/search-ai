"""OCR 엔진 포트(추상 인터페이스).

이미지에서 글자를 뽑는 방법(Tesseract/PaddleOCR 등)을 하나의 규격 뒤로 숨긴다.
엔진을 바꿔도 이 인터페이스만 지키면 나머지 코드는 그대로다.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from PIL import Image


class OCREngine(ABC):
    """이미지 → 텍스트 변환기 공통 인터페이스."""

    @abstractmethod
    def image_to_text(self, image: Image.Image) -> str:
        """PIL 이미지에서 텍스트를 추출한다."""
