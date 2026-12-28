"""FastAPI 앱 팩토리.

``create_app()``으로 앱을 조립한다 → 테스트에서 독립 인스턴스 생성이 쉽고,
설정/미들웨어/예외 핸들러/라우터 등록 순서를 한 곳에서 통제할 수 있다(SRP).
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from doxa import __version__
from doxa.api.middleware import log_requests
from doxa.api.routes import auth, connectors, documents, health, search
from doxa.core.cache import reset_query_cache
from doxa.core.config import get_settings
from doxa.core.exceptions import register_exception_handlers
from doxa.core.logging import setup_logging


def create_app() -> FastAPI:
    """구성된 FastAPI 애플리케이션을 생성한다."""
    settings = get_settings()
    setup_logging(settings.log_level)
    reset_query_cache(
        max_size=settings.query_cache_max_size,
        ttl_seconds=settings.query_cache_ttl_seconds,
    )

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "사내 문서를 색인하고 **검색**·**AI 답변(RAG)**을 제공하는 API입니다. "
            "아래 각 항목의 **Try it out** 버튼으로 바로 실행해볼 수 있습니다.\n\n"
            "### 처음이라면 이 순서로\n"
            "1. **POST /upload** — 파일 하나를 올리면 자동으로 검색 가능한 상태가 됩니다. "
            "(여러 폴더 일괄 색인은 터미널에서 `python -m scripts.ingest_folder <폴더>`)\n"
            "2. **GET /search** — 올린 문서에서 키워드/의미로 관련 구절을 찾습니다.\n"
            "3. **GET /ask** — 질문하면 문서를 근거로 AI가 답을 만들어 줍니다.\n"
            "4. **GET /documents**, **GET /document/{filename}** — 목록·내용 확인, "
            "**DELETE**·**POST /restore** 로 삭제·복구.\n\n"
            "> 로컬 전용 데모 API라 자체 로그인은 없습니다(외부에 노출하지 마세요)."
        ),
        openapi_tags=[
            {"name": "auth", "description": "인증 토큰 발급(JWT) · 현재 사용자 조회"},
            {"name": "search", "description": "관련 구절 검색 · 문서 근거 기반 AI 질의응답(RAG)"},
            {"name": "documents", "description": "문서 업로드 · 목록 · 조회 · 삭제 · 복구"},
            {"name": "connectors", "description": "엔터프라이즈 커넥터(Notion/Slack/로컬) 증분 동기화 및 상태 조회"},
            {"name": "health", "description": "서비스 상태 점검(API·Elasticsearch·Ollama)"},
        ],
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.middleware("http")(log_requests)  # 접근 로그 + request_id (CORS보다 바깥에서 전체 시간 측정)

    register_exception_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(documents.router)
    app.include_router(connectors.router)
    app.include_router(search.router)
    return app
