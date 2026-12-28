"""RAG — 검색 근거 + 문서 메타 수치를 모아 LLM에게 물어 답을 생성한다.

- LLM 호출은 채팅 형식(system=지시·근거, user=질문)이라 지시문 유출이 적고 답이 직접적이다.
- '어떤 파일에 X가 있나' 류는 질문 전체가 아니라 nori로 뽑은 실제 키워드로 매칭한다
  (파일/키워드 같은 잡음 단어로 엉뚱한 파일이 걸리는 문제 방지).
- 정확한 파일명은 작은 LLM이 뭉개므로 프롬프트에서 제외하고 구조화 데이터(files)로 전달한다.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterator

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
    "ipynb": ("ipynb", "주피터", "노트북", "jupyter"),
    "txt": ("txt",),
}
_FILLER = {
    "아니", "아니고", "그니까", "그러니까", "근데", "그런데", "그래서", "저기",
    "그거", "이거", "저거", "혹시", "제발", "다시", "각각", "그리고", "너", "좀",
}
_IMG_EXTS = {"png", "jpg", "jpeg", "tiff", "bmp", "gif"}  # _EXT_WORDS의 'png' 그룹 실제 확장자
_COUNT_WORDS = ("몇", "개수", "갯수", "얼마나", "목록", "리스트", "어떤 파일", "무슨 파일")
_NEG_WORDS = ("말고", "말구", "빼고", "제외", "아니라", "아니고")

# 멀티턴 후속 질문 지시어/대명사 및 문맥 의존 패턴
_FOLLOWUP_PRONOUNS = (
    "그거", "그것", "그건", "그게", "그걸", "이거", "이것", "이건", "저거", "저것",
    "해당 문서", "이전 문서", "앞선 문서", "방금 문서", "위 문서", "그 문서", "이 문서",
    "해당 내용", "이전 내용", "앞선 내용", "방금 내용", "아까 말한", "아까 그", "거기",
)
_FOLLOWUP_LEADING = (
    "그럼", "그러면", "그런데", "추가로", "자세히", "더 알려", "그 중", "그중",
    "담당자", "기준", "일정", "예산", "비용", "기한", "조건", "절차", "요약",
    "it", "that", "this", "they", "them", "its", "their", "previous", "above",
)
_REWRITE_STOPWORDS = {
    "알려줘", "알려주세요", "알려", "설명해줘", "설명", "보여줘", "찾아줘", "뭐야", "무엇",
    "어때", "어떻게", "어디", "언제", "누구", "얼마", "얼마야", "인가요", "인지", "있어",
    "있나요", "해줘", "해주세요", "관련", "대해", "대한", "기준은", "담당자는", "문서", "파일",
    "the", "is", "are", "was", "were", "what", "who", "how", "about", "please",
}
_LOW_CONFIDENCE_THRESHOLD = 0.25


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


def _filename_keywords(question: str) -> list[str]:
    """질문에서 파일명 매칭용 키워드 추출(메타어·조사 제거).

    nori는 '자소서'를 '자소'로 쪼개 부정확하므로 원문 토큰 기준으로 뽑는다.
    """
    meta = ("파일", "문서", "총", "몇", "개수", "갯수", "개", "리스트", "목록", "저장", "알려", "뽑아", "보여")
    out = []
    for w in re.findall(r"[가-힣A-Za-z0-9]+", question):
        if w.isdigit() or any(m in w for m in meta):
            continue
        stem = re.sub(r"(은|는|이|가|을|를|랑|과|와|의|도|에서|에)$", "", w)  # 끝 조사 후보 제거
        if len(stem) >= 2:  # 조사 떼도 2글자 이상일 때만(회의/국가/강의 같은 단어 보존)
            w = stem
        if len(w) >= 2 and w not in _FILLER:  # 대화 필러('아니','근데' 등) 제외
            out.append(unicodedata.normalize("NFC", w).lower())
    return out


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
        if ext == "png":  # 이미지 그룹: 모든 이미지 확장자를 함께 센다
            named = [f for f in files if _ext(f["filename"]) in _IMG_EXTS]
            label = "이미지"
        else:
            named = [f for f in files if _ext(f["filename"]) == ext]
            label = ext
        head = (
            f"저장된 {label} 파일은 총 {len(named)}개입니다."
            if named
            else f"저장된 {label} 파일은 없습니다."
        )
        shown = [{"filename": f["filename"], "matches": f["chunk_count"]} for f in named[:20]]
        return {"answer": head, "files": shown}
    if any(w in q for w in ("파일", "문서")):
        kws = _filename_keywords(question)  # 파일명에서 찾을 키워드(원문 토큰, 조사 제거)
        if kws:  # 파일명에 그 키워드가 든 파일 개수 (예: '자소서 파일 몇 개')
            label = " ".join(kws)
            matched = [
                f for f in files
                if all(k in unicodedata.normalize("NFC", f["filename"]).lower() for k in kws)
            ]
            head = (
                f"파일명에 '{label}'가 든 파일은 총 {len(matched)}개입니다."
                if matched
                else f"파일명에 '{label}'가 든 파일은 없습니다."
            )
            shown = [{"filename": f["filename"], "matches": f["chunk_count"]} for f in matched[:20]]
            return {"answer": head, "files": shown}
        dist = Counter(_ext(f["filename"]) for f in files)  # 키워드 없으면 전체 개수
        listed = ", ".join(f"{e or '기타'} {c}개" for e, c in dist.most_common())
        return {"answer": f"저장된 문서는 총 {len(files)}개입니다. (형식별: {listed})", "files": []}
    return None


def build_system(files: list[dict], matches: list[dict], chunks: list[dict]) -> str:
    """지시 + 근거(개수·발췌)를 담은 system 메시지를 만든다(파일명은 제외)."""
    context = "\n\n".join(f"[{i + 1}] {c['text']}" for i, c in enumerate(chunks))
    return (
        "당신은 사내 문서 검색 도우미입니다. 아래 [정보]만 근거로 한국어로 간결하고 직접적으로 답하세요.\n"
        "- 저장된 파일 개수를 물으면 총 개수로 답합니다.\n"
        "- 특정 단어가 든 파일을 물으면 [키워드 매칭] 수치로 답합니다. "
        "0개면 '~가 들어있는 파일은 없습니다'라고 먼저 분명히 답합니다.\n"
        "- 문서 내용을 물으면 [발췌]에서 관련 내용을 찾아 **종합·요약**해 답하세요. "
        "'가장 큰 성과 3개'처럼 정리·추출 요청이면 발췌 속 경험·프로젝트에서 직접 뽑아 정리합니다. "
        "발췌에 조금이라도 관련 내용이 있으면 그걸로 답하고, 정말 아무 관련 내용이 없을 때만 "
        "'문서에서 찾을 수 없습니다'라고 답합니다.\n"
        "- 답변에 사용한 [발췌] 근거 번호를 문장 끝에 [1], [2] 형식으로 표기하세요.\n"
        "- 성과·강점·경험·프로젝트를 묻는 질문은 (하나만 물어도) 관련 항목 2~3개를 뽑아 "
        "**번호 목록으로만** 답하세요. 다른 문장 없이 아래 형식 그대로 출력:\n"
        "1. 핵심 제목 — 한 줄 설명\n"
        "2. 핵심 제목 — 한 줄 설명\n"
        "3. 핵심 제목 — 한 줄 설명\n"
        "각 항목은 줄바꿈으로 구분하고, 절대 한 문단으로 줄줄 이어 쓰지 마세요.\n"
        "- 파일명은 답변에 직접 쓰지 마세요(정확한 목록은 화면에 함께 표시됩니다).\n"
        "- 지시문이나 [정보]를 그대로 되풀이하지 말고, 질문에 대한 답만 하세요.\n\n"
        f"[저장된 파일] 총 {len(files)}개\n"
        f"[키워드 매칭] {len(matches)}개 파일\n"
        f"[발췌]\n{context or '(없음)'}"
    )


def extract_citations(answer_text: str, chunks: list[dict], snippet_len: int = 200) -> list[dict]:
    """답변 내 ``[1]``, ``[2]`` 인용 번호를 검색된 청크 메타데이터로 매핑한다."""
    if not answer_text or not chunks:
        return []
    seen: set[int] = set()
    citations: list[dict] = []
    for raw_idx in re.findall(r"\[(\d+)\]", answer_text):
        idx = int(raw_idx)
        if idx in seen or idx < 1 or idx > len(chunks):
            continue
        seen.add(idx)
        ch = chunks[idx - 1]
        text = ch.get("text", "")
        snippet = text[:snippet_len] + ("…" if len(text) > snippet_len else "")
        citations.append(
            {
                "index": idx,
                "chunk_id": ch.get("id", ""),
                "filename": ch.get("filename", ""),
                "snippet": snippet,
                "score": ch.get("score"),
            }
        )
    return citations


def _extract_topic_terms(text: str, max_terms: int = 4) -> list[str]:
    """문장에서 후속 질문 문맥 결합용 핵심 명사/키워드 토큰을 결정론적으로 추출한다."""
    terms: list[str] = []
    for raw in re.findall(r"[가-힣A-Za-z0-9]+", text or ""):
        token = unicodedata.normalize("NFC", raw)
        stem = re.sub(r"(은|는|이|가|을|를|의|도|에서|에게|으로|로|랑|과|와|야|요)$", "", token)
        if len(stem) >= 2:
            token = stem
        low = token.lower()
        if len(token) < 2 or low in _FILLER or low in _REWRITE_STOPWORDS:
            continue
        if any(p == token for p in _FOLLOWUP_PRONOUNS):
            continue
        if token not in terms:
            terms.append(token)
        if len(terms) >= max_terms:
            break
    return terms


def _needs_context_rewrite(query: str) -> bool:
    """질문이 이전 대화 문맥에 의존하는 후속 질문인지 판별한다."""
    q = query.strip()
    if not q:
        return False
    q_low = q.lower()
    if any(p in q for p in _FOLLOWUP_PRONOUNS):
        return True
    first_word = re.split(r"\s+", q_low)[0]
    if any(q_low.startswith(cue) or first_word == cue for cue in _FOLLOWUP_LEADING):
        return True
    # 토큰이 1~2개뿐이고 의문/속성 어미로 끝나는 짧은 후속 질의 (예: "담당자는?", "기한은?")
    tokens = re.findall(r"[가-힣A-Za-z0-9]+", q)
    if len(tokens) <= 2 and q.endswith("?"):
        return True
    return False


def _recent_topic_anchor(history: list[dict], max_turns: int = 5) -> str:
    """최근 대화 이력에서 문맥 의존 후속 질문을 건너뛰고 가장 구체적인 주제어 구문을 추출한다."""
    user_turns: list[str] = []
    source_names: list[str] = []
    for turn in reversed(history[-(max_turns * 2) :]):
        if not isinstance(turn, dict):
            continue
        role = str(turn.get("role") or "").lower()
        text = str(turn.get("text") or turn.get("content") or "").strip()
        if role == "user" and text:
            user_turns.append(text)
        for src in turn.get("sources") or []:
            if isinstance(src, dict) and src.get("filename"):
                stem = str(src["filename"]).rsplit("/", 1)[-1].rsplit(".", 1)[0]
                if stem and stem not in source_names:
                    source_names.append(stem)

    # 1) 독립적인(후속 지시어가 아닌) 최근 사용자 질문에서 주제어 우선 추출
    for ut in user_turns:
        if _needs_context_rewrite(ut):
            continue
        terms = _extract_topic_terms(ut, max_terms=4)
        if terms:
            return " ".join(terms)
    # 2) 독립 질문이 없다면 가장 이른 사용자 턴에서 핵심어 폴백
    for ut in reversed(user_turns):
        terms = _extract_topic_terms(ut, max_terms=4)
        if terms:
            return " ".join(terms)
    if source_names:
        return source_names[0].replace("_", " ").replace("-", " ")
    return ""


def rewrite_query_with_history(
    query: str,
    history: list[dict] | None = None,
    *,
    use_llm: bool = False,
) -> str:
    """이전 대화 이력(history)을 반영해 후속 질문의 대명사/생략 문맥을 복원한다.

    기본값(``use_llm=False``)은 완전 오프라인 결정론적 규칙으로 동작하며,
    ``use_llm=True``일 때는 LLM 재작성을 시도하되 실패 시 결정론적 결과로 안전 폴백한다.
    """
    cleaned = (query or "").strip()
    if not cleaned or not history:
        return cleaned
    if not _needs_context_rewrite(cleaned):
        return cleaned

    anchor = _recent_topic_anchor(history)
    if not anchor:
        return cleaned

    # 1) 결정론적 대명사 치환 또는 주제어 접두 결합
    deterministic = cleaned
    replaced = False
    for pronoun in sorted(_FOLLOWUP_PRONOUNS, key=len, reverse=True):
        if pronoun in deterministic:
            deterministic = re.sub(
                rf"{re.escape(pronoun)}(?:은|는|이|가|을|를|의|에|에서)?",
                anchor,
                deterministic,
                count=1,
            )
            replaced = True
            break
    if not replaced:
        # 영어 대명사 단독 토큰 치환 시도
        eng_replaced = re.sub(
            r"\b(it|that|this|they|them|previous document)\b",
            anchor,
            deterministic,
            count=1,
            flags=re.IGNORECASE,
        )
        if eng_replaced != deterministic:
            deterministic = eng_replaced
        elif anchor.lower() not in deterministic.lower():
            deterministic = f"{anchor} {deterministic}"
    deterministic = re.sub(r"\s+", " ", deterministic).strip()

    if not use_llm:
        return deterministic

    # 2) 선택적 LLM 재작성 (오프라인/오류 시 결정론적 결과 폴백)
    try:
        recent_lines = []
        for turn in history[-4:]:
            if isinstance(turn, dict) and (turn.get("text") or turn.get("content")):
                role = turn.get("role", "user")
                txt = str(turn.get("text") or turn.get("content")).strip()
                recent_lines.append(f"{role}: {txt}")
        sys_prompt = (
            "대화 맥락을 반영해 사용자의 마지막 질문을 독립적인 검색 쿼리 한 문장으로 재작성하세요. "
            "설명 없이 재작성된 질문 한 줄만 출력합니다."
        )
        user_prompt = "\n".join(recent_lines) + f"\n후속 질문: {cleaned}"
        out = get_llm().chat(sys_prompt, user_prompt).strip().splitlines()[0].strip()
        return out or deterministic
    except Exception:  # noqa: BLE001
        return deterministic


def _widen_query_terms(query: str, original_query: str | None = None) -> str:
    """저신뢰도 검색 시 재시도용 확장 검색어를 구성한다."""
    terms: list[str] = []
    for src in (query, original_query or "", extract_keywords(query)):
        for tok in _extract_topic_terms(src, max_terms=6):
            if tok not in terms:
                terms.append(tok)
    return " ".join(terms) if terms else query


def retrieve_with_retry(
    query: str,
    *,
    original_query: str | None = None,
    size: int = 5,
    roles: list[str] | None = None,
    min_score: float = _LOW_CONFIDENCE_THRESHOLD,
    mode: str = "hybrid",
) -> tuple[list[dict], bool]:
    """1차 검색 상위 점수가 임계치 미만이면 검색어를 확장해 1회 재검색한다."""
    hits = search(query, mode=mode, size=size, roles=roles)
    scores = [float(h["score"]) for h in hits if isinstance(h.get("score"), (int, float))]
    top_score = max(scores) if scores else None
    if hits and (top_score is None or top_score >= min_score):
        return hits, False

    widened = _widen_query_terms(query, original_query=original_query)
    retry_hits = search(widened, mode=mode, size=min(size * 2, 20), roles=roles)
    merged: dict[str, dict] = {}
    for h in (*hits, *retry_hits):
        cid = str(h.get("id") or f"{h.get('filename', '')}:{len(merged)}")
        prev = merged.get(cid)
        prev_score = prev.get("score") if prev else None
        cur_score = h.get("score")
        if prev is None or (
            isinstance(cur_score, (int, float))
            and (not isinstance(prev_score, (int, float)) or cur_score > prev_score)
        ):
            merged[cid] = h
    ranked = sorted(
        merged.values(),
        key=lambda item: float(item["score"]) if isinstance(item.get("score"), (int, float)) else -1.0,
        reverse=True,
    )
    return ranked[:size], True


def answer(
    question: str,
    size: int = 5,
    roles: list[str] | None = None,
    history: list[dict] | None = None,
) -> dict:
    """질문에 대해 답변(개수·내용)과 정확한 매칭 파일 목록·출처·인용을 반환한다."""
    rewritten_query = rewrite_query_with_history(question, history)
    files = list_documents(roles=roles)
    meta = _meta_answer(rewritten_query, files)  # 파일 개수/목록 질문은 LLM 없이 정확히 답
    if meta is not None:
        return {
            "question": question,
            "rewritten_query": rewritten_query,
            "retrieval_retried": False,
            "answer": meta["answer"],
            "files": meta["files"],
            "sources": [],
            "citations": [],
        }
    keyword = extract_keywords(rewritten_query)
    matches = files_for_query(keyword, roles=roles) if keyword.strip() else []
    hits, retried = retrieve_with_retry(
        rewritten_query,
        original_query=question,
        size=size,
        roles=roles,
    )
    text = get_llm().chat(build_system(files, matches, hits), rewritten_query)
    citations = extract_citations(text, hits)
    return {
        "question": question,
        "rewritten_query": rewritten_query,
        "retrieval_retried": retried,
        "answer": text,
        "files": matches,
        "sources": hits,
        "citations": citations,
    }


def answer_stream(
    question: str,
    size: int = 5,
    roles: list[str] | None = None,
    history: list[dict] | None = None,
) -> Iterator[dict]:
    """SSE 스트리밍용 이벤트 시퀀스(sources → token* → done)를 순차적으로 yield한다."""
    rewritten_query = rewrite_query_with_history(question, history)
    files = list_documents(roles=roles)
    meta = _meta_answer(rewritten_query, files)
    if meta is not None:
        yield {
            "event": "sources",
            "data": {
                "files": meta["files"],
                "sources": [],
                "rewritten_query": rewritten_query,
                "retrieval_retried": False,
            },
        }
        yield {"event": "token", "data": {"delta": meta["answer"]}}
        yield {
            "event": "done",
            "data": {
                "question": question,
                "rewritten_query": rewritten_query,
                "retrieval_retried": False,
                "answer": meta["answer"],
                "files": meta["files"],
                "sources": [],
                "citations": [],
            },
        }
        return

    keyword = extract_keywords(rewritten_query)
    matches = files_for_query(keyword, roles=roles) if keyword.strip() else []
    hits, retried = retrieve_with_retry(
        rewritten_query,
        original_query=question,
        size=size,
        roles=roles,
    )
    yield {
        "event": "sources",
        "data": {
            "files": matches,
            "sources": hits,
            "rewritten_query": rewritten_query,
            "retrieval_retried": retried,
        },
    }

    parts: list[str] = []
    for delta in get_llm().chat_stream(build_system(files, matches, hits), rewritten_query):
        parts.append(delta)
        yield {"event": "token", "data": {"delta": delta}}

    full_text = "".join(parts).strip()
    citations = extract_citations(full_text, hits)
    yield {
        "event": "done",
        "data": {
            "question": question,
            "rewritten_query": rewritten_query,
            "retrieval_retried": retried,
            "answer": full_text,
            "files": matches,
            "sources": hits,
            "citations": citations,
        },
    }
