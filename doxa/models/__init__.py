"""모델 계층: 애플리케이션 전반에서 쓰는 데이터 구조(엔티티)."""

from doxa.models.chunk import Chunk, build_chunks
from doxa.models.document import ParsedDocument

__all__ = ["Chunk", "ParsedDocument", "build_chunks"]
