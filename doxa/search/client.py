"""Elasticsearch 클라이언트."""

from __future__ import annotations

from functools import lru_cache

from elasticsearch import Elasticsearch

from doxa.core.config import get_settings


@lru_cache
def get_client() -> Elasticsearch:
    """설정의 es_url로 연결한 ES 클라이언트(캐시된 싱글턴)."""
    return Elasticsearch(get_settings().es_url)
