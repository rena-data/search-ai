"""임베딩 — 문장을 의미 벡터(숫자 배열)로 바꾼다.

로컬 sentence-transformers 모델 사용(무료). 모델명은 설정(embedding_model)에서 읽고,
무거운 모델 로딩은 첫 사용 시점까지 미룬다(lazy import). ``normalize``로 단위벡터를
만들어 코사인 유사도를 내적으로 계산할 수 있게 한다.

임베딩 백엔드가 지금은 로컬 하나뿐이라 별도 추상 인터페이스는 두지 않는다(YAGNI).
유료 OpenAI 임베딩 등 '다른 종류'가 실제로 필요해지면 그때 인터페이스를 추출한다.
"""

from __future__ import annotations

from functools import lru_cache

from doxa.core.config import get_settings


class Embedder:
    def __init__(self, model_name: str | None = None) -> None:
        self.model_name = model_name or get_settings().embedding_model
        self._model = None  # lazy

    @property
    def model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer  # 무거움 → 지연 로딩

            self._model = SentenceTransformer(self.model_name)
        return self._model

    @property
    def dimension(self) -> int:
        """벡터 차원(인덱스 매핑에 필요) — 샘플 임베딩 길이로 계산(라이브러리 버전 무관)."""
        return len(self.embed_query("_"))

    def embed(self, texts: list[str]) -> list[list[float]]:
        """여러 문장을 벡터 리스트로 변환한다."""
        vectors = self.model.encode(texts, normalize_embeddings=True)
        return [v.tolist() for v in vectors]

    def embed_query(self, text: str) -> list[float]:
        """검색어 한 개를 벡터로 변환한다."""
        return self.embed([text])[0]


@lru_cache
def get_embedder() -> Embedder:
    """기본 임베더(캐시된 싱글턴)."""
    return Embedder()
