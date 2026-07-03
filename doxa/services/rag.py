"""RAG — 검색으로 근거를 모아 LLM에게 물어 답을 생성한다.

흐름: 질문 → 하이브리드 검색(Top-K) → 프롬프트(근거+질문) → LLM → 답변 + 출처.
근거에 없는 내용은 지어내지 않도록 프롬프트로 제약한다.
"""

from __future__ import annotations

from doxa.llm import get_llm
from doxa.services.documents import search

_PROMPT = """다음 문서 발췌만을 근거로 질문에 한국어로 답하세요.
발췌에 없는 내용은 지어내지 말고 "문서에서 찾을 수 없습니다"라고 답하세요.

[문서 발췌]
{context}

[질문]
{question}

[답변]"""


def build_prompt(question: str, chunks: list[dict]) -> str:
    """근거 청크와 질문으로 LLM 프롬프트를 만든다(순수 함수)."""
    context = "\n\n".join(f"({i + 1}) {c['text']}" for i, c in enumerate(chunks))
    return _PROMPT.format(context=context or "(근거 없음)", question=question)


def answer(question: str, size: int = 5) -> dict:
    """질문에 대해 검색 근거 기반 답변과 출처를 반환한다."""
    hits = search(question, mode="hybrid", size=size)
    text = get_llm().generate(build_prompt(question, hits))
    return {"question": question, "answer": text, "sources": hits}
