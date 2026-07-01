"""pytest 공용 픽스처.

루트에 두어 pytest가 프로젝트 루트를 sys.path에 넣게 하고(``import doxa`` 가능),
테스트 전역에서 재사용할 FastAPI 테스트 클라이언트를 제공한다.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from doxa.api.app import create_app


@pytest.fixture()
def client() -> TestClient:
    """FastAPI 테스트 클라이언트(요청마다 새 앱 인스턴스)."""
    return TestClient(create_app())
