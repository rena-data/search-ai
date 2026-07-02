"""텍스트 전처리 — 파싱/OCR로 뽑은 지저분한 본문을 검색·임베딩에 맞게 정리한다.

Phase 5 항목: 특수문자 제거 · 공백 정리 · 머리글/바닥글 제거 · 중복 제거 · 문단 분리.
전부 순수 함수라 조합해서 쓰기 쉽다. (파이프라인 조립은 Sprint 6에서)
"""

from __future__ import annotations

import re
from collections import Counter

# 제어문자(눈에 안 보이는 특수문자). 탭(\x09)·개행(\x0a)은 남긴다.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_MULTISPACE = re.compile(r"[ \t]+")
_MULTINEWLINE = re.compile(r"\n{3,}")


def remove_special_chars(text: str) -> str:
    """제어문자를 제거한다(한글·문장부호는 보존)."""
    return _CONTROL.sub("", text)


def normalize_whitespace(text: str) -> str:
    """연속 공백을 하나로, 줄 좌우 공백 제거, 3줄 이상 빈 줄은 문단 경계 1개로."""
    text = _MULTISPACE.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return _MULTINEWLINE.sub("\n\n", text).strip()


def dedup_consecutive_lines(text: str) -> str:
    """연속으로 똑같이 반복되는 줄을 하나로 줄인다(빈 줄은 유지)."""
    out: list[str] = []
    prev = None
    for line in text.split("\n"):
        if line != prev or line.strip() == "":
            out.append(line)
        prev = line
    return "\n".join(out)


def remove_headers_footers(pages: list[str], threshold: float = 0.6) -> list[str]:
    """여러 페이지에 반복되는 짧은 줄(머리글/바닥글)을 제거한다.

    페이지의 threshold(기본 60%) 이상에서 나타나고 60자 미만인 줄을 반복 요소로 본다.
    페이지가 3장 미만이면 판단 근거가 부족해 그대로 둔다.
    """
    if len(pages) < 3:
        return pages

    counts: Counter[str] = Counter()
    for page in pages:
        counts.update({line.strip() for line in page.splitlines() if line.strip()})

    n = len(pages)
    repeated = {line for line, c in counts.items() if c / n >= threshold and len(line) < 60}

    return [
        "\n".join(line for line in page.splitlines() if line.strip() not in repeated)
        for page in pages
    ]


def split_paragraphs(text: str) -> list[str]:
    """빈 줄 기준으로 문단을 나눈다."""
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def clean_text(text: str) -> str:
    """단일 텍스트 정리 파이프라인: 특수문자 → 공백 → 연속중복."""
    return dedup_consecutive_lines(normalize_whitespace(remove_special_chars(text)))


def preprocess_pages(pages: list[str]) -> str:
    """페이지 리스트 → 머리글/바닥글 제거 → 합쳐서 정리한 본문 텍스트."""
    return clean_text("\n\n".join(remove_headers_footers(pages)))
