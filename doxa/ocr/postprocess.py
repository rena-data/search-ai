"""OCR 후처리 — 최소 정리.

OCR 결과에 흔한 '과한 공백/빈 줄'을 정리한다. 본격적인 텍스트 전처리(특수문자·
헤더푸터·중복 제거 등)는 Phase 5에서 다룬다(YAGNI).
"""

from __future__ import annotations

import re


def clean_ocr_text(text: str) -> str:
    """줄 단위로 좌우 공백·연속 공백을 정리하고 빈 줄을 제거한다."""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)
