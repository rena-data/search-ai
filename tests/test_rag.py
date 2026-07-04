"""RAG 테스트 — system 메시지 조립(유닛) + LLM 채팅(Ollama 없으면 스킵)."""

from __future__ import annotations

import urllib.request

import pytest

from doxa.services.rag import _filename_keywords, _target_ext, build_system


def test_filename_keywords_josa_and_filler():
    assert _filename_keywords("회의 파일 몇개?") == ["회의"]        # 조사동형 2글자 보존
    assert _filename_keywords("자소서를 몇개") == ["자소서"]         # 끝 조사 제거
    assert _filename_keywords("아니 자소서 파일 몇개") == ["자소서"]  # 대화 필러 제거


def test_target_ext_handles_negation():
    # 'X 말고 Y' → 부정된 X 건너뛰고 Y
    assert _target_ext("워드파일 말고 hwp한글 파일의 갯수") == "hwp"
    assert _target_ext("엑셀 말고 csv 몇개") == "csv"
    assert _target_ext(".md파일 몇개") == "md"
    assert _target_ext("매출 알려줘") is None  # 확장자 언급 없음


def test_build_system_uses_counts_not_filenames():
    s = build_system(
        files=[{"filename": "a.pdf", "chunks": 3}, {"filename": "b.pdf", "chunks": 1}],
        matches=[{"filename": "a.pdf", "matches": 2}],
        chunks=[{"text": "매출 100억"}],
    )
    assert "총 2개" in s          # 파일 개수
    assert "1개 파일" in s         # 키워드 매칭 파일 수
    assert "매출 100억" in s       # 발췌
    assert "a.pdf" not in s       # 파일명은 넣지 않음(뭉갬 방지)


def test_build_system_empty():
    s = build_system(files=[], matches=[], chunks=[])
    assert "총 0개" in s
    assert "(없음)" in s


def _ollama_up() -> bool:
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


@pytest.mark.skipif(not _ollama_up(), reason="Ollama 미실행")
def test_llm_chat_answers():
    from doxa.llm import get_llm

    out = get_llm().chat("한 단어로만 답하세요.", "대한민국의 수도는?")
    assert isinstance(out, str) and out.strip()
