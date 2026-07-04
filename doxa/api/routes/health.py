"""헬스체크 및 루트 라우트."""

from __future__ import annotations

import time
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


_STATUS_TTL = 5.0  # 초. 대시보드가 상태를 자주 폴링해도 ES·Ollama ping을 이 간격으로만 실제 수행
# ponytail: 프로세스 로컬 캐시(단일 uvicorn 워커 기준). 다중 워커면 워커별로 캐시됨(문제 없음).
_status_cache: dict[str, object] = {"at": float("-inf"), "val": None}


@router.get("/status", summary="구성요소 연결 상태")
def status() -> dict[str, bool]:
    """**API·Elasticsearch·Ollama** 각각이 연결되는지 true/false로 반환합니다(대시보드 상태 표시용).

    폴링 부하를 줄이려 결과를 짧게(TTL) 캐시한다 — 매 요청마다 ES/Ollama를 ping 하지 않는다.
    """
    now = time.monotonic()
    cached = _status_cache["val"]
    if cached is not None and now - float(_status_cache["at"]) < _STATUS_TTL:  # type: ignore[arg-type]
        return cached  # type: ignore[return-value]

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
    val = {"api": True, "elasticsearch": es, "ollama": ollama}
    _status_cache["at"], _status_cache["val"] = now, val
    return val
