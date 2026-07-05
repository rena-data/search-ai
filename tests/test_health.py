"""헬스/루트 엔드포인트 테스트."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_ok(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["version"]  # 버전 문자열 존재
    assert set(body) == {"status", "app", "version", "env"}


def test_root_ok(client: TestClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "health" in resp.json()


def test_request_id_header(client: TestClient) -> None:
    """요청 로깅 미들웨어가 응답에 X-Request-ID를 실어야 한다(관측성)."""
    resp = client.get("/health")
    assert resp.headers.get("X-Request-ID")  # 상관관계 ID 부여됨
    # 클라이언트가 준 ID는 그대로 반향된다(로그 상관관계 유지)
    r2 = client.get("/health", headers={"X-Request-ID": "trace-123"})
    assert r2.headers.get("X-Request-ID") == "trace-123"


def test_status_shape_and_cache(client: TestClient) -> None:
    """/status는 3개 구성요소 상태를 주고, 짧은 TTL 동안 같은 결과를 캐시한다."""
    r1 = client.get("/status")
    assert r1.status_code == 200
    assert set(r1.json()) == {"api", "elasticsearch", "ollama"}
    assert client.get("/status").json() == r1.json()  # TTL 내 → 캐시 경로


def test_upload_rejects_oversized_file(client: TestClient, monkeypatch, tmp_path) -> None:
    """설정 상한을 넘는 업로드는 무거운 처리(OCR·파싱) 전에 413으로 거절한다."""
    import doxa.api.routes.documents as docs_route

    class _S:
        max_upload_mb = 0  # 비어있지 않은 파일이면 무조건 초과

    monkeypatch.setattr(docs_route, "get_settings", lambda: _S)
    p = tmp_path / "big.txt"
    p.write_text("x" * 100, encoding="utf-8")
    with open(p, "rb") as f:
        r = client.post("/upload", files={"file": ("big.txt", f, "text/plain")})
    assert r.status_code == 413
