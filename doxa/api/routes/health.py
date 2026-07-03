"""헬스체크 및 루트 라우트."""

from __future__ import annotations

import urllib.request

from fastapi import APIRouter

from doxa import __version__
from doxa.core.config import get_settings
from doxa.schemas.common import HealthResponse
from doxa.search import get_client

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="API 생존 확인")
def health() -> HealthResponse:
    """API 서버가 살아있는지 확인합니다(앱 이름·버전·환경 반환). 로드밸런서/컨테이너 헬스체크용."""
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


@router.get("/status", summary="구성요소 연결 상태")
def status() -> dict[str, bool]:
    """**API·Elasticsearch·Ollama** 각각이 연결되는지 true/false로 반환합니다(대시보드 상태 표시용)."""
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
