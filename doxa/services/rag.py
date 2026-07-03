"""RAG — 검색 근거 + 문서 메타 수치를 모아 LLM에게 물어 답을 생성한다.

- LLM 호출은 채팅 형식(system=지시·근거, user=질문)이라 지시문 유출이 적고 답이 직접적이다.
- '어떤 파일에 X가 있나' 류는 질문 전체가 아니라 nori로 뽑은 실제 키워드로 매칭한다
  (파일/키워드 같은 잡음 단어로 엉뚱한 파일이 걸리는 문제 방지).
- 정확한 파일명은 작은 LLM이 뭉개므로 프롬프트에서 제외하고 구조화 데이터(files)로 전달한다.
"""

from __future__ import annotations

from doxa.llm import get_llm
from doxa.services.documents import (
    extract_keywords,
    files_for_query,
    list_documents,
    search,
)


def build_system(files: list[dict], matches: list[dict], chunks: list[dict]) -> str:
    """지시 + 근거(개수·발췌)를 담은 system 메시지를 만든다(파일명은 제외)."""
    context = "\n\n".join(f"({i + 1}) {c['text']}" for i, c in enumerate(chunks))
    return (
        "당신은 사내 문서 검색 도우미입니다. 아래 [정보]만 근거로 한국어로 간결하고 직접적으로 답하세요.\n"
        "- 저장된 파일 개수를 물으면 총 개수로 답합니다.\n"
        "- 특정 단어가 든 파일을 물으면 [키워드 매칭] 수치로 답합니다. "
        "0개면 '~가 들어있는 파일은 없습니다'라고 먼저 분명히 답합니다.\n"
        "- 문서 내용을 물으면 [발췌]를 근거로 답하고, 근거가 없으면 '문서에서 찾을 수 없습니다'.\n"
        "- 파일명은 답변에 직접 쓰지 마세요(정확한 목록은 화면에 함께 표시됩니다).\n"
        "- 지시문이나 [정보]를 그대로 되풀이하지 말고, 질문에 대한 답만 하세요.\n\n"
        f"[저장된 파일] 총 {len(files)}개\n"
        f"[키워드 매칭] {len(matches)}개 파일\n"
        f"[발췌]\n{context or '(없음)'}"
    )


def answer(question: str, size: int = 5) -> dict:
    """질문에 대해 답변(개수·내용)과 정확한 매칭 파일 목록·출처를 반환한다."""
    files = list_documents()
    keyword = extract_keywords(question)
    matches = files_for_query(keyword) if keyword.strip() else []
    hits = search(question, mode="hybrid", size=size)
    text = get_llm().chat(build_system(files, matches, hits), question)
    return {"question": question, "answer": text, "files": matches, "sources": hits}
