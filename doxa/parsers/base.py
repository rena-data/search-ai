"""파서 포트(추상 인터페이스) + 공통 메타데이터 헬퍼.

모든 파서는 :class:`Parser`를 상속하고 ``parse()`` 하나만 구현한다.
새 포맷 추가 = 새 클래스 1개 → 기존 코드 수정 불필요(개방-폐쇄 원칙, OCP).
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path

from doxa.models.document import ParsedDocument


class Parser(ABC):
    """문서 파서 공통 인터페이스(포트)."""

    #: 이 파서가 처리하는 확장자들(소문자, 점 포함)
    suffixes: tuple[str, ...] = ()

    @abstractmethod
    def parse(self, path: Path) -> ParsedDocument:
        """문서를 읽어 표준 :class:`ParsedDocument`로 변환한다."""

    def supports(self, path: Path) -> bool:
        """이 파서가 해당 파일을 처리할 수 있는지."""
        return path.suffix.lower() in self.suffixes


def fs_created_at(path: Path) -> datetime:
    """파일시스템 기반 생성일 폴백(문서 메타데이터가 없을 때).

    macOS는 생성시각(st_birthtime)을, 그 외는 수정시각(st_mtime)을 쓴다.
    """
    st = path.stat()
    # ponytail: birthtime 없는 OS는 mtime 근사. 생성일이 검색 필터/정렬에 쓰이면 그때 정확도 보강.
    ts = getattr(st, "st_birthtime", st.st_mtime)
    return datetime.fromtimestamp(ts)


_PDF_DATE = re.compile(r"D:(\d{4})(\d{2})(\d{2})(\d{2})?(\d{2})?(\d{2})?")


def parse_pdf_date(raw: str | None) -> datetime | None:
    """PDF 메타데이터 날짜("D:YYYYMMDDHHmmSS...")를 datetime 으로."""
    if not raw:
        return None
    m = _PDF_DATE.match(raw)
    if not m:
        return None
    y, mo, d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    try:
        return datetime(y, mo, d, h, mi, s)
    except ValueError:
        return None
