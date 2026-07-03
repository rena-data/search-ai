"""RAG 테스트 — 프롬프트 조립(유닛) + LLM 생성(Ollama 없으면 스킵)."""

from __future__ import annotations

import urllib.request

import pytest

from doxa.services.rag import build_prompt


def test_build_prompt_uses_counts_not_filenames():
    p = build_prompt(
        "매출이 어느 파일에 있어?",
        files=[{"filename": "a.pdf", "chunks": 3}, {"filename": "b.pdf", "chunks": 1}],
        matches=[{"filename": "a.pdf", "matches": 2}],
        chunks=[{"text": "매출 100억"}],
    )
    assert "총 2개" in p                    # 파일 개수
    assert "1개 파일에서 발견" in p           # 키워드 매칭 파일 수
    assert "매출 100억" in p                 # 발췌
    assert "매출이 어느 파일에 있어?" in p     # 질문
    assert "a.pdf" not in p                 # 파일명은 프롬프트에 넣지 않음(뭉갬 방지)


def test_build_prompt_empty():
    p = build_prompt("질문", files=[], matches=[], chunks=[])
    assert "근거 없음" in p
    assert "총 0개" in p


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
