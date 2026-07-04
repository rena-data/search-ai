"""파서 포트(추상 인터페이스).

모든 파서는 :class:`Parser`를 상속하고 ``parse()`` 하나만 구현한다.
새 포맷 추가 = 새 클래스 1개 → 기존 코드 수정 불필요(개방-폐쇄 원칙, OCP).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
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
