"""검색 계층: Elasticsearch 클라이언트 · 인덱스 · 색인/검색."""

from doxa.search.client import get_client
from doxa.search.index import build_mapping, create_index, delete_index
from doxa.search.store import (
    delete_document,
    files_matching,
    find_duplicate,
    get_document,
    index_chunks,
    list_documents,
    rrf_merge,
    search_bm25,
    search_dense,
    search_hybrid,
)

__all__ = [
    "get_client",
    "build_mapping",
    "create_index",
    "delete_index",
    "index_chunks",
    "find_duplicate",
    "search_bm25",
    "search_dense",
    "search_hybrid",
    "rrf_merge",
    "get_document",
    "list_documents",
    "files_matching",
    "delete_document",
]
