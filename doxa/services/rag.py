"""RAG — 검색 근거 + 문서 메타 수치를 모아 LLM에게 물어 답을 생성한다.

정확한 파일명은 작은 로컬 LLM이 한글을 뭉갤 수 있어 **프롬프트에 넣지 않는다**.
LLM에는 개수/발췌만 주고(개수·요약·내용 답변 담당), 정확한 파일 목록은 구조화 데이터
(answer()의 files)로 화면에 그대로 전달한다.
"""

from __future__ import annotations

from doxa.llm import get_llm
from doxa.services.documents import files_for_query, list_documents, search

_PROMPT = """당신은 사내 문서 검색 도우미입니다. 아래 [정보]만을 바탕으로 한국어로 간결히 답하세요.
- 저장된 파일 개수를 물으면 → 총 {n_files}개라고 답하세요.
- 특정 단어가 몇 개 파일/몇 건 있는지 물으면 → [키워드 매칭] 수치로 답하세요.
- 문서 내용을 물으면 → [관련 발췌]를 근거로, 근거가 없으면 "문서에서 찾을 수 없습니다"라고 답하세요.
- 파일명은 답변에 직접 쓰지 마세요. 정확한 파일 목록은 화면에 함께 표시됩니다.
지어내지 마세요.

[저장된 파일] 총 {n_files}개
[키워드 매칭] {n_match_files}개 파일에서 발견 (매칭 청크 합계 {total_matches}건)
[관련 발췌]
{context}

[질문]
{question}

[답변]"""


def build_prompt(
    question: str, files: list[dict], matches: list[dict], chunks: list[dict]
) -> str:
    """개수·발췌·질문으로 LLM 프롬프트를 만든다(파일명은 제외 → 뭉갬 방지, 순수 함수)."""
    context = "\n\n".join(f"({i + 1}) {c['text']}" for i, c in enumerate(chunks))
    return _PROMPT.format(
        n_files=len(files),
        n_match_files=len(matches),
        total_matches=sum(m["matches"] for m in matches),
        context=context or "(근거 없음)",
        question=question,
    )


def answer(question: str, size: int = 5) -> dict:
    """질문에 대해 답변(개수·내용)과 정확한 매칭 파일 목록·출처를 반환한다."""
    files = list_documents()
    matches = files_for_query(question)
    hits = search(question, mode="hybrid", size=size)
    text = get_llm().generate(build_prompt(question, files, matches, hits))
    # files(정확한 파일명)는 LLM이 아니라 이 구조화 데이터로 전달한다.
    return {"question": question, "answer": text, "files": matches, "sources": hits}
