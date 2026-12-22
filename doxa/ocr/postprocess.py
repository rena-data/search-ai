"""OCR 후처리 — 최소 정리.

OCR 결과에 흔한 '과한 공백/빈 줄'을 정리한다. 본격적인 텍스트 전처리(특수문자·
헤더푸터·중복 제거 등)는 Phase 5에서 다룬다(YAGNI).
"""

from __future__ import annotations

import re


def _collapse_spaced_hangul(text: str) -> str:
    """OCR이 '다 운 로 드'처럼 음절마다 넣은 공백을 제거(낱글자 3연속↑ 런만).

    ponytail: 3연속 이상 낱글자 런만 대상이라 정상 단어('실습 안내')는 안 건드린다.
              단어 경계 공백도 사라지지만(한글은 무공백도 읽힘) 형태소 분석·검색엔 오히려 유리.
              한계: '그 는 나 를'처럼 낱글자 3+ 정상 나열은 붙는다(문서에선 드묾).
    """
    return re.sub(r"(?:[가-힣] ){2,}[가-힣]", lambda m: m.group(0).replace(" ", ""), text)


def clean_ocr_text(text: str, preserve_tabs: bool | None = None) -> str:
    """줄 단위 공백 정리 + OCR 낱글자 나열('다 운 로 드' → '다운로드') 붙이기."""
    if preserve_tabs is None:
        from doxa.core.config import get_settings

        preserve_tabs = get_settings().ocr_preserve_layout
    if preserve_tabs:
        lines: list[str] = []
        for line in text.splitlines():
            cells = [
                _collapse_spaced_hangul(re.sub(r" +", " ", cell).strip())
                for cell in line.split("\t")
            ]
            cleaned = "\t".join(cells).strip("\t")
            if cleaned:
                lines.append(cleaned)
        return "\n".join(lines)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(_collapse_spaced_hangul(line) for line in lines if line)
