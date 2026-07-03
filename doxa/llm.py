"""로컬 LLM — Ollama HTTP API 호출.

지금은 로컬 Ollama 하나뿐이라 추상 인터페이스는 두지 않는다(YAGNI). 유료 OpenAI 등
'다른 백엔드'가 실제로 필요해지면 그때 인터페이스를 추출한다. stdlib urllib로 호출해
추가 의존성이 없다(스트리밍 미사용, 단발 응답).
"""

from __future__ import annotations

import json
import urllib.request
from functools import lru_cache

from doxa.core.config import get_settings
from doxa.core.exceptions import LLMError


class OllamaLLM:
    def __init__(self, host: str | None = None, model: str | None = None) -> None:
        settings = get_settings()
        self.host = (host or settings.ollama_host).rstrip("/")
        self.model = model or settings.llm_model

    def generate(self, prompt: str, timeout: float = 120.0) -> str:
        """프롬프트를 보내고 생성된 답변 문자열을 받는다."""
        payload = json.dumps(
            {"model": self.model, "prompt": prompt, "stream": False}
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{self.host}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read())
        except Exception as exc:  # 서버 미실행·모델 없음·타임아웃 등
            raise LLMError(f"Ollama 호출 실패: {exc}") from exc
        return data.get("response", "").strip()


@lru_cache
def get_llm() -> OllamaLLM:
    """기본 LLM(캐시된 싱글턴)."""
    return OllamaLLM()
