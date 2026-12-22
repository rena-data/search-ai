"""색인(bulk) 및 검색(BM25 / Dense kNN / 하이브리드) + ES 네이티브 ACL 필터링.

- BM25: 키워드가 겹치는 문서를 찾음(정확한 단어 매칭에 강함).
- Dense(kNN): 의미 벡터 유사도로 문서를 찾음(동의어·자연어 질문에 강함).
- 하이브리드: BM25 + 벡터(kNN) 두 순위를 RRF로 합쳐 재정렬(키워드 + 의미 둘 다 반영).
- ACL: ``roles``가 주어지면 Elasticsearch 쿼리/kNN pre-filter 단계에서 접근 권한이 없는 청크를 차단한다.
"""

from __future__ import annotations

import unicodedata
from datetime import datetime, timezone

from elasticsearch import Elasticsearch
from elasticsearch.helpers import bulk

from doxa.models.chunk import Chunk


def _nfc(name: str) -> str:
    """파일명을 NFC로 정규화한다. macOS는 파일명을 NFD로 다뤄 term 쿼리가 안 걸리는 것을 막는다."""
    return unicodedata.normalize("NFC", name)


def _acl_filter(roles: list[str] | None) -> list[dict]:
    """역할 목록에 대한 ES pre-filter 절을 생성한다.

    ``roles is None``이면 필터 없음(관리자 또는 인증 비활성화).
    빈 리스트 ``[]``이면 ``terms: []``로 매칭 0건(fail-closed).
    """
    if roles is None:
        return []
    return [{"terms": {"access_roles": list(roles)}}]


def _with_acl(query: dict, roles: list[str] | None) -> dict:
    """기존 ES 쿼리에 ACL 필터가 필요하면 bool.filter로 감싼다."""
    acl = _acl_filter(roles)
    if not acl:
        return query
    return {"bool": {"must": [query], "filter": acl}}


def index_chunks(
    client: Elasticsearch,
    name: str,
    chunks: list[Chunk],
    embeddings: list[list[float]] | None = None,
    content_hash: str | None = None,
    department: str | None = None,
    access_roles: list[str] | None = None,
) -> int:
    """청크들을 bulk 색인한다. embeddings가 주어지면 벡터도 함께 저장. 저장 건수 반환."""
    now = datetime.now(timezone.utc).isoformat()
    actions = []
    for i, ch in enumerate(chunks):
        source: dict = {
            "filename": _nfc(ch.filename),
            "index": ch.index,
            "text": ch.text,
            "indexed_at": now,
        }
        if content_hash is not None:
            source["content_hash"] = content_hash
        if department is not None:
            source["department"] = department
        if access_roles is not None:
            source["access_roles"] = list(access_roles)
        if embeddings is not None:
            source["embedding"] = embeddings[i]
        actions.append({"_index": name, "_id": ch.id(), "_source": source})

    ok, _ = bulk(client, actions)
    client.indices.refresh(index=name)
    return ok


def find_duplicate(
    client: Elasticsearch, name: str, content_hash: str, exclude_filename: str
) -> str | None:
    """같은 내용(content_hash)이 '다른 파일명'으로 이미 색인돼 있으면 그 파일명을 반환."""
    if not client.indices.exists(index=name):
        return None
    resp = client.search(
        index=name,
        size=1,
        query={
            "bool": {
                "must": [{"term": {"content_hash": content_hash}}],
                "must_not": [{"term": {"filename": _nfc(exclude_filename)}}],
            }
        },
    )
    hits = resp["hits"]["hits"]
    return hits[0]["_source"]["filename"] if hits else None


def _hit(h: dict) -> dict:
    src = h["_source"]
    hit = {
        "id": h["_id"],
        "score": h.get("_score"),
        "filename": src["filename"],
        "text": src["text"],
    }
    if "department" in src:
        hit["department"] = src["department"]
    if "access_roles" in src:
        hit["access_roles"] = src["access_roles"]
    return hit


def search_bm25(
    client: Elasticsearch,
    name: str,
    query: str,
    size: int = 5,
    roles: list[str] | None = None,
) -> list[dict]:
    """키워드(BM25) 검색."""
    if not client.indices.exists(index=name):  # 색인 전(빈 시스템)이면 빈 결과
        return []
    es_query = _with_acl({"match": {"text": query}}, roles)
    resp = client.search(index=name, query=es_query, size=size)
    return [_hit(h) for h in resp["hits"]["hits"]]


def search_dense(
    client: Elasticsearch,
    name: str,
    query_vector: list[float],
    size: int = 5,
    roles: list[str] | None = None,
) -> list[dict]:
    """순수 벡터(Dense kNN) 검색. ES 8.x knn.filter로 ACL pre-filtering을 수행한다."""
    if not client.indices.exists(index=name):
        return []
    knn_clause: dict = {
        "field": "embedding",
        "query_vector": query_vector,
        "k": size,
        "num_candidates": max(size * 2, 50),
    }
    acl = _acl_filter(roles)
    if acl:
        knn_clause["filter"] = acl
    resp = client.search(index=name, knn=knn_clause, size=size)
    return [_hit(h) for h in resp["hits"]["hits"]]


