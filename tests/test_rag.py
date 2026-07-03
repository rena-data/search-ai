"""RAG 테스트 — 프롬프트 조립(유닛) + LLM 생성(Ollama 없으면 스킵)."""

from __future__ import annotations

import urllib.request

import pytest

from doxa.services.rag import build_prompt


def test_build_prompt_includes_context_and_question():
    p = build_prompt("매출 얼마?", [{"text": "매출 100억"}, {"text": "실적 개선"}])
    assert "매출 100억" in p
    assert "실적 개선" in p
    assert "매출 얼마?" in p


def test_build_prompt_no_context():
    assert "근거 없음" in build_prompt("질문", [])


def _ollama_up() -> bool:
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


@pytest.mark.skipif(not _ollama_up(), reason="Ollama 미실행")
def test_llm_generates_answer():
    from doxa.llm import get_llm

    out = get_llm().generate("한 단어로만 답하세요. 대한민국의 수도는?")
    assert isinstance(out, str) and out.strip()
