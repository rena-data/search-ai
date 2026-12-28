"""커넥터 동기화 API 경계 계약(Pydantic)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ConnectorStatusResponse(BaseModel):
    state_path: str | None = None
    tracked_documents: int = 0
    by_connector: dict[str, int] = Field(default_factory=dict)
    last_sync_at: str | None = None
    supported_connectors: list[str] = Field(default_factory=list)


class ConnectorSyncRequest(BaseModel):
    connector_type: Literal["local_folder", "notion_export", "slack_export"] = "local_folder"
    path: str = Field(..., min_length=1, description="동기화 대상 로컬 디렉터리 경로")
    source_name: str | None = Field(default=None, description="워크스페이스/소스 표시 이름")
    dry_run: bool = Field(default=True, description="True면 실제 색인 없이 변경 예정 내역만 산출")
    acl_rules: dict[str, list[str]] | None = Field(
        default=None,
        description="폴더/채널별 DoXA ACL 그룹 오버라이드 규칙 (예: {'finance': ['finance', 'admin']})",
    )
    state_path: str | None = Field(default=None, description="증분 동기화 상태 JSON 파일 경로(선택)")


class ConnectorSyncItem(BaseModel):
    external_id: str
    filename: str
    action: Literal["add", "update", "skip", "delete", "failed"]
    content_hash: str
    department: str | None = None
    acl_groups: list[str] = Field(default_factory=list)
    chunk_count: int = 0
    error: str | None = None


class ConnectorSyncResponse(BaseModel):
    connector_type: str
    source_name: str
    dry_run: bool
    total_discovered: int
    added: int
    updated: int
    skipped: int
    deleted: int = 0
    failed: int
    synced_at: str
    items: list[ConnectorSyncItem] = Field(default_factory=list)
