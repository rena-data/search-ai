"""RAG — 검색 근거 + 문서 메타 수치를 모아 LLM에게 물어 답을 생성한다.

- LLM 호출은 채팅 형식(system=지시·근거, user=질문)이라 지시문 유출이 적고 답이 직접적이다.
- '어떤 파일에 X가 있나' 류는 질문 전체가 아니라 nori로 뽑은 실제 키워드로 매칭한다
  (파일/키워드 같은 잡음 단어로 엉뚱한 파일이 걸리는 문제 방지).
- 정확한 파일명은 작은 LLM이 뭉개므로 프롬프트에서 제외하고 구조화 데이터(files)로 전달한다.
"""

from __future__ import annotations

from collections import Counter

from doxa.llm import get_llm
from doxa.services.documents import (
    extract_keywords,
    files_for_query,
    list_documents,
    search,
)

# 확장자 → 질문에서 그 형식을 가리키는 표현들
_EXT_WORDS = {
    "md": (".md", "마크다운", "markdown"),
    "pdf": ("pdf",),
    "csv": ("csv",),
    "xlsx": ("xlsx", "엑셀", "excel"),
    "docx": ("docx", "워드", "word"),
    "pptx": ("pptx", "파워포인트"),
    "hwp": ("hwp", "한글 파일", "한글파일", "아래아한글"),
    "png": ("png", "jpg", "이미지", "사진", "그림"),
}
_COUNT_WORDS = ("몇", "개수", "갯수", "얼마나", "목록", "리스트", "어떤 파일", "무슨 파일")
_NEG_WORDS = ("말고", "말구", "빼고", "제외", "아니라", "아니고")


def _ext(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def _target_ext(q: str) -> str | None:
    """질문의 대상 확장자. 'X 말고 Y'는 부정된 X 제외, 'X에 …'(파일 속 내용 질문)는 대상 아님."""
    chosen = []
    for ext, words in _EXT_WORDS.items():
        for w in words:
            i = q.find(w)
            if i == -1:
                continue
            after = q[i + len(w) : i + len(w) + 7]
            negated = any(n in after for n in _NEG_WORDS)  # 'X 말고'
            content = after[:1] == "에"  # 'X에/X에서 …' → 파일 속 내용
            if not negated and not content:
                chosen.append(ext)
            break
    return chosen[0] if chosen else None


def _meta_answer(question: str, files: list[dict]) -> dict | None:
    """'X 파일 몇 개?'처럼 파일 개수/목록을 묻는 메타 질문이면 문서 목록에서 바로 답한다.

    ponytail: 개수어(몇/개수…)가 있을 때만 동작. 확장자 표현은 부분일치라 드물게 오검(예 'AMD')
              가능하나 개수어 게이트로 충분히 좁혀진다.
    """
    q = question.lower()
    if not any(w in q for w in _COUNT_WORDS):
        return None
    ext = _target_ext(q)
    if ext and any(w in q for w in ("몇", "개수", "갯수")):  # 파일 '개수'를 물을 때만
        named = [f for f in files if _ext(f["filename"]) == ext]
        head = (
            f"저장된 {ext} 파일은 총 {len(named)}개입니다."
            if named
            else f"저장된 {ext} 파일은 없습니다."
        )
        shown = [{"filename": f["filename"], "matches": f["chunk_count"]} for f in named[:20]]
        return {"answer": head, "files": shown}
    if any(w in q for w in ("파일", "문서")):  # 확장자 없이 전체 개수
        dist = Counter(_ext(f["filename"]) for f in files)
        listed = ", ".join(f"{e or '기타'} {c}개" for e, c in dist.most_common())
        return {"answer": f"저장된 문서는 총 {len(files)}개입니다. (형식별: {listed})", "files": []}
    return None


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
    meta = _meta_answer(question, files)  # 파일 개수/목록 질문은 LLM 없이 정확히 답
    if meta is not None:
        return {"question": question, "answer": meta["answer"], "files": meta["files"], "sources": []}
    keyword = extract_keywords(question)
    matches = files_for_query(keyword) if keyword.strip() else []
    hits = search(question, mode="hybrid", size=size)
    text = get_llm().chat(build_system(files, matches, hits), question)
    return {"question": question, "answer": text, "files": matches, "sources": hits}
