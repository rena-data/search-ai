"""인증 라우트 — JWT 토큰 발급 및 현재 사용자 조회."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from doxa.api.deps import get_current_user
from doxa.core.auth import Principal, authenticate_user, create_access_token
from doxa.core.config import get_settings

router = APIRouter(prefix="/auth", tags=["auth"])


class TokenRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    roles: list[str]
    department: str


class MeResponse(BaseModel):
    username: str
    roles: list[str]
    department: str
    is_admin: bool


@router.post("/token", response_model=TokenResponse, summary="JWT 액세스 토큰 발급")
def issue_token(req: TokenRequest) -> TokenResponse:
    """아이디/비밀번호를 검증해 HS256 JWT를 발급합니다."""
    settings = get_settings()
    principal = authenticate_user(req.username, req.password, settings)
    token = create_access_token(
        principal,
        secret=settings.jwt_secret,
        expire_minutes=settings.jwt_expire_minutes,
    )
    return TokenResponse(
        access_token=token,
        username=principal.username,
        roles=list(principal.roles),
        department=principal.department,
    )


@router.get("/me", response_model=MeResponse, summary="현재 인증 사용자 정보")
def get_me(user: Principal = Depends(get_current_user)) -> MeResponse:
    """현재 요청에 적용된 사용자·역할·부서 정보를 반환합니다."""
    return MeResponse(
        username=user.username,
        roles=list(user.roles),
        department=user.department,
        is_admin=user.is_admin,
    )
