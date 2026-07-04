"""요청 로깅 미들웨어 (Phase 13 · 관측성).

관측성(observability)의 최소 단위: 요청마다 **상관관계 ID**(request_id)를 부여하고
`method · path · status · 소요시간(ms)`을 stdout 접근 로그로 남긴다. 응답에는
``X-Request-ID`` 헤더를 실어 클라이언트 오류 리포트와 서버 로그를 잇는다.

외부 APM/의존성 없이 stdlib(logging·uuid·time)만 사용한다(YAGNI). 수집기는
stdout을 긁어가는 12-factor 구조를 그대로 따른다.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger("doxa.access")


async def log_requests(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """요청 1건을 감싸 request_id·소요시간과 함께 접근 로그를 남긴다."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        elapsed = (time.perf_counter() - start) * 1000
        # 예외는 전역 핸들러가 응답으로 변환하지만, 접근 로그에도 실패를 남긴다.
        logger.exception(
            "%s %s → ERROR (%.1fms) [%s]",
            request.method,
            request.url.path,
            elapsed,
            request_id,
        )
        raise
    elapsed = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = request_id
    logger.info(
        "%s %s → %s (%.1fms) [%s]",
        request.method,
        request.url.path,
        response.status_code,
        elapsed,
        request_id,
    )
    return response
