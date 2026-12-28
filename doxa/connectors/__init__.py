"""엔터프라이즈 지식 커넥터 프레임워크 (증분 동기화 · 소스 ACL 매핑)."""

from __future__ import annotations

from doxa.connectors.base import (
    ConnectorDocument,
    KnowledgeConnector,
    SyncItemResult,
    SyncReport,
    SyncState,
    map_source_acl,
    sha256_text,
)
from doxa.connectors.local_workspace import (
    SUPPORTED_CONNECTOR_TYPES,
    LocalFolderConnector,
    NotionExportConnector,
    SlackExportConnector,
    create_connector,
    delete_connector_document,
    ingest_connector_document,
)

__all__ = [
    "ConnectorDocument",
    "KnowledgeConnector",
    "LocalFolderConnector",
    "NotionExportConnector",
    "SUPPORTED_CONNECTOR_TYPES",
    "SlackExportConnector",
    "SyncItemResult",
    "SyncReport",
    "SyncState",
    "create_connector",
    "delete_connector_document",
    "ingest_connector_document",
    "map_source_acl",
    "sha256_text",
]
