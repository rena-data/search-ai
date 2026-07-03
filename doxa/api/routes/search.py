"""검색 라우트."""

from __future__ import annotations

from fastapi import APIRouter, Query

from doxa.schemas.document import AskResponse, FileMatch, SearchHit, SearchResponse
from doxa.services import documents as svc
from doxa.services import rag

router = APIRouter(tags=["search"])


@router.get("/search", response_model=SearchResponse)
def search(
    q: str = Query(..., min_length=1, description="검색어"),
    mode: str = Query("hybrid", pattern="^(bm25|hybrid)$", description="bm25 또는 hybrid"),
    size: int = Query(5, ge=1, le=50),
) -> SearchResponse:
    """키워드(bm25) 또는 키워드+의미(hybrid) 검색."""
    results = svc.search(q, mode=mode, size=size)
    return SearchResponse(query=q, mode=mode, results=[SearchHit(**r) for r in results])


@router.get("/ask", response_model=AskResponse)
def ask(
    q: str = Query(..., min_length=1, description="질문"),
    size: int = Query(5, ge=1, le=20, description="근거로 쓸 청크 수(Top-K)"),
) -> AskResponse:
    """RAG: 검색 근거를 바탕으로 LLM이 답변을 생성한다."""
    result = rag.answer(q, size=size)
    return AskResponse(
        question=result["question"],
        answer=result["answer"],
        files=[FileMatch(**f) for f in result["files"]],
        sources=[SearchHit(**s) for s in result["sources"]],
    )
