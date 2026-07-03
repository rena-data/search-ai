"""헬스체크 및 루트 라우트."""

from __future__ import annotations

import urllib.request

from fastapi import APIRouter

from doxa import __version__
from doxa.core.config import get_settings
from doxa.schemas.common import HealthResponse
from doxa.search import get_client

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """서비스 생존 여부를 반환한다(로드밸런서/컨테이너 헬스체크용)."""
    settings = get_settings()
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        version=__version__,
        env=settings.app_env,
    )


@router.get("/")
def root() -> dict[str, str]:
    """루트 안내."""
    return {
        "service": "DoXA Enterprise AI Search",
        "docs": "/docs",
        "health": "/health",
    }


@router.get("/status")
def status() -> dict[str, bool]:
    """API·Elasticsearch·Ollama 연결 상태(대시보드용 readiness)."""
    es = False
    try:
        es = bool(get_client().ping())
    except Exception:
        pass
    ollama = False
    try:
        with urllib.request.urlopen(f"{get_settings().ollama_host}/api/tags", timeout=2) as r:
            ollama = r.status == 200
    except Exception:
        pass
    return {"api": True, "elasticsearch": es, "ollama": ollama}
