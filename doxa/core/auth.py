"""인증(API Key + HS256 JWT) 및 주체(Principal) 모델.

외부 암호화 패키지(PyJWT/python-jose) 없이 Python 표준 라이브러리(hmac, hashlib, base64, json)만으로
RFC 7519 호환 HS256 JWT를 생성·검증한다.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass, field

from doxa.core.config import Settings
from doxa.core.exceptions import AuthenticationError


@dataclass(frozen=True)
class Principal:
    """인증된 요청 주체(사용자 또는 API 키 소유자)."""

    username: str
    roles: tuple[str, ...] = field(default_factory=lambda: ("public",))
    department: str = "general"

    @property
    def is_admin(self) -> bool:
        return "admin" in self.roles


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    try:
        return base64.urlsafe_b64decode(segment + padding)
    except Exception as exc:
        raise AuthenticationError("유효하지 않은 토큰 인코딩입니다.") from exc


def create_access_token(
    principal: Principal,
    secret: str,
    expire_minutes: int = 480,
) -> str:
    """HS256 서명 JWT를 생성한다."""
    if not secret:
        raise AuthenticationError("JWT 서명 키(DOXA_JWT_SECRET)가 설정되지 않았습니다.")
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": principal.username,
        "roles": list(principal.roles),
        "dept": principal.department,
        "iat": now,
        "exp": now + int(expire_minutes * 60),
    }
    h_seg = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_seg = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_seg}.{p_seg}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{h_seg}.{p_seg}.{_b64url_encode(sig)}"


def decode_access_token(token: str, secret: str) -> Principal:
    """HS256 JWT를 검증하고 Principal을 복원한다. 실패 시 AuthenticationError."""
    if not secret:
        raise AuthenticationError("JWT 서명 키(DOXA_JWT_SECRET)가 설정되지 않았습니다.")
    parts = token.split(".")
    if len(parts) != 3:
        raise AuthenticationError("잘못된 JWT 형식입니다.")
    h_seg, p_seg, s_seg = parts
    try:
        header = json.loads(_b64url_decode(h_seg))
        payload = json.loads(_b64url_decode(p_seg))
    except AuthenticationError:
        raise
    except Exception as exc:
        raise AuthenticationError("JWT 페이로드를 해석할 수 없습니다.") from exc

    if header.get("alg") != "HS256":
        raise AuthenticationError("지원하지 않는 JWT 알고리즘입니다.")

    signing_input = f"{h_seg}.{p_seg}".encode("ascii")
    expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    actual_sig = _b64url_decode(s_seg)
    if not hmac.compare_digest(expected_sig, actual_sig):
        raise AuthenticationError("JWT 서명이 유효하지 않습니다.")

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or time.time() >= exp:
        raise AuthenticationError("만료된 토큰입니다.")

    sub = payload.get("sub")
    if not sub or not isinstance(sub, str):
        raise AuthenticationError("토큰에 사용자 식별자(sub)가 없습니다.")

    raw_roles = payload.get("roles") or ["public"]
    roles = tuple(str(r) for r in raw_roles)
    dept = str(payload.get("dept") or "general")
    return Principal(username=sub, roles=roles, department=dept)


def _parse_json_dict(raw: str) -> dict:
    if not raw or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def verify_api_key(api_key: str, api_keys_json: str) -> Principal | None:
    """설정된 API Key 매핑에서 상수 시간 비교로 Principal을 찾는다."""
    entries = _parse_json_dict(api_keys_json)
    for configured_key, meta in entries.items():
        if hmac.compare_digest(api_key.encode("utf-8"), str(configured_key).encode("utf-8")):
            if isinstance(meta, dict):
                username = str(meta.get("username") or "api-user")
                roles = tuple(str(r) for r in (meta.get("roles") or ["public"]))
                department = str(meta.get("department") or "general")
                return Principal(username=username, roles=roles, department=department)
            if isinstance(meta, list):
                return Principal(username="api-user", roles=tuple(str(r) for r in meta))
    return None


def authenticate_user(username: str, password: str, settings: Settings) -> Principal:
    """아이디/비밀번호로 사용자를 검증하고 Principal을 반환한다."""
    users = _parse_json_dict(settings.auth_users_json)
    if users:
        entry = users.get(username)
        if isinstance(entry, dict):
            expected_pw = str(entry.get("password") or "")
            if expected_pw and hmac.compare_digest(password.encode("utf-8"), expected_pw.encode("utf-8")):
                roles = tuple(str(r) for r in (entry.get("roles") or ["public"]))
                dept = str(entry.get("department") or "general")
                return Principal(username=username, roles=roles, department=dept)
        raise AuthenticationError("아이디 또는 비밀번호가 올바르지 않습니다.")

    # auth_users_json 미설정 시 기존 Streamlit 로그인 환경변수(DOXA_LOGIN_USER/PW)와 호환
    exp_u = os.getenv("DOXA_LOGIN_USER", "admin")
    exp_p = os.getenv("DOXA_LOGIN_PW", "doxa1234")
    if hmac.compare_digest(username.encode("utf-8"), exp_u.encode("utf-8")) and hmac.compare_digest(
        password.encode("utf-8"), exp_p.encode("utf-8")
    ):
        return Principal(username=username, roles=("admin", "public"), department="all")
    raise AuthenticationError("아이디 또는 비밀번호가 올바르지 않습니다.")
