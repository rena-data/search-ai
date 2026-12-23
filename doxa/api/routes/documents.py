"""문서 라우트 — 업로드 · 조회 · 삭제."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from doxa.api.deps import effective_roles, get_current_user, require_admin
from doxa.core.auth import Principal
from doxa.core.cache import invalidate_query_cache
from doxa.core.config import get_settings
from doxa.core.exceptions import AuthorizationError, NotFoundError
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


@router.post("/restore", response_model=UploadResponse, summary="삭제한 문서 복구")
def restore(req: RestoreRequest, user: Principal = Depends(require_admin)) -> UploadResponse:
    """실수로 삭제한 문서를 **보관해 둔 텍스트로 다시 색인**합니다.

    `filename`과 청크 `texts` 배열을 보내면 재임베딩 후 검색 가능 상태로 되돌립니다.
    (화면의 '삭제 복구' 버튼이 이 API를 사용합니다.)
    """
    result = svc.restore_document(
        req.filename,
        req.texts,
        department=req.department,
        access_roles=req.access_roles,
    )
    invalidate_query_cache()
    return UploadResponse(**result)


@router.get("/documents", response_model=DocumentListResponse, summary="색인된 문서 목록")
def list_documents(user: Principal = Depends(get_current_user)) -> DocumentListResponse:
    """지금까지 색인된 **문서 목록**을 돌려줍니다(파일명 · 청크 수 · 색인 시각).

    특정 문서의 내용은 `GET /document/{filename}` 으로 조회하세요.
    """
    docs = svc.list_documents(roles=effective_roles(user))
    return DocumentListResponse(
        total=len(docs), documents=[DocumentSummary(**d) for d in docs]
    )


@router.post("/upload", response_model=UploadResponse, summary="문서 올려서 색인")
def upload(
    file: UploadFile = File(..., description="색인할 문서 파일 하나"),
    department: str | None = Form(default=None, description="문서 소유 부서(선택)"),
    access_roles: str | None = Form(default=None, description="허용 역할(쉼표 구분, 예: finance,admin)"),
    user: Principal = Depends(get_current_user),
) -> UploadResponse:
    """파일 하나를 올리면 **글자 추출(스캔은 OCR) → 분할 → 벡터화 → 색인**까지 자동 처리합니다.

    - 지원 형식: PDF · Word(docx) · PPT(pptx) · Excel(xlsx) · CSV · Markdown · TXT · HWP · Jupyter(.ipynb) · 이미지
    - 지원하지 않는 형식은 422로 거절합니다.
    - 색인이 끝나면 `/search`·`/ask` 에서 바로 검색됩니다.
    - 폴더를 통째로 넣으려면 터미널에서 `python -m scripts.ingest_folder <폴더>` 를 쓰세요.

    (파싱·임베딩은 무거운 작업이라 FastAPI 스레드풀에서 실행됩니다.)
    """
    filename = file.filename or "unknown"
    settings = get_settings()
    max_mb = settings.max_upload_mb
    if (file.size or 0) > max_mb * 1024 * 1024:  # Starlette가 집계한 크기로 무거운 처리 전에 거절(OOM 방지)
        raise HTTPException(status_code=413, detail=f"파일이 너무 큽니다(최대 {max_mb}MB).")
    if settings.api_auth_enabled and not user.is_admin:
        existing = svc.fetch_document(filename, roles=None)
        if existing:
            raise AuthorizationError("기존 문서를 덮어쓸 권한이 없습니다.")
    parsed_roles = (
        [r.strip() for r in access_roles.split(",") if r.strip()]
        if access_roles is not None and access_roles.strip()
        else None
    )
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=Path(filename).suffix)
    tmp_path = Path(tmp.name)  # 즉시 확보 → copy 실패해도 finally에서 정리됨
    try:
        with tmp:
            shutil.copyfileobj(file.file, tmp)
        result = svc.ingest_file(
            tmp_path,
            filename,
            department=department or (user.department if user.department != "all" else None),
            access_roles=parsed_roles,
        )
    finally:
        tmp_path.unlink(missing_ok=True)
    invalidate_query_cache()
    return UploadResponse(**result)


# {filename:path}: 폴더 재귀 색인의 상대경로(하위폴더/파일.pdf)처럼 slash 포함 식별자 허용
@router.get(
    "/document/{filename:path}", response_model=DocumentResponse, summary="문서 내용(청크) 보기"
)
def get_document(filename: str, user: Principal = Depends(get_current_user)) -> DocumentResponse:
    """특정 문서의 **전체 내용을 청크 단위**로 돌려줍니다. 없으면 404.

    `filename`은 목록(`GET /documents`)의 파일명을 그대로 넣으세요(하위폴더 경로 포함 가능).
    """
    chunks = svc.fetch_document(filename, roles=effective_roles(user))
    if not chunks:
        raise NotFoundError(f"문서를 찾을 수 없습니다: {filename}")
    first = chunks[0]
    return DocumentResponse(
        filename=filename,
        chunk_count=len(chunks),
        chunks=[SearchHit(**c) for c in chunks],
        department=first.get("department"),
        access_roles=first.get("access_roles"),
    )


@router.delete("/document/{filename:path}", response_model=DeleteResponse, summary="문서 삭제")
def delete_document(filename: str, user: Principal = Depends(require_admin)) -> DeleteResponse:
    """문서의 **모든 청크를 색인에서 삭제**하고 삭제된 청크 수를 반환합니다.

    실수로 지웠다면 `POST /restore` 로 되돌릴 수 있습니다(화면에선 자동 보관됩니다).
    """
    deleted = svc.remove_document(filename)
    invalidate_query_cache()
    return DeleteResponse(filename=filename, deleted=deleted)
