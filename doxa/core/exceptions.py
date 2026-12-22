"""도메인 예외 계층 + FastAPI 예외 핸들러.

모든 애플리케이션 예외는 :class:`DoxaError`를 상속한다 → 경계(api)에서 하나의
핸들러로 일관된 :class:`~doxa.schemas.common.ErrorResponse`(JSON)로 변환한다.
하위 예외(ParserError/OCRError/LLMError/NotFoundError)는 파서·OCR·LLM·라우트에서 실제로
raise되며, 핸들러가 각자의 status_code(HTTP 422/500/502/404)로 매핑한다.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from doxa.schemas.common import ErrorResponse

logger = logging.getLogger(__name__)


class DoxaError(Exception):
    """모든 애플리케이션 예외의 베이스."""

    status_code: int = 500
    code: str = "internal_error"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.__class__.__doc__ or "error"
        super().__init__(self.message)


class ParserError(DoxaError):
    """문서 파싱에 실패했습니다."""

    status_code = 422
    code = "parser_error"


class OCRError(DoxaError):
    """OCR 처리에 실패했습니다."""

    status_code = 422
    code = "ocr_error"


class LLMError(DoxaError):
    """LLM 호출에 실패했습니다."""

    status_code = 502
    code = "llm_error"


class NotFoundError(DoxaError):
    """요청한 리소스를 찾을 수 없습니다."""

    status_code = 404
    code = "not_found"


class AuthenticationError(DoxaError):
    """인증에 실패했습니다."""

    status_code = 401
    code = "authentication_error"


class AuthorizationError(DoxaError):
    """요청한 작업을 수행할 권한이 없습니다."""

    status_code = 403
    code = "authorization_error"


def register_exception_handlers(app: FastAPI) -> None:
    """``DoxaError`` → ``ErrorResponse``(JSON) 변환 핸들러를 등록한다."""

    @app.exception_handler(DoxaError)
    async def _handle_doxa_error(request: Request, exc: DoxaError) -> JSONResponse:
        logger.warning("DoxaError [%s]: %s", exc.code, exc.message)
        payload = ErrorResponse(code=exc.code, message=exc.message)
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())
