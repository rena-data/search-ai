"""문서/검색 API 경계 계약(Pydantic)."""

from __future__ import annotations

from pydantic import BaseModel


class UploadResponse(BaseModel):
    filename: str
    filetype: str
    chunks: int


class SearchHit(BaseModel):
    id: str
    score: float | None = None
    filename: str
    text: str


class SearchResponse(BaseModel):
    query: str
    mode: str
    results: list[SearchHit]


class DocumentResponse(BaseModel):
    filename: str
    chunk_count: int
    chunks: list[SearchHit]


class DocumentSummary(BaseModel):
    filename: str
    chunks: int


class DocumentListResponse(BaseModel):
    total: int
    documents: list[DocumentSummary]


class DeleteResponse(BaseModel):
    filename: str
    deleted: int


class AskResponse(BaseModel):
    question: str
    answer: str
    sources: list[SearchHit]
