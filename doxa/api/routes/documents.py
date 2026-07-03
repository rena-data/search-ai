"""문서 라우트 — 업로드 · 조회 · 삭제."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, UploadFile

from doxa.core.exceptions import NotFoundError
from doxa.schemas.document import (
    DeleteResponse,
    DocumentListResponse,
    DocumentResponse,
    DocumentSummary,
    RestoreRequest,
    SearchHit,
    UploadResponse,
)
from doxa.services import documents as svc

router = APIRouter(tags=["documents"])


@router.post("/restore", response_model=UploadResponse)
def restore(req: RestoreRequest) -> UploadResponse:
    """삭제한 문서를 보관해 둔 텍스트로 복구(재색인)한다."""
    return UploadResponse(**svc.restore_document(req.filename, req.texts))


@router.get("/documents", response_model=DocumentListResponse)
def list_documents() -> DocumentListResponse:
    """업로드된 문서 목록(파일명 + 청크 수)."""
    docs = svc.list_documents()
    return DocumentListResponse(
        total=len(docs), documents=[DocumentSummary(**d) for d in docs]
    )


@router.post("/upload", response_model=UploadResponse)
def upload(file: UploadFile = File(...)) -> UploadResponse:
    """파일을 받아 파싱→…→색인한다. 지원하지 않는 형식은 422(ParserError).

    무거운 블로킹 작업(파싱·임베딩)이라 sync def로 둔다 → FastAPI가 스레드풀에서
    실행해 이벤트 루프를 막지 않는다.
    """
    filename = file.filename or "unknown"
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=Path(filename).suffix)
    tmp_path = Path(tmp.name)  # 즉시 확보 → copy 실패해도 finally에서 정리됨
    try:
        with tmp:
            shutil.copyfileobj(file.file, tmp)
        result = svc.ingest_file(tmp_path, filename)
    finally:
        tmp_path.unlink(missing_ok=True)
    return UploadResponse(**result)


# {filename:path}: 폴더 재귀 색인의 상대경로(하위폴더/파일.pdf)처럼 slash 포함 식별자 허용
@router.get("/document/{filename:path}", response_model=DocumentResponse)
def get_document(filename: str) -> DocumentResponse:
    """색인된 문서의 청크 목록. 없으면 404(ErrorResponse 봉투)."""
    chunks = svc.fetch_document(filename)
    if not chunks:
        raise NotFoundError(f"문서를 찾을 수 없습니다: {filename}")
    return DocumentResponse(
        filename=filename,
        chunk_count=len(chunks),
        chunks=[SearchHit(**c) for c in chunks],
    )


@router.delete("/document/{filename:path}", response_model=DeleteResponse)
def delete_document(filename: str) -> DeleteResponse:
    """문서의 모든 청크를 삭제한다."""
    return DeleteResponse(filename=filename, deleted=svc.remove_document(filename))
