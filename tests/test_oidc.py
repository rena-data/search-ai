"""OIDC / JWKS 토큰 검증기(doxa.api.oidc) 및 FastAPI 통합 단위 테스트.

외부 네트워크·암호화 패키지 없이 순수 표준 라이브러리로 생성한 테스트용 RSA(RS256) 및
대칭키(HS256 oct JWK) 픽스처로 100% 오프라인 검증을 수행한다.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import random
import time

import pytest
from fastapi.testclient import TestClient

from doxa.api.app import create_app
from doxa.api.oidc import (
    _SHA256_DIGEST_INFO_PREFIX,
    OIDCVerifier,
    clear_oidc_verifier_cache,
    get_oidc_verifier,
)
from doxa.core.auth import Principal, create_access_token
from doxa.core.config import get_settings
from doxa.core.exceptions import AuthenticationError
from doxa.services import documents as doc_svc


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _int_to_b64url(val: int) -> str:
    length = (val.bit_length() + 7) // 8
    return _b64url(val.to_bytes(length, "big"))


def _is_probable_prime(n: int, rng: random.Random, rounds: int = 12) -> bool:
    if n < 2:
        return False
    small_primes = (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)
    for p in small_primes:
        if n == p:
            return True
        if n % p == 0:
            return False
    d = n - 1
    s = 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for _ in range(rounds):
        a = rng.randrange(2, n - 1)
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _gen_prime(bits: int, rng: random.Random) -> int:
    while True:
        candidate = rng.getrandbits(bits) | (1 << (bits - 1)) | 1
        if _is_probable_prime(candidate, rng):
            return candidate


def _generate_test_rsa_keypair(seed: int = 2026, bits: int = 1024) -> dict[str, int]:
    """테스트 전용 결정론적 RSA 키페어를 순수 Python으로 생성한다."""
    rng = random.Random(seed)
    e = 65537
    half = bits // 2
    while True:
        p = _gen_prime(half, rng)
        q = _gen_prime(half, rng)
        if p == q:
            continue
        phi = (p - 1) * (q - 1)
        if phi % e != 0:
            n = p * q
            if n.bit_length() >= bits:
                d = pow(e, -1, phi)
                return {"n": n, "e": e, "d": d}


def _sign_rs256_jwt(header: dict, payload: dict, rsa_key: dict[str, int]) -> str:
    h_seg = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_seg = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_seg}.{p_seg}".encode("ascii")

    n = rsa_key["n"]
    d = rsa_key["d"]
    k = (n.bit_length() + 7) // 8
    digest_info = _SHA256_DIGEST_INFO_PREFIX + hashlib.sha256(signing_input).digest()
    ps_len = k - len(digest_info) - 3
    em = b"\x00\x01" + (b"\xff" * ps_len) + b"\x00" + digest_info
    sig_int = pow(int.from_bytes(em, "big"), d, n)
    sig_bytes = sig_int.to_bytes(k, "big")
    return f"{h_seg}.{p_seg}.{_b64url(sig_bytes)}"


def _sign_hs256_jwt(header: dict, payload: dict, secret: bytes) -> str:
    h_seg = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_seg = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_seg}.{p_seg}".encode("ascii")
    sig = hmac.new(secret, signing_input, hashlib.sha256).digest()
    return f"{h_seg}.{p_seg}.{_b64url(sig)}"


def _rsa_jwk(rsa_key: dict[str, int], kid: str) -> dict[str, str]:
    return {
        "kty": "RSA",
        "use": "sig",
        "alg": "RS256",
        "kid": kid,
        "n": _int_to_b64url(rsa_key["n"]),
        "e": _int_to_b64url(rsa_key["e"]),
    }


@pytest.fixture(scope="module")
def rsa_keys() -> tuple[dict[str, int], dict[str, int]]:
    return (
        _generate_test_rsa_keypair(seed=101, bits=1024),
        _generate_test_rsa_keypair(seed=202, bits=1024),
    )


def test_oidc_rs256_verify_and_claim_mapping(rsa_keys):
    key1, _ = rsa_keys
    now = int(time.time())
    jwks = {"keys": [_rsa_jwk(key1, kid="rsa-1")]}
    verifier = OIDCVerifier(
        issuer="https://idp.example.com",
        audience="doxa-api",
        roles_claim="realm_access.roles",
        department_claim="profile.department",
        static_jwks=jwks,
    )

    token = _sign_rs256_jwt(
        {"alg": "RS256", "typ": "JWT", "kid": "rsa-1"},
        {
            "iss": "https://idp.example.com",
            "aud": ["other-app", "doxa-api"],
            "sub": "user-uuid-123",
            "preferred_username": "alice.kim",
            "realm_access": {"roles": ["finance", "public", "finance"]},
            "profile": {"department": "finance"},
            "iat": now - 10,
            "exp": now + 300,
        },
        key1,
    )

    principal = verifier.verify_token(token)
    assert principal == Principal(
        username="alice.kim",
        roles=("finance", "public"),
        department="finance",
    )
    assert not principal.is_admin


def test_oidc_hs256_oct_jwk_and_default_roles():
    secret = b"oidc-shared-hmac-secret-32bytes!"
    now = int(time.time())
    jwks = {
        "keys": [
            {
                "kty": "oct",
                "use": "sig",
                "alg": "HS256",
                "kid": "hmac-1",
                "k": _b64url(secret),
            }
        ]
    }
    verifier = OIDCVerifier(
        issuer="https://idp.example.com",
        audience="doxa-api",
        static_jwks=jwks,
        default_roles=("public",),
    )

    token = _sign_hs256_jwt(
        {"alg": "HS256", "typ": "JWT", "kid": "hmac-1"},
        {
            "iss": "https://idp.example.com",
            "aud": "doxa-api",
            "sub": "svc-worker",
            "exp": now + 60,
        },
        secret,
    )
    principal = verifier.verify_token(token)
    assert principal == Principal(username="svc-worker", roles=("public",), department="general")


def test_oidc_rejects_invalid_signature_issuer_audience_expiry_and_alg(rsa_keys):
    key1, key2 = rsa_keys
    now = int(time.time())
    jwks = {"keys": [_rsa_jwk(key1, kid="rsa-1")]}
    verifier = OIDCVerifier(
        issuer="https://idp.example.com",
        audience="doxa-api",
        static_jwks=jwks,
        clock_skew_seconds=0,
    )
    base_payload = {
        "iss": "https://idp.example.com",
        "aud": "doxa-api",
        "sub": "bob",
        "exp": now + 120,
    }

    # 1) 다른 키로 서명 → 거부
    bad_sig = _sign_rs256_jwt({"alg": "RS256", "kid": "rsa-1"}, base_payload, key2)
    with pytest.raises(AuthenticationError):
        verifier.verify_token(bad_sig)

    # 2) 발급자 불일치 → 거부
    bad_iss = _sign_rs256_jwt(
        {"alg": "RS256", "kid": "rsa-1"},
        {**base_payload, "iss": "https://evil.example.com"},
        key1,
    )
    with pytest.raises(AuthenticationError):
        verifier.verify_token(bad_iss)

    # 3) 대상(aud) 불일치 → 거부
    bad_aud = _sign_rs256_jwt(
        {"alg": "RS256", "kid": "rsa-1"},
        {**base_payload, "aud": "wrong-aud"},
        key1,
    )
    with pytest.raises(AuthenticationError):
        verifier.verify_token(bad_aud)

    # 4) 만료된 토큰 → 거부
    expired = _sign_rs256_jwt(
        {"alg": "RS256", "kid": "rsa-1"},
        {**base_payload, "exp": now - 10},
        key1,
    )
    with pytest.raises(AuthenticationError):
        verifier.verify_token(expired)

    # 5) nbf 미래 토큰 → 거부
    not_yet = _sign_rs256_jwt(
        {"alg": "RS256", "kid": "rsa-1"},
        {**base_payload, "nbf": now + 60},
        key1,
    )
    with pytest.raises(AuthenticationError):
        verifier.verify_token(not_yet)

    # 6) alg=none 거부
    none_tok = (
        f"{_b64url(json.dumps({'alg': 'none'}).encode())}."
        f"{_b64url(json.dumps(base_payload).encode())}."
    )
    with pytest.raises(AuthenticationError):
        verifier.verify_token(none_tok)


def test_oidc_jwks_ttl_cache_and_key_rotation(rsa_keys):
    key1, key2 = rsa_keys
    clock = {"now": 1000.0}
    fetch_count = {"n": 0}
    active_jwks = {"doc": {"keys": [_rsa_jwk(key1, kid="k1")]}}

    def _fetcher(url: str) -> dict:
        assert url == "https://idp.example.com/.well-known/jwks.json"
        fetch_count["n"] += 1
        return active_jwks["doc"]

    verifier = OIDCVerifier(
        issuer="https://idp.example.com",
        audience="doxa-api",
        jwks_url="https://idp.example.com/.well-known/jwks.json",
        jwks_ttl_seconds=60,
        jwks_fetcher=_fetcher,
        time_fn=lambda: clock["now"],
    )

    tok1 = _sign_rs256_jwt(
        {"alg": "RS256", "kid": "k1"},
        {"iss": "https://idp.example.com", "aud": "doxa-api", "sub": "u1", "exp": 2000},
        key1,
    )
    # 첫 검증 → 1회 fetch
    assert verifier.verify_token(tok1).username == "u1"
    assert fetch_count["n"] == 1

    # TTL 내 재검증 → 캐시 히트(fetch 증가 없음)
    clock["now"] = 1030.0
    assert verifier.verify_token(tok1).username == "u1"
    assert fetch_count["n"] == 1

    # IdP 키 로테이션(k2 추가) → 알 수 없는 kid 감지 시 즉시 1회 갱신
    active_jwks["doc"] = {"keys": [_rsa_jwk(key1, kid="k1"), _rsa_jwk(key2, kid="k2")]}
    tok2 = _sign_rs256_jwt(
        {"alg": "RS256", "kid": "k2"},
        {"iss": "https://idp.example.com", "aud": "doxa-api", "sub": "u2", "exp": 2000},
        key2,
    )
    assert verifier.verify_token(tok2).username == "u2"
    assert fetch_count["n"] == 2

    # TTL 경과 후 재검증 → 캐시 만료로 재조회
    clock["now"] = 1200.0
    assert verifier.verify_token(tok2).username == "u2"
    assert fetch_count["n"] == 3


def test_fastapi_oidc_integration_alongside_local_jwt_and_api_key(monkeypatch, rsa_keys):
    key1, _ = rsa_keys
    now = int(time.time())
    local_secret = "local-hs256-secret-key-32bytes!!"

    monkeypatch.setenv("DOXA_API_AUTH_ENABLED", "true")
    monkeypatch.setenv("DOXA_JWT_SECRET", local_secret)
    monkeypatch.setenv(
        "DOXA_API_KEYS_JSON",
        json.dumps({"k-ops": {"username": "ops-bot", "roles": ["ops", "public"], "department": "ops"}}),
    )
    monkeypatch.setenv("DOXA_OIDC_ENABLED", "true")
    monkeypatch.setenv("DOXA_OIDC_ISSUER", "https://idp.example.com")
    monkeypatch.setenv("DOXA_OIDC_AUDIENCE", "doxa-api")
    monkeypatch.setenv("DOXA_OIDC_JWKS_URL", "https://idp.example.com/jwks.json")
    get_settings.cache_clear()
    clear_oidc_verifier_cache()

    fake_verifier = OIDCVerifier(
        issuer="https://idp.example.com",
        audience="doxa-api",
        static_jwks={"keys": [_rsa_jwk(key1, kid="idp-1")]},
    )
    monkeypatch.setattr("doxa.api.deps.get_oidc_verifier", lambda settings: fake_verifier)

    seen_roles: list[list[str] | None] = []
    monkeypatch.setattr(doc_svc, "list_documents", lambda roles=None: (seen_roles.append(roles) or []))

    client = TestClient(create_app())

    # 1) OIDC RS256 토큰 → /auth/me 및 ACL 역할 전파
    oidc_token = _sign_rs256_jwt(
        {"alg": "RS256", "kid": "idp-1"},
        {
            "iss": "https://idp.example.com",
            "aud": "doxa-api",
            "sub": "oidc-sub-1",
            "preferred_username": "sso.minsu",
            "roles": ["security", "public"],
            "department": "security",
            "exp": now + 300,
        },
        key1,
    )
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {oidc_token}"})
    assert me.status_code == 200
    assert me.json() == {
        "username": "sso.minsu",
        "roles": ["security", "public"],
        "department": "security",
        "is_admin": False,
    }
    assert client.get("/documents", headers={"Authorization": f"Bearer {oidc_token}"}).status_code == 200
    assert seen_roles[-1] == ["security", "public"]

    # 2) 기존 로컬 HS256 JWT도 여전히 동작
    local_token = create_access_token(
        Principal(username="local-admin", roles=("admin", "public"), department="all"),
        secret=local_secret,
    )
    assert client.get("/documents", headers={"Authorization": f"Bearer {local_token}"}).status_code == 200
    assert seen_roles[-1] is None

    # 3) 기존 API Key도 여전히 동작
    assert client.get("/documents", headers={"X-API-Key": "k-ops"}).status_code == 200
    assert seen_roles[-1] == ["ops", "public"]

    get_settings.cache_clear()
    clear_oidc_verifier_cache()


def test_oidc_default_roles_isolated_from_document_acl_defaults(monkeypatch, rsa_keys):
    """P1 회귀 테스트: DOXA_DEFAULT_ACCESS_ROLES가 제한 역할이어도 OIDC 폴백 역할에 누수되지 않는다."""
    key1, _ = rsa_keys
    now = int(time.time())

    monkeypatch.setenv("DOXA_DEFAULT_ACCESS_ROLES", '["finance","admin"]')
    monkeypatch.setenv("DOXA_OIDC_DEFAULT_ROLES", '["public"]')
    monkeypatch.setenv("DOXA_OIDC_ISSUER", "https://idp.example.com")
    monkeypatch.setenv("DOXA_OIDC_AUDIENCE", "doxa-api")
    monkeypatch.setenv("DOXA_OIDC_JWKS_URL", "https://idp.example.com/jwks.json")
    get_settings.cache_clear()
    clear_oidc_verifier_cache()

    verifier = get_oidc_verifier(get_settings())
    assert verifier.default_roles == ("public",)

    # 빈 폴백 역할([])도 강제로 public으로 승격되지 않고 fail-closed 유지
    monkeypatch.setenv("DOXA_OIDC_DEFAULT_ROLES", "[]")
    get_settings.cache_clear()
    clear_oidc_verifier_cache()
    strict_verifier = get_oidc_verifier(get_settings())
    assert strict_verifier.default_roles == ()
    strict_verifier._static_jwks = {"keys": [_rsa_jwk(key1, kid="k1")]}

    tok = _sign_rs256_jwt(
        {"alg": "RS256", "kid": "k1"},
        {"iss": "https://idp.example.com", "aud": "doxa-api", "sub": "no-roles-user", "exp": now + 60},
        key1,
    )
    principal = strict_verifier.verify_token(tok)
    assert principal.roles == ()
    assert not principal.is_admin

    get_settings.cache_clear()
    clear_oidc_verifier_cache()


def test_oidc_unknown_kid_forced_refresh_respects_cooldown(rsa_keys):
    """P2 회귀 테스트: 알 수 없는 kid 반복 요청이 쿨다운을 우회해 원격 JWKS를 과도 호출하지 않는다."""
    key1, _ = rsa_keys
    clock = {"now": 5000.0}
    fetch_count = {"n": 0}

    def _fetcher(url: str) -> dict:
        fetch_count["n"] += 1
        return {"keys": [_rsa_jwk(key1, kid="k1")]}

    verifier = OIDCVerifier(
        issuer="https://idp.example.com",
        audience="doxa-api",
        jwks_url="https://idp.example.com/jwks.json",
        jwks_ttl_seconds=300,
        min_refresh_interval_seconds=30.0,
        jwks_fetcher=_fetcher,
        time_fn=lambda: clock["now"],
    )

    valid_tok = _sign_rs256_jwt(
        {"alg": "RS256", "kid": "k1"},
        {"iss": "https://idp.example.com", "aud": "doxa-api", "sub": "u1", "exp": 6000},
        key1,
    )
    assert verifier.verify_token(valid_tok).username == "u1"
    assert fetch_count["n"] == 1

    unknown_tok = _sign_rs256_jwt(
        {"alg": "RS256", "kid": "unknown-kid"},
        {"iss": "https://idp.example.com", "aud": "doxa-api", "sub": "u1", "exp": 6000},
        key1,
    )
    # 첫 알 수 없는 kid → 키 로테이션 대응으로 1회 강제 갱신
    clock["now"] = 5005.0
    with pytest.raises(AuthenticationError):
        verifier.verify_token(unknown_tok)
    assert fetch_count["n"] == 2

    # 쿨다운(30초) 내 반복 알 수 없는 kid → 원격 JWKS 추가 호출 없음
    for dt in (5006.0, 5010.0, 5025.0, 5034.9):
        clock["now"] = dt
        with pytest.raises(AuthenticationError):
            verifier.verify_token(unknown_tok)
    assert fetch_count["n"] == 2

    # 쿨다운 경과 후에는 다시 1회 강제 갱신 허용
    clock["now"] = 5035.0
    with pytest.raises(AuthenticationError):
        verifier.verify_token(unknown_tok)
    assert fetch_count["n"] == 3


@pytest.mark.parametrize(
    "bad_header",
    [
        {"alg": ["RS256"], "kid": "k1"},
        {"alg": {"name": "RS256"}, "kid": "k1"},
        {"alg": 256, "kid": "k1"},
        {"alg": "RS256", "typ": ["JWT"], "kid": "k1"},
        {"alg": "RS256", "kid": ["k1"]},
    ],
)
def test_oidc_rejects_non_string_header_fields_cleanly(rsa_keys, bad_header):
    """P2 회귀 테스트: alg/typ/kid에 리스트·딕셔너리 등 비문자열이 와도 TypeError 대신 AuthenticationError."""
    key1, _ = rsa_keys
    verifier = OIDCVerifier(static_jwks={"keys": [_rsa_jwk(key1, kid="k1")]})
    payload = {"sub": "u1", "exp": int(time.time()) + 60}
    raw_token = (
        f"{_b64url(json.dumps(bad_header).encode())}."
        f"{_b64url(json.dumps(payload).encode())}."
        f"{_b64url(b'fake-sig')}"
    )
    with pytest.raises(AuthenticationError):
        verifier.verify_token(raw_token)
