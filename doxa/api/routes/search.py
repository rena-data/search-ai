"""검색 라우트."""

from __future__ import annotations

from fastapi import APIRouter, Query

from doxa.schemas.document import AskResponse, FileMatch, SearchHit, SearchResponse
from doxa.services import documents as svc
from doxa.services import rag

router = APIRouter(tags=["search"])


@router.get("/search", response_model=SearchResponse, summary="문서에서 관련 구절 찾기")
def search(
    q: str = Query(..., min_length=1, description="찾을 검색어. 예: 매출, 실습 환경", examples=["매출"]),
    mode: str = Query(
        "hybrid",
        pattern="^(bm25|hybrid)$",
        description="hybrid=뜻·문맥까지(질문형 OK), bm25=입력 단어 그대로만",
    ),
    size: int = Query(5, ge=1, le=50, description="가져올 결과 개수(기본 5)"),
) -> SearchResponse:
    """입력한 문서들 중 검색어와 관련된 **구절(청크) 목록**을 돌려줍니다.

    - **mode=hybrid**(기본): 단어가 안 겹쳐도 의미로 찾음. `돈 얼마 벌었어?` → 매출 문서
    - **mode=bm25**: 입력 단어가 그대로 든 문서만. 정확한 용어·파일명에 강함
    - 결과의 `text`가 관련 구절, `filename`이 문서명, `score`가 관련도입니다.
    - 문장으로 된 '답'이 필요하면 대신 **/ask** 를 쓰세요.
    """
    results = svc.search(q, mode=mode, size=size)
    return SearchResponse(query=q, mode=mode, results=[SearchHit(**r) for r in results])


@router.get("/ask", response_model=AskResponse, summary="문서를 근거로 AI에게 질문")
def ask(
    q: str = Query(
        ..., min_length=1, description="자연어 질문. 예: 매출 어때? / .md 파일 몇 개?", examples=["매출 어때?"]
    ),
    size: int = Query(5, ge=1, le=20, description="답변 근거로 볼 구절 수(Top-K, 기본 5)"),
) -> AskResponse:
    """질문을 받아 **문서를 근거로 AI(RAG)가 문장 답변**을 만들어 줍니다.

    - `answer`: AI가 만든 답. 근거가 없으면 '문서에서 찾을 수 없습니다'.
    - `sources`: 답의 근거가 된 구절들. `files`: 관련 파일 목록.
    - '몇 개/목록' 같은 파일 개수 질문은 문서 목록에서 정확히 세어 답합니다.
    - Ollama(로컬 LLM)가 꺼져 있으면 502를 반환합니다.
    """
    result = rag.answer(q, size=size)
    return AskResponse(
        question=result["question"],
        answer=result["answer"],
        files=[FileMatch(**f) for f in result["files"]],
        sources=[SearchHit(**s) for s in result["sources"]],
    )
