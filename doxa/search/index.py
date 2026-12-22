"""인덱스 매핑 및 생성/삭제.

한 문서(=청크)에 ``text``(BM25 키워드 검색)와 ``embedding``(dense_vector, 코사인 kNN)을
함께 둬서 두 방식(키워드 + 의미)을 모두 지원한다. text 필드는 한글 형태소 분석기(nori)로
분석한다 → "매출은"이 [매출, 은]으로 분해돼 "매출" 검색에 걸린다.
(nori 플러그인은 docker/es.Dockerfile에서 설치)
"""

from __future__ import annotations

from elasticsearch import Elasticsearch


def build_mapping(dim: int) -> dict:
    """청크 인덱스 매핑(벡터 차원 dim)을 만든다."""
    return {
        "properties": {
            "filename": {"type": "keyword"},
            "content_hash": {"type": "keyword"},  # 내용 동일 중복 방지용
            "department": {"type": "keyword"},  # 문서 소유 부서(ACL/필터링용)
            "access_roles": {"type": "keyword"},  # 열람 허용 역할 목록(RBAC/ACL)
            "index": {"type": "integer"},
            "indexed_at": {"type": "date"},
            "text": {"type": "text", "analyzer": "nori"},
            "embedding": {
                "type": "dense_vector",
                "dims": dim,
                "index": True,
                "similarity": "cosine",
            },
        }
    }


def create_index(client: Elasticsearch, name: str, dim: int) -> bool:
    """인덱스가 없으면 생성한다. 새로 만들었으면 True."""
    if client.indices.exists(index=name):
        return False
    client.indices.create(index=name, mappings=build_mapping(dim))
    return True


def delete_index(client: Elasticsearch, name: str) -> None:
    """인덱스를 삭제한다(없어도 오류 없음)."""
    client.indices.delete(index=name, ignore_unavailable=True)
