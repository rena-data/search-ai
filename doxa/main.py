"""uvicorn 진입점: ``uvicorn doxa.main:app``."""

from __future__ import annotations

from doxa.api.app import create_app

app = create_app()
