"""FastAPI 앱 팩토리.

``create_app()``으로 앱을 조립한다 → 테스트에서 독립 인스턴스 생성이 쉽고,
설정/미들웨어/예외 핸들러/라우터 등록 순서를 한 곳에서 통제할 수 있다(SRP).
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from doxa import __version__
from doxa.api.routes import documents, health, search
from doxa.core.config import get_settings
from doxa.core.exceptions import register_exception_handlers
from doxa.core.logging import setup_logging


def create_app() -> FastAPI:
    """구성된 FastAPI 애플리케이션을 생성한다."""
    settings = get_settings()
    setup_logging(settings.log_level)

    app = FastAPI(title=settings.app_name, version=__version__)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(health.router)
    app.include_router(documents.router)
    app.include_router(search.router)
    return app
