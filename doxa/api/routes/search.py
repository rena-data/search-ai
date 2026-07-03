"""검색 라우트."""

from __future__ import annotations

from fastapi import APIRouter, Query

from doxa.schemas.document import SearchHit, SearchResponse
from doxa.services import documents as svc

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
