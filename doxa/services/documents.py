"""문서 서비스 — 업로드 색인 파이프라인 + 검색/조회/삭제 오케스트레이션.

라우트(HTTP)와 부품(파서·전처리·청킹·임베딩·검색)을 잇는 한 곳. 순서:
파싱(+OCR) → 전처리 → 청킹 → 임베딩 → Elasticsearch 색인.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from doxa.chunking import chunk_by_window
from doxa.core.cache import invalidate_query_cache
from doxa.core.config import get_settings
from doxa.embedding import get_embedder
from doxa.models.chunk import build_chunks
from doxa.parsers import parse_document
from doxa.preprocess import preprocess_pages
from doxa.rerank import rerank
from doxa.search import (
    create_index,
    delete_document,
    find_duplicate,
    get_client,
    get_document,
    index_chunks,
    search_bm25,
    search_dense,
    search_hybrid,
)
from doxa.search import files_matching as _files_matching_es
from doxa.search import list_documents as _list_documents_es


def _index() -> str:
    return get_settings().es_index


def _ext(filename: str) -> str:
    """파일명 확장자(소문자). 없으면 unknown."""
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else "unknown"


def ingest_file(
    path: Path,
    filename: str,
    department: str | None = None,
    access_roles: list[str] | None = None,
) -> dict:
    """파일 하나를 파싱→전처리→청킹→임베딩→색인한다. 요약(dict) 반환."""
    content_hash = hashlib.md5(path.read_bytes()).hexdigest()
    client = get_client()
    dup = find_duplicate(client, _index(), content_hash, filename)  # 같은 내용, 다른 파일명
    if dup:  # 내용이 완전히 같은 문서가 이미 있음 → 이 파일의 기존 청크만 정리하고 색인 안 함
        delete_document(client, _index(), filename)
        ext = _ext(filename)
        return {"filename": filename, "filetype": ext, "chunk_count": 0, "duplicate_of": dup}

    doc = parse_document(path)  # 지원 안 하는 형식이면 ParserError → 422
    text = preprocess_pages(doc.pages)
    chunks = build_chunks(filename, chunk_by_window(text))

    if not chunks:  # 빈 파싱(빈 OCR·빈 파일 등)이면 기존 색인을 건드리지 않고 그대로 보존
        return {"filename": filename, "filetype": doc.filetype, "chunk_count": 0}

    embedder = get_embedder()
    vectors = embedder.embed([c.text for c in chunks])
    create_index(client, _index(), embedder.dimension)  # 없으면 생성
    delete_document(client, _index(), filename)  # 새 청크가 준비된 뒤에 기존 청크 교체(빈 결과로 소실 방지)
    roles = access_roles if access_roles is not None else list(get_settings().default_access_roles)
    n = index_chunks(
        client,
        _index(),
        chunks,
        vectors,
        content_hash=content_hash,
        department=department,
        access_roles=roles,
    )
    invalidate_query_cache()
    return {"filename": filename, "filetype": doc.filetype, "chunk_count": n}


def search(
    query: str,
    mode: str = "hybrid",
    size: int = 5,
    roles: list[str] | None = None,
    rerank_override: bool | None = None,
    strict_rerank: bool = False,
) -> list[dict]:
    """검색. mode=bm25(키워드), dense(벡터), hybrid(키워드+의미).

    rerank_enabled면 후보를 넉넉히(rerank_candidates) 뽑아 cross-encoder로 재정렬 후 상위 size개.
    ``rerank_override``로 호출별 재랭킹 활성화/비활성화를 강제할 수 있다(정량 평가용).
    /ask(RAG)도 이 함수를 거치므로 재랭킹·ACL 이득을 함께 받는다.
    """
    settings = get_settings()
    client = get_client()
    use_rerank = settings.rerank_enabled if rerank_override is None else rerank_override
    # 재랭킹 시 반환 수보다 넉넉히(size + rerank_candidates) 뽑아야 21~40위의 더 나은 청크도 끌어올린다.
    candidates = size + settings.rerank_candidates if use_rerank else size
    if mode == "bm25":
        hits = search_bm25(client, _index(), query, candidates, roles=roles)
    elif mode == "dense":
        vector = get_embedder().embed_query(query)
        hits = search_dense(client, _index(), vector, candidates, roles=roles)
    else:
        vector = get_embedder().embed_query(query)
        hits = search_hybrid(client, _index(), query, vector, candidates, roles=roles)
    if use_rerank:
        return rerank(query, hits, size, raise_on_error=strict_rerank)  # rerank가 상위 size로 잘라 반환(빈/1개도 처리)
    return hits[:size]


def list_documents(roles: list[str] | None = None) -> list[dict]:
    """업로드된 문서 목록(파일명 + 청크 수)."""
    return _list_documents_es(get_client(), _index(), roles=roles)


def files_for_query(query: str, roles: list[str] | None = None) -> list[dict]:
    """키워드가 매칭되는 파일별 매칭 수."""
    return _files_matching_es(get_client(), _index(), query, roles=roles)


# ponytail: 메타 표현 휴리스틱. 새 질문 유형에서 잡음이 남으면 단어를 추가/보강.
_META_WORDS = {
    "파일", "키워드", "단어", "문서", "목록", "리스트", "내용", "저장", "개수",
    "지금", "현재", "오늘", "전체", "모든", "무슨", "어떤", "무엇", "얼마",
    "말", "것", "곳", "개", "총", "몇", "알리", "보이", "관련", "대해",
}


def extract_keywords(query: str) -> str:
    """질문에서 메타 표현(파일/키워드/몇 개 등)을 걷어내고 실제 검색어만 남긴다(nori 형태소).

    '솔루션이라는 키워드가 들어있는 파일' → '솔루션'. 남는 게 없으면 빈 문자열.
    """
    client = get_client()
    try:
        resp = client.indices.analyze(analyzer="nori", text=query)
        terms = [t["token"] for t in resp["tokens"]]
    except Exception:
        return query
    kept = [t for t in dict.fromkeys(terms) if t not in _META_WORDS and len(t) >= 2]
    return " ".join(kept)


def fetch_document(filename: str, roles: list[str] | None = None) -> list[dict]:
    """색인된 문서의 청크 목록."""
    return get_document(get_client(), _index(), filename, roles=roles)


def remove_document(filename: str) -> int:
    """문서의 모든 청크 삭제. 삭제 건수 반환."""
    deleted = delete_document(get_client(), _index(), filename)
    invalidate_query_cache()
    return deleted


def restore_document(
    filename: str,
    texts: list[str],
    department: str | None = None,
    access_roles: list[str] | None = None,
) -> dict:
    """삭제 취소(복구) — 보관해 둔 청크 텍스트를 다시 임베딩·색인한다."""
    filetype = _ext(filename)
    chunks = build_chunks(filename, texts)
    if not chunks:
        return {"filename": filename, "filetype": filetype, "chunk_count": 0}
    embedder = get_embedder()
    vectors = embedder.embed([c.text for c in chunks])
    client = get_client()
    create_index(client, _index(), embedder.dimension)
    delete_document(client, _index(), filename)  # 중복 방지
    roles = access_roles if access_roles is not None else list(get_settings().default_access_roles)
    n = index_chunks(client, _index(), chunks, vectors, department=department, access_roles=roles)
    invalidate_query_cache()
    return {"filename": filename, "filetype": filetype, "chunk_count": n}
