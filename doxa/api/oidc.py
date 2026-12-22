"""OIDC / JWKS 토큰 검증기 — 외부 IdP(Keycloak, Okta, Entra ID 등) 연동 훅.

외부 암호화 라이브러리(PyJWT/cryptography/python-jose) 없이 Python 표준 라이브러리만으로
JWKS 기반 RS256(RSASSA-PKCS1-v1_5 + SHA-256) 및 HS256(oct JWK) JWT를 검증하고,
클레임(roles/department/username)을 기존 DoXA ACL ``Principal`` 로 매핑한다.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from doxa.core.auth import Principal
from doxa.core.config import Settings
from doxa.core.exceptions import AuthenticationError

# RFC 8017 §9.2 SHA-256 DigestInfo ASN.1 DER prefix
_SHA256_DIGEST_INFO_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")
_SUPPORTED_ALGS = frozenset({"RS256", "HS256"})
_MIN_RSA_BITS = 1024


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    try:
        return base64.urlsafe_b64decode(segment + padding)
    except Exception as exc:
        raise AuthenticationError("유효하지 않은 OIDC 토큰 인코딩입니다.") from exc


def _b64url_to_int(segment: str) -> int:
    raw = _b64url_decode(segment)
    if not raw:
        raise AuthenticationError("유효하지 않은 JWK 정수 값입니다.")
    return int.from_bytes(raw, "big")


def _verify_rs256_signature(signing_input: bytes, signature: bytes, jwk: dict[str, Any]) -> bool:
    """RFC 8017 RSASSA-PKCS1-v1_5 + SHA-256 서명을 순수 표준 라이브러리로 검증한다."""
    if jwk.get("kty") != "RSA":
        return False
    n_b64 = jwk.get("n")
    e_b64 = jwk.get("e")
    if not isinstance(n_b64, str) or not isinstance(e_b64, str):
        return False

    try:
        n = _b64url_to_int(n_b64)
        e = _b64url_to_int(e_b64)
    except AuthenticationError:
        return False

    if n.bit_length() < _MIN_RSA_BITS or e < 3 or e % 2 == 0:
        return False

    k = (n.bit_length() + 7) // 8
    if len(signature) != k:
        return False

    sig_int = int.from_bytes(signature, "big")
    if sig_int >= n:
        return False

    em = pow(sig_int, e, n).to_bytes(k, "big")
    digest_info = _SHA256_DIGEST_INFO_PREFIX + hashlib.sha256(signing_input).digest()
    ps_len = k - len(digest_info) - 3
    if ps_len < 8:
        return False

    expected = b"\x00\x01" + (b"\xff" * ps_len) + b"\x00" + digest_info
    return hmac.compare_digest(em, expected)


def _verify_hs256_signature(signing_input: bytes, signature: bytes, jwk: dict[str, Any]) -> bool:
    """대칭키(kty=oct) JWK 기반 HS256 서명을 상수 시간 비교로 검증한다."""
    if jwk.get("kty") != "oct":
        return False
    k_b64 = jwk.get("k")
    if not isinstance(k_b64, str) or not k_b64:
        return False
    try:
        secret = _b64url_decode(k_b64)
    except AuthenticationError:
        return False
    expected = hmac.new(secret, signing_input, hashlib.sha256).digest()
    return hmac.compare_digest(expected, signature)


def _extract_claim(payload: dict[str, Any], claim_path: str) -> Any:
    """점(`.`) 구분 중첩 클레임 경로(예: ``realm_access.roles``)를 안전하게 조회한다."""
    if not claim_path:
        return None
    if claim_path in payload:
        return payload[claim_path]
    current: Any = payload
    for part in claim_path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


def _normalize_roles(raw: Any, default_roles: tuple[str, ...]) -> tuple[str, ...]:
    """문자열/리스트 형태의 역할 클레임을 중복 없는 튜플로 정규화한다."""
    items: list[str] = []
    if isinstance(raw, str):
        # 쉼표 또는 공백 구분 문자열 지원
        for token in raw.replace(",", " ").split():
            if token:
                items.append(token)
    elif isinstance(raw, (list, tuple)):
        for entry in raw:
            val = str(entry).strip()
            if val:
                items.append(val)
    if not items:
        return default_roles
    return tuple(dict.fromkeys(items))


def _default_jwks_fetcher(url: str, timeout: float = 5.0) -> dict[str, Any]:
    """HTTP(S)로 JWKS JSON 문서를 조회한다."""
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AuthenticationError(f"JWKS 엔드포인트 조회에 실패했습니다: {exc}") from exc

    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise AuthenticationError("JWKS 응답이 유효한 JSON 형식이 아닙니다.") from exc

    if not isinstance(doc, dict) or not isinstance(doc.get("keys"), list):
        raise AuthenticationError("JWKS 문서에 'keys' 배열이 없습니다.")
    return doc


def peek_jwt_header(token: str) -> dict[str, Any]:
    """서명 검증 전에 JWT 헤더만 디코딩한다(알고리즘/kid 라우팅용)."""
    parts = token.split(".")
    if len(parts) != 3:
        return {}
    try:
        header = json.loads(_b64url_decode(parts[0]))
    except Exception:
        return {}
    return header if isinstance(header, dict) else {}


class OIDCVerifier:
    """JWKS TTL 캐시를 지원하는 경량 OIDC JWT 검증기."""

    def __init__(
        self,
        *,
        issuer: str = "",
        audience: str = "",
        jwks_url: str = "",
        jwks_ttl_seconds: int = 300,
        min_refresh_interval_seconds: float = 30.0,
        roles_claim: str = "roles",
        department_claim: str = "department",
        username_claim: str = "preferred_username",
        default_roles: tuple[str, ...] | None = None,
        clock_skew_seconds: int = 30,
        jwks_fetcher: Callable[[str], dict[str, Any]] | None = None,
        static_jwks: dict[str, Any] | None = None,
        time_fn: Callable[[], float] | None = None,
    ) -> None:
        self.issuer = issuer.strip()
        self.audience = audience.strip()
        self.jwks_url = jwks_url.strip()
        self.jwks_ttl_seconds = max(1, int(jwks_ttl_seconds))
        self.min_refresh_interval_seconds = max(0.0, float(min_refresh_interval_seconds))
        self.roles_claim = roles_claim
        self.department_claim = department_claim
        self.username_claim = username_claim
        self.default_roles = ("public",) if default_roles is None else tuple(default_roles)
        self.clock_skew_seconds = max(0, int(clock_skew_seconds))

        self._fetcher = jwks_fetcher or _default_jwks_fetcher
        self._static_jwks = static_jwks
        self._time_fn = time_fn or time.time

        self._lock = threading.Lock()
        self._cached_jwks: dict[str, Any] | None = None
        self._cached_at: float = 0.0
        self._last_forced_refresh_at: float | None = None

    def invalidate_cache(self) -> None:
        """캐시된 JWKS 문서를 즉시 무효화한다."""
        with self._lock:
            self._cached_jwks = None
            self._cached_at = 0.0
            self._last_forced_refresh_at = None

    def get_jwks(self, *, force_refresh: bool = False) -> dict[str, Any]:
        """TTL 캐시에서 JWKS를 반환하거나 만료 시 새로 조회한다."""
        if self._static_jwks is not None:
            return self._static_jwks
        if not self.jwks_url:
            raise AuthenticationError("OIDC JWKS URL(DOXA_OIDC_JWKS_URL)이 설정되지 않았습니다.")

        now = self._time_fn()
        with self._lock:
            if (
                not force_refresh
                and self._cached_jwks is not None
                and (now - self._cached_at) < self.jwks_ttl_seconds
            ):
                return self._cached_jwks

        doc = self._fetcher(self.jwks_url)
        if not isinstance(doc, dict) or not isinstance(doc.get("keys"), list):
            raise AuthenticationError("JWKS 문서에 'keys' 배열이 없습니다.")

        with self._lock:
            self._cached_jwks = doc
            self._cached_at = self._time_fn()
        return doc

    def _select_candidate_keys(
        self,
        jwks: dict[str, Any],
        *,
        alg: str,
        kid: str | None,
    ) -> list[dict[str, Any]]:
        keys = jwks.get("keys") or []
        expected_kty = "RSA" if alg == "RS256" else "oct"
        candidates: list[dict[str, Any]] = []
        for key in keys:
            if not isinstance(key, dict):
                continue
            if key.get("use") not in (None, "sig"):
                continue
            if key.get("alg") not in (None, alg):
                continue
            if key.get("kty") != expected_kty:
                continue
            if kid is not None and key.get("kid") != kid:
                continue
            candidates.append(key)
        return candidates

    def _verify_signature_with_jwks(
        self,
        signing_input: bytes,
        signature: bytes,
        *,
        alg: str,
        kid: str | None,
    ) -> bool:
        jwks = self.get_jwks(force_refresh=False)
        candidates = self._select_candidate_keys(jwks, alg=alg, kid=kid)

        # 키 로테이션 대응: kid 미일치 시 쿨다운(min_refresh_interval_seconds) 내에서만 강제 갱신 허용
        if not candidates and kid is not None and self._static_jwks is None:
            now = self._time_fn()
            with self._lock:
                can_force_refresh = (
                    self._last_forced_refresh_at is None
                    or (now - self._last_forced_refresh_at) >= self.min_refresh_interval_seconds
                )
                if can_force_refresh:
                    self._last_forced_refresh_at = now
            if can_force_refresh:
                jwks = self.get_jwks(force_refresh=True)
                candidates = self._select_candidate_keys(jwks, alg=alg, kid=kid)

        if not candidates:
            raise AuthenticationError("토큰의 서명 키(kid/alg)와 일치하는 JWK를 찾을 수 없습니다.")

        verifier = _verify_rs256_signature if alg == "RS256" else _verify_hs256_signature
        return any(verifier(signing_input, signature, jwk) for jwk in candidates)

    def _validate_claims(self, payload: dict[str, Any]) -> None:
        now = self._time_fn()

        exp = payload.get("exp")
        if not isinstance(exp, (int, float)) or now >= (exp + self.clock_skew_seconds):
            raise AuthenticationError("만료된 OIDC 토큰입니다.")

        nbf = payload.get("nbf")
        if nbf is not None:
            if not isinstance(nbf, (int, float)) or (now + self.clock_skew_seconds) < nbf:
                raise AuthenticationError("아직 유효하지 않은(nbf) OIDC 토큰입니다.")

        if self.issuer:
            iss = payload.get("iss")
            if not isinstance(iss, str) or iss != self.issuer:
                raise AuthenticationError("OIDC 토큰 발급자(iss)가 일치하지 않습니다.")

        if self.audience:
            aud = payload.get("aud")
            if isinstance(aud, str):
                aud_ok = aud == self.audience
            elif isinstance(aud, list):
                aud_ok = self.audience in [str(a) for a in aud]
            else:
                aud_ok = False
            if not aud_ok:
                raise AuthenticationError("OIDC 토큰 대상(aud)이 일치하지 않습니다.")

        sub = payload.get("sub")
        if not isinstance(sub, str) or not sub.strip():
            raise AuthenticationError("OIDC 토큰에 사용자 식별자(sub)가 없습니다.")

    def map_principal(self, payload: dict[str, Any]) -> Principal:
        """검증된 JWT 클레임을 DoXA ACL ``Principal`` 로 변환한다."""
        username_raw = (
            _extract_claim(payload, self.username_claim)
            or payload.get("email")
            or payload.get("sub")
        )
        username = str(username_raw).strip()

        roles_raw = _extract_claim(payload, self.roles_claim)
        roles = _normalize_roles(roles_raw, self.default_roles)

        dept_raw = (
            _extract_claim(payload, self.department_claim)
            or payload.get("dept")
            or "general"
        )
        department = str(dept_raw).strip() or "general"

        return Principal(username=username, roles=roles, department=department)

    def verify_token(self, token: str) -> Principal:
        """OIDC JWT를 검증하고 ``Principal`` 을 반환한다. 실패 시 ``AuthenticationError``."""
        parts = token.split(".")
        if len(parts) != 3:
            raise AuthenticationError("잘못된 OIDC JWT 형식입니다.")

        h_seg, p_seg, s_seg = parts
        try:
            header = json.loads(_b64url_decode(h_seg))
            payload = json.loads(_b64url_decode(p_seg))
        except AuthenticationError:
            raise
        except Exception as exc:
            raise AuthenticationError("OIDC JWT 헤더/페이로드를 해석할 수 없습니다.") from exc

        if not isinstance(header, dict) or not isinstance(payload, dict):
            raise AuthenticationError("OIDC JWT 구조가 올바르지 않습니다.")

        alg = header.get("alg")
        if not isinstance(alg, str) or alg not in _SUPPORTED_ALGS:
            raise AuthenticationError(f"지원하지 않는 OIDC JWT 알고리즘입니다: {alg}")

        typ = header.get("typ")
        if typ is not None and not isinstance(typ, str):
            raise AuthenticationError("OIDC JWT typ 헤더가 올바르지 않습니다.")

        kid = header.get("kid")
        if kid is not None and not isinstance(kid, str):
            raise AuthenticationError("OIDC JWT kid 헤더가 올바르지 않습니다.")

        signing_input = f"{h_seg}.{p_seg}".encode("ascii")
        signature = _b64url_decode(s_seg)

        if not self._verify_signature_with_jwks(signing_input, signature, alg=alg, kid=kid):
            raise AuthenticationError("OIDC JWT 서명이 유효하지 않습니다.")

        self._validate_claims(payload)
        return self.map_principal(payload)


def is_oidc_configured(settings: Settings) -> bool:
    """설정에 OIDC 검증 모드가 활성화되어 있는지 여부를 반환한다."""
    return bool(settings.oidc_enabled or settings.oidc_jwks_url.strip())


_verifier_lock = threading.Lock()
_cached_verifier_key: tuple[Any, ...] | None = None
_cached_verifier: OIDCVerifier | None = None


def get_oidc_verifier(settings: Settings) -> OIDCVerifier:
    """현재 설정에 대응하는 싱글턴 ``OIDCVerifier`` 를 반환한다(JWKS 캐시 공유)."""
    global _cached_verifier_key, _cached_verifier
    key = (
        settings.oidc_issuer,
        settings.oidc_audience,
        settings.oidc_jwks_url,
        settings.oidc_jwks_ttl_seconds,
        settings.oidc_min_refresh_interval_seconds,
        settings.oidc_roles_claim,
        settings.oidc_department_claim,
        settings.oidc_username_claim,
        tuple(settings.oidc_default_roles),
    )
    with _verifier_lock:
        if _cached_verifier is None or _cached_verifier_key != key:
            _cached_verifier = OIDCVerifier(
                issuer=settings.oidc_issuer,
                audience=settings.oidc_audience,
                jwks_url=settings.oidc_jwks_url,
                jwks_ttl_seconds=settings.oidc_jwks_ttl_seconds,
                min_refresh_interval_seconds=settings.oidc_min_refresh_interval_seconds,
                roles_claim=settings.oidc_roles_claim,
                department_claim=settings.oidc_department_claim,
                username_claim=settings.oidc_username_claim,
                default_roles=tuple(settings.oidc_default_roles),
            )
            _cached_verifier_key = key
        return _cached_verifier


def clear_oidc_verifier_cache() -> None:
    """테스트·설정 변경 시 캐시된 OIDC 검증기를 초기화한다."""
    global _cached_verifier_key, _cached_verifier
    with _verifier_lock:
        _cached_verifier_key = None
        _cached_verifier = None
