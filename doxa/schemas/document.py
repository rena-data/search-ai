"""문서/검색 API 경계 계약(Pydantic)."""

from __future__ import annotations

from pydantic import BaseModel


class UploadResponse(BaseModel):
    filename: str
    filetype: str
    chunk_count: int
    duplicate_of: str | None = None  # 내용이 같은 문서가 이미 있어 스킵된 경우 그 원본 파일명


class SearchHit(BaseModel):
    id: str
    score: float | None = None
    filename: str
    text: str
    department: str | None = None
    access_roles: list[str] | None = None


class SearchResponse(BaseModel):
    query: str
    mode: str
    results: list[SearchHit]


class DocumentResponse(BaseModel):
    filename: str
    chunk_count: int
    chunks: list[SearchHit]
    department: str | None = None
    access_roles: list[str] | None = None


class DocumentSummary(BaseModel):
    filename: str
    chunk_count: int
    indexed_at: str | None = None


class DocumentListResponse(BaseModel):
    total: int
    documents: list[DocumentSummary]


class DeleteResponse(BaseModel):
    filename: str
    deleted: int


class RestoreRequest(BaseModel):
    filename: str
    texts: list[str]
    department: str | None = None
    access_roles: list[str] | None = None


class FileMatch(BaseModel):
    filename: str
    matches: int


class Citation(BaseModel):
    index: int
    chunk_id: str
    filename: str
    snippet: str
    score: float | None = None


class AskResponse(BaseModel):
    question: str
    rewritten_query: str | None = None
    retrieval_retried: bool = False
    answer: str
    files: list[FileMatch] = []   # 질문 키워드가 매칭된 파일(정확한 구조화 데이터)
    sources: list[SearchHit]
    citations: list[Citation] = []
