"""FastAPI 공통 의존성 — 현재 사용자 인증 및 관리자 권한 검사."""

from __future__ import annotations

from fastapi import Depends, Header

from doxa.api.oidc import get_oidc_verifier, is_oidc_configured, peek_jwt_header
from doxa.core.auth import Principal, decode_access_token, verify_api_key
from doxa.core.config import get_settings
from doxa.core.exceptions import AuthenticationError, AuthorizationError

_ANONYMOUS_ADMIN = Principal(username="anonymous", roles=("admin", "public"), department="all")


def get_current_user(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    authorization: str | None = Header(default=None),
) -> Principal:
    """요청 헤더(X-API-Key 또는 Bearer JWT)에서 현재 주체를 추출한다.

    ``DOXA_API_AUTH_ENABLED=false``(기본값)이면 인증을 생략하고 관리자 권한의 익명 주체를 반환한다.
    """
    settings = get_settings()
    if not settings.api_auth_enabled:
        return _ANONYMOUS_ADMIN

    if x_api_key:
        principal = verify_api_key(x_api_key, settings.api_keys_json)
        if principal is not None:
            return principal
        raise AuthenticationError("유효하지 않은 API Key입니다.")

    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if not token:
            raise AuthenticationError("Bearer 토큰이 비어 있습니다.")
        if is_oidc_configured(settings):
            header = peek_jwt_header(token)
            use_oidc = (
                not settings.jwt_secret
                or header.get("alg") == "RS256"
                or "kid" in header
            )
            if use_oidc:
                return get_oidc_verifier(settings).verify_token(token)
            try:
                return decode_access_token(token, settings.jwt_secret)
            except AuthenticationError:
                return get_oidc_verifier(settings).verify_token(token)
        return decode_access_token(token, settings.jwt_secret)

    raise AuthenticationError("인증이 필요합니다. X-API-Key 또는 Bearer 토큰을 제공하세요.")


def require_admin(user: Principal = Depends(get_current_user)) -> Principal:
    """관리자(``admin`` 역할) 전용 엔드포인트 가드."""
    if not user.is_admin:
        raise AuthorizationError("관리자 권한이 필요합니다.")
    return user


def effective_roles(user: Principal) -> list[str] | None:
    """Elasticsearch ACL 필터에 전달할 역할 목록. 관리자는 None(전체 열람)."""
    return None if user.is_admin else list(user.roles)
