"""로컬 LLM — Ollama HTTP API 호출.

지금은 로컬 Ollama 하나뿐이라 추상 인터페이스는 두지 않는다(YAGNI). 유료 OpenAI 등
'다른 백엔드'가 실제로 필요해지면 그때 인터페이스를 추출한다. stdlib urllib로 호출해
추가 의존성이 없다(스트리밍 미사용, 단발 응답).
"""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Iterator
from functools import lru_cache

from doxa.core.config import get_settings
from doxa.core.exceptions import LLMError


class OllamaLLM:
    def __init__(self, host: str | None = None, model: str | None = None) -> None:
        settings = get_settings()
        self.host = (host or settings.ollama_host).rstrip("/")
        self.model = model or settings.llm_model

    def _build_request(self, system: str, user: str, *, stream: bool) -> urllib.request.Request:
        payload = json.dumps(
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "stream": stream,
            }
        ).encode("utf-8")
        return urllib.request.Request(
            f"{self.host}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
        )

    def chat(self, system: str, user: str, timeout: float = 120.0) -> str:
        """system(지시·근거)과 user(질문)를 분리해 답변을 받는다.

        단일 프롬프트(/api/generate) 대신 채팅 형식을 쓰면 작은 모델이 지시문·근거를
        그대로 되풀이(유출)하는 문제가 줄고, 질문에 더 직접적으로 답한다.
        """
        req = self._build_request(system, user, stream=False)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read())
        except Exception as exc:  # 서버 미실행·모델 없음·타임아웃 등
            raise LLMError(f"Ollama 호출 실패: {exc}") from exc
        return data.get("message", {}).get("content", "").strip()

    def chat_stream(self, system: str, user: str, timeout: float = 120.0) -> Iterator[str]:
        """Ollama `/api/chat` NDJSON 스트림에서 텍스트 토큰 델타를 순차적으로 yield한다."""
        req = self._build_request(system, user, stream=True)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8").strip()
                    if not line:
                        continue
                    data = json.loads(line)
                    delta = data.get("message", {}).get("content", "")
                    if delta:
                        yield delta
                    if data.get("done"):
                        break
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError(f"Ollama 스트리밍 호출 실패: {exc}") from exc


@lru_cache
def get_llm() -> OllamaLLM:
    """기본 LLM(캐시된 싱글턴)."""
    return OllamaLLM()
