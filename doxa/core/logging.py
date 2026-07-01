"""로깅 설정 — 표준 ``logging`` 기반, stdout 핸들러 1개.

외부 로깅 라이브러리 없이 12-factor 원칙대로 **stdout**에 출력한다(도커/운영에서
수집기가 stdout을 긁어가는 구조). Phase 13에서 검색 로그·응답시간·OCR/Parser 실패
로그 등으로 확장한다.
"""

from __future__ import annotations

import logging
import sys

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"


def setup_logging(level: str = "INFO") -> None:
    """루트 로거를 stdout 핸들러로 **1회** 구성한다(중복 핸들러 방지).

    앱 팩토리/테스트/리로드로 여러 번 호출돼도 핸들러가 누적되지 않도록
    자체 마커(``_doxa``)로 이미 구성됐는지 확인한다.
    """
    root = logging.getLogger()
    root.setLevel(level)

    if any(getattr(h, "_doxa", False) for h in root.handlers):
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    handler._doxa = True  # type: ignore[attr-defined]  # 중복 등록 방지 마커
    root.addHandler(handler)
