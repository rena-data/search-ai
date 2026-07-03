"""문서 파서 계층: 포맷별 파서(포트-어댑터) + 레지스트리."""

from doxa.parsers.registry import get_parser, parse_document, supported_suffixes

__all__ = ["get_parser", "parse_document", "supported_suffixes"]
