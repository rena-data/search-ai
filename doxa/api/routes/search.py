"""검색 라우트."""

from __future__ import annotations

import json
from collections.abc import Iterator

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from doxa.api.deps import effective_roles, get_current_user
from doxa.core.auth import Principal
from doxa.core.cache import get_query_cache, make_query_cache_key
from doxa.core.config import get_settings
from doxa.core.exceptions import DoxaError
from doxa.schemas.document import AskResponse, Citation, FileMatch, SearchHit, SearchResponse
from doxa.services import documents as svc
from doxa.services import rag

router = APIRouter(tags=["search"])


@router.get("/search", response_model=SearchResponse, summary="문서에서 관련 구절 찾기")
def search(
    q: str = Query(..., min_length=1, description="찾을 검색어. 예: 매출, 실습 환경", examples=["매출"]),
    mode: str = Query(
        "hybrid",
        pattern="^(bm25|dense|hybrid)$",
        description="hybrid=뜻·문맥까지(질문형 OK), dense=의미 벡터 전용, bm25=입력 단어 그대로만",
    ),
    size: int = Query(5, ge=1, le=50, description="가져올 결과 개수(기본 5)"),
    user: Principal = Depends(get_current_user),
) -> SearchResponse:
    """입력한 문서들 중 검색어와 관련된 **구절(청크) 목록**을 돌려줍니다.

    - **mode=hybrid**(기본): 단어가 안 겹쳐도 의미로 찾음. `돈 얼마 벌었어?` → 매출 문서
    - **mode=dense**: 임베딩 벡터 유사도(kNN) 전용 검색
    - **mode=bm25**: 입력 단어가 그대로 든 문서만. 정확한 용어·파일명에 강함
    - 결과의 `text`가 관련 구절, `filename`이 문서명, `score`가 관련도입니다.
    - 문장으로 된 '답'이 필요하면 대신 **/ask** 를 쓰세요.
    """
    settings = get_settings()
    cache = get_query_cache()
    cache_key = make_query_cache_key(q, mode, user, size=size, endpoint="search")
    cache_gen: int | None = None
    if settings.query_cache_enabled:
        cache_gen = cache.generation
        cached = cache.get(cache_key)
        if cached is not None:
            return SearchResponse(**cached)

    results = svc.search(q, mode=mode, size=size, roles=effective_roles(user))
    response = SearchResponse(query=q, mode=mode, results=[SearchHit(**r) for r in results])
    if settings.query_cache_enabled:
        cache.set(cache_key, response.model_dump(), expected_generation=cache_gen)
    return response


def _parse_history_param(raw: str | None) -> list[dict] | None:
    if not raw or not raw.strip():
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, list):
        return None
    return [item for item in parsed if isinstance(item, dict)]


@router.get("/ask", response_model=AskResponse, summary="문서를 근거로 AI에게 질문")
def ask(
    q: str = Query(
        ..., min_length=1, description="자연어 질문. 예: 매출 어때? / .md 파일 몇 개?", examples=["매출 어때?"]
    ),
    size: int = Query(5, ge=1, le=20, description="답변 근거로 볼 구절 수(Top-K, 기본 5)"),
    history: str | None = Query(
        default=None,
        description="최근 대화 이력 JSON 배열(멀티턴 후속 질문 재작성용, 선택)",
    ),
    user: Principal = Depends(get_current_user),
) -> AskResponse:
    """질문을 받아 **문서를 근거로 AI(RAG)가 문장 답변**을 만들어 줍니다.

    - `answer`: AI가 만든 답. 근거가 없으면 '문서에서 찾을 수 없습니다'.
    - `sources`: 답의 근거가 된 구절들. `files`: 관련 파일 목록. `citations`: 인용 번호 매핑.
    - `rewritten_query`: 멀티턴 이력이 전달된 경우 대명사/문맥이 복원된 검색 쿼리.
    - '몇 개/목록' 같은 파일 개수 질문은 문서 목록에서 정확히 세어 답합니다.
    - Ollama(로컬 LLM)가 꺼져 있으면 502를 반환합니다.
    """
    parsed_history = _parse_history_param(history)
    settings = get_settings()
    cache = get_query_cache()
    use_cache = settings.query_cache_enabled and not parsed_history
    cache_key = make_query_cache_key(q, "ask", user, size=size, endpoint="ask")
    cache_gen: int | None = None
    if use_cache:
        cache_gen = cache.generation
        cached = cache.get(cache_key)
        if cached is not None:
            return AskResponse(**cached)

    if parsed_history:
        result = rag.answer(q, size=size, roles=effective_roles(user), history=parsed_history)
    else:
        result = rag.answer(q, size=size, roles=effective_roles(user))
    response = AskResponse(
        question=result["question"],
        rewritten_query=result.get("rewritten_query"),
        retrieval_retried=bool(result.get("retrieval_retried", False)),
        answer=result["answer"],
        files=[FileMatch(**f) for f in result["files"]],
        sources=[SearchHit(**s) for s in result["sources"]],
        citations=[Citation(**c) for c in result.get("citations", [])],
    )
    if use_cache:
        cache.set(cache_key, response.model_dump(), expected_generation=cache_gen)
    return response


def _format_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/ask/stream", summary="문서를 근거로 AI에게 질문 (SSE 스트리밍)")
def ask_stream(
    q: str = Query(..., min_length=1, description="자연어 질문", examples=["매출 어때?"]),
    size: int = Query(5, ge=1, le=20, description="답변 근거로 볼 구절 수(Top-K, 기본 5)"),
    history: str | None = Query(
        default=None,
        description="최근 대화 이력 JSON 배열(멀티턴 후속 질문 재작성용, 선택)",
    ),
    user: Principal = Depends(get_current_user),
) -> StreamingResponse:
    """Server-Sent Events(SSE)로 `sources` → `token` → `done` 이벤트를 실시간 스트리밍합니다."""
    roles = effective_roles(user)
    parsed_history = _parse_history_param(history)

    def _event_gen() -> Iterator[str]:
        try:
            stream = (
                rag.answer_stream(q, size=size, roles=roles, history=parsed_history)
                if parsed_history
                else rag.answer_stream(q, size=size, roles=roles)
            )
            for item in stream:
                yield _format_sse(item["event"], item["data"])
        except DoxaError as exc:
            yield _format_sse("error", {"code": exc.code, "message": exc.message})

    return StreamingResponse(
        _event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