def rrf_merge(bm25_ids: list[str], knn_ids: list[str], k: int = 60) -> list[str]:
    """Reciprocal Rank Fusion — 두 순위를 합쳐 재정렬한 id 리스트를 반환한다.

    각 순위에서 등수가 높을수록(=앞일수록) 큰 점수를 받고, 두 순위 모두에서
    상위인 문서가 최종 상위가 된다.
    """
    scores: dict[str, float] = {}
    for ranking in (bm25_ids, knn_ids):
        for rank, _id in enumerate(ranking):
            scores[_id] = scores.get(_id, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores, key=lambda i: scores[i], reverse=True)


def search_hybrid(
    client: Elasticsearch,
    name: str,
    query: str,
    query_vector: list[float],
    size: int = 5,
    roles: list[str] | None = None,
) -> list[dict]:
    """BM25 + 벡터(kNN)를 RRF로 합친 하이브리드 검색."""
    if not client.indices.exists(index=name):
        return []
    pool = size * 3
    bm25_query = _with_acl({"match": {"text": query}}, roles)
    bm25 = client.search(index=name, query=bm25_query, size=pool)["hits"]["hits"]

    knn_clause: dict = {
        "field": "embedding",
        "query_vector": query_vector,
        "k": pool,
        "num_candidates": max(pool * 2, 50),
    }
    acl = _acl_filter(roles)
    if acl:
        knn_clause["filter"] = acl
    knn = client.search(index=name, knn=knn_clause, size=pool)["hits"]["hits"]

    by_id = {h["_id"]: _hit(h) for h in (*bm25, *knn)}
    order = rrf_merge([h["_id"] for h in bm25], [h["_id"] for h in knn])
    return [by_id[i] for i in order[:size]]


def get_document(
    client: Elasticsearch,
    name: str,
    filename: str,
    size: int = 10000,
    roles: list[str] | None = None,
) -> list[dict]:
    """특정 문서의 청크들을 순번대로 반환한다."""
    if not client.indices.exists(index=name):
        return []
    es_query = _with_acl({"term": {"filename": _nfc(filename)}}, roles)
    resp = client.search(
        index=name,
        query=es_query,
        sort=[{"index": "asc"}],
        size=size,
    )
    return [_hit(h) for h in resp["hits"]["hits"]]


def list_documents(
    client: Elasticsearch,
    name: str,
    size: int = 1000,
    roles: list[str] | None = None,
) -> list[dict]:
    """색인된 문서 목록(파일명 + 청크 수)을 파일명 순으로 반환한다."""
    if not client.indices.exists(index=name):
        return []
    kwargs: dict = {
        "index": name,
        "size": 0,
        "aggs": {
            "docs": {
                "terms": {"field": "filename", "size": size, "order": {"_key": "asc"}},
                "aggs": {"last": {"max": {"field": "indexed_at"}}},
            }
        },
    }
    acl = _acl_filter(roles)
    if acl:
        kwargs["query"] = {"bool": {"filter": acl}}
    resp = client.search(**kwargs)
    buckets = resp["aggregations"]["docs"]["buckets"]
    return [
        {
            "filename": b["key"],
            "chunk_count": b["doc_count"],
            "indexed_at": b["last"].get("value_as_string"),
        }
        for b in buckets
    ]


def files_matching(
    client: Elasticsearch,
    name: str,
    query: str,
    size: int = 50,
    roles: list[str] | None = None,
) -> list[dict]:
    """키워드(query)가 매칭되는 파일별 매칭 청크 수를 반환한다(BM25 + 파일명 집계)."""
    if not client.indices.exists(index=name):
        return []
    es_query = _with_acl({"match": {"text": query}}, roles)
    resp = client.search(
        index=name,
        size=0,
        query=es_query,
        aggs={"files": {"terms": {"field": "filename", "size": size}}},
    )
    return [
        {"filename": b["key"], "matches": b["doc_count"]}
        for b in resp["aggregations"]["files"]["buckets"]
    ]


def delete_document(client: Elasticsearch, name: str, filename: str) -> int:
    """특정 문서의 모든 청크를 삭제한다. 삭제 건수 반환."""
    if not client.indices.exists(index=name):  # 없는 인덱스면 refresh가 404 → 첫 업로드 전 가드
        return 0
    resp = client.delete_by_query(
        index=name, query={"term": {"filename": _nfc(filename)}}, ignore_unavailable=True
    )
    client.indices.refresh(index=name)
    return resp.get("deleted", 0)
