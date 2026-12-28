"""엔터프라이즈 커넥터 동기화 상태 및 증분 동기화 실행 라우트."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query

from doxa.api.deps import get_current_user, require_admin
from doxa.connectors import (
    SUPPORTED_CONNECTOR_TYPES,
    SyncState,
    create_connector,
    delete_connector_document,
    ingest_connector_document,
)
from doxa.core.auth import Principal
from doxa.core.config import get_settings
from doxa.schemas.connector import (
    ConnectorStatusResponse,
    ConnectorSyncItem,
    ConnectorSyncRequest,
    ConnectorSyncResponse,
)

router = APIRouter(prefix="/connectors", tags=["connectors"])

_DEFAULT_STATE_FILE = ".doxa_connector_state.json"


def _resolve_state_path(state_path: str | None) -> Path:
    if state_path:
        return Path(state_path)
    settings = get_settings()
    return Path(settings.docs_dir) / _DEFAULT_STATE_FILE


@router.get("/status", response_model=ConnectorStatusResponse, summary="커넥터 증분 동기화 상태 조회")
def connector_status(
    state_path: str | None = Query(default=None, description="조회할 동기화 상태 파일 경로(선택)"),
    user: Principal = Depends(get_current_user),
) -> ConnectorStatusResponse:
    """커넥터별 추적 문서 수와 최근 동기화 시각을 반환한다."""
    _ = user
    state = SyncState(_resolve_state_path(state_path))
    summary = state.summary()
    return ConnectorStatusResponse(
        **summary,
        supported_connectors=list(SUPPORTED_CONNECTOR_TYPES),
    )


@router.post("/sync", response_model=ConnectorSyncResponse, summary="커넥터 증분 동기화 실행(Dry-run / Ingest)")
def connector_sync(
    req: ConnectorSyncRequest,
    user: Principal = Depends(require_admin),
) -> ConnectorSyncResponse:
    """Notion export · Slack JSON export · 로컬 폴더를 SHA-256 해시 기반으로 증분 동기화한다."""
    _ = user
    target_dir = Path(req.path)
    if not target_dir.is_dir():
        raise HTTPException(status_code=400, detail=f"동기화 대상 디렉터리가 존재하지 않습니다: {req.path}")

    state = SyncState(_resolve_state_path(req.state_path))
    connector = create_connector(
        req.connector_type,
        target_dir,
        source_name=req.source_name,
        acl_rules=req.acl_rules,
    )
    report = connector.sync_incremental(
        state,
        dry_run=req.dry_run,
        ingest_fn=None if req.dry_run else ingest_connector_document,
        delete_fn=None if req.dry_run else delete_connector_document,
    )
    payload = report.to_dict()
    return ConnectorSyncResponse(
        connector_type=payload["connector_type"],
        source_name=payload["source_name"],
        dry_run=payload["dry_run"],
        total_discovered=payload["total_discovered"],
        added=payload["added"],
        updated=payload["updated"],
        skipped=payload["skipped"],
        deleted=payload["deleted"],
        failed=payload["failed"],
        synced_at=payload["synced_at"],
        items=[ConnectorSyncItem(**item) for item in payload["items"]],
    )
