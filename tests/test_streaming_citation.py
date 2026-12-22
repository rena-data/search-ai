"""SSE 스트리밍 답변 + 인용([N]) 추출·하이라이트 테스트."""

from __future__ import annotations

import io
import json
import urllib.request

import pytest
from fastapi.testclient import TestClient

from doxa.api.app import create_app
from doxa.core.config import get_settings
from doxa.core.exceptions import LLMError
from doxa.llm import OllamaLLM
from doxa.services import rag


class _FakeStreamResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def test_ollama_chat_stream_parses_ndjson(monkeypatch):
    lines = [
        json.dumps({"message": {"content": "3분기 매출은 "}, "done": False}),
        json.dumps({"message": {"content": "142억 원입니다 [1]."}, "done": False}),
        json.dumps({"message": {"content": ""}, "done": True}),
    ]
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=120.0: _FakeStreamResp(payload))

    llm = OllamaLLM(host="http://localhost:11434", model="qwen2.5:7b")
    chunks = list(llm.chat_stream("sys", "매출?"))
    assert chunks == ["3분기 매출은 ", "142억 원입니다 [1]."]


def test_ollama_chat_stream_wraps_error(monkeypatch):
    def _boom(req, timeout=120.0):
        raise OSError("connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _boom)
    llm = OllamaLLM(host="http://localhost:11434", model="qwen2.5:7b")
    with pytest.raises(LLMError):
        list(llm.chat_stream("sys", "질문"))


def test_build_system_uses_bracket_indices_without_filenames():
    s = rag.build_system(
        files=[{"filename": "secret.pdf", "chunk_count": 2}],
        matches=[],
        chunks=[{"text": "매출 142억"}, {"text": "영업이익률 18.4%"}],
    )
    assert "[1] 매출 142억" in s
    assert "[2] 영업이익률 18.4%" in s
    assert "secret.pdf" not in s


def test_extract_citations_maps_dedupes_and_ignores_out_of_range():
    chunks = [
        {"id": "fin.md#0", "filename": "fin.md", "text": "3분기 매출 142억 원", "score": 0.95},
        {"id": "hr.md#1", "filename": "hr.md", "text": "연차 15일 부여", "score": 0.80},
    ]
    cites = rag.extract_citations("매출은 142억 원이며[1], 연차는 15일입니다[2]. 다시 강조하면[1] [99] [0].", chunks)
    assert [c["index"] for c in cites] == [1, 2]
    assert cites[0]["chunk_id"] == "fin.md#0"
    assert cites[0]["filename"] == "fin.md"
    assert cites[1]["filename"] == "hr.md"
    assert rag.extract_citations("인용 없음", chunks) == []


def _parse_sse(body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur_event = None
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            cur_event = None
            continue
        if line.startswith("event:"):
            cur_event = line[6:].strip()
        elif line.startswith("data:") and cur_event:
            events.append((cur_event, json.loads(line[5:].strip())))
    return events


def test_ask_stream_sse_sequence_and_citations(monkeypatch):
    monkeypatch.setenv("DOXA_API_AUTH_ENABLED", "false")
    get_settings.cache_clear()

    hits = [
        {"id": "finance_q3.md#0", "filename": "finance_q3.md", "text": "3분기 매출은 142억 원입니다.", "score": 0.92}
    ]
    monkeypatch.setattr(rag, "list_documents", lambda roles=None: [{"filename": "finance_q3.md", "chunk_count": 1}])
    monkeypatch.setattr(rag, "extract_keywords", lambda q: "매출")
    monkeypatch.setattr(rag, "files_for_query", lambda kw, roles=None: [{"filename": "finance_q3.md", "matches": 1}])
    monkeypatch.setattr(rag, "search", lambda q, mode="hybrid", size=5, roles=None: hits)

    class _FakeLLM:
        def chat(self, system: str, user: str) -> str:
            return "3분기 매출은 142억 원입니다 [1]."

        def chat_stream(self, system: str, user: str):
            yield "3분기 매출은 "
            yield "142억 원입니다 [1]."

    monkeypatch.setattr(rag, "get_llm", lambda: _FakeLLM())

    client = TestClient(create_app())

    # 1) 기존 /ask 응답에도 citations 포함
    r_ask = client.get("/ask", params={"q": "3분기 매출?"})
    assert r_ask.status_code == 200
    body = r_ask.json()
    assert len(body["citations"]) == 1
    assert body["citations"][0]["index"] == 1
    assert body["citations"][0]["filename"] == "finance_q3.md"

    # 2) /ask/stream SSE 이벤트 시퀀스: sources → token* → done
    r_stream = client.get("/ask/stream", params={"q": "3분기 매출?"})
    assert r_stream.status_code == 200
    assert r_stream.headers["content-type"].startswith("text/event-stream")

    events = _parse_sse(r_stream.text)
    names = [ev[0] for ev in events]
    assert names == ["sources", "token", "token", "done"]
    assert events[0][1]["sources"][0]["filename"] == "finance_q3.md"
    assert events[1][1]["delta"] == "3분기 매출은 "
    assert events[2][1]["delta"] == "142억 원입니다 [1]."
    done = events[3][1]
    assert done["answer"] == "3분기 매출은 142억 원입니다 [1]."
    assert done["citations"][0]["chunk_id"] == "finance_q3.md#0"

    get_settings.cache_clear()


def test_ask_stream_emits_error_event_on_llm_failure(monkeypatch):
    monkeypatch.setenv("DOXA_API_AUTH_ENABLED", "false")
    get_settings.cache_clear()

    monkeypatch.setattr(rag, "list_documents", lambda roles=None: [{"filename": "a.md", "chunk_count": 1}])
    monkeypatch.setattr(rag, "extract_keywords", lambda q: "")
    monkeypatch.setattr(rag, "search", lambda q, mode="hybrid", size=5, roles=None: [])

    class _FailingLLM:
        def chat_stream(self, system: str, user: str):
            raise LLMError("Ollama 다운")
            yield ""  # pragma: no cover

    monkeypatch.setattr(rag, "get_llm", lambda: _FailingLLM())

    client = TestClient(create_app())
    r = client.get("/ask/stream", params={"q": "아무 질문"})
    assert r.status_code == 200
    events = _parse_sse(r.text)
    assert events[-1][0] == "error"
    assert events[-1][1]["code"] == "llm_error"
    get_settings.cache_clear()
