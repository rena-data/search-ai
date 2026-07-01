"""경계(API) 공통 Pydantic 계약."""

from __future__ import annotations

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """헬스체크 응답."""

    status: str
    app: str
    version: str
    env: str


class ErrorResponse(BaseModel):
    """일관된 오류 응답 봉투."""

    code: str
    message: str
