"""로컬 워크스페이스 커넥터 — Notion Markdown export · Slack JSON export · 로컬 팀 폴더."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from doxa.chunking import chunk_by_window
from doxa.connectors.base import ConnectorDocument, KnowledgeConnector, map_source_acl
from doxa.core.cache import invalidate_query_cache
from doxa.core.config import get_settings
from doxa.embedding import get_embedder
from doxa.models.chunk import build_chunks
from doxa.parsers import parse_document
from doxa.preprocess import preprocess_pages
from doxa.search import create_index, delete_document, get_client, index_chunks

SUPPORTED_CONNECTOR_TYPES = ("local_folder", "notion_export", "slack_export")

_TEXT_EXTS = {".md", ".markdown", ".txt", ".csv", ".json"}
_NOTION_ID_RE = re.compile(r"\s+[0-9a-f]{32}$", re.IGNORECASE)


def _clean_notion_stem(name: str) -> str:
    """Notion export 파일/폴더명 끝의 32자리 16진수 페이지 ID를 제거한다."""
    return _NOTION_ID_RE.sub("", name).strip() or name


def _has_hidden_part(rel: Path) -> bool:
    """상대 경로의 모든 세그먼트 중 숨김 파일/디렉터리(`.git`, `.archive` 등)가 있는지 확인한다."""
    return any(part.startswith(".") for part in rel.parts)


def _read_text_with_fallback(path: Path) -> str:
    """UTF-8(BOM 포함)을 우선 시도하고 CP949/EUC-KR 폴백 후 최종 replace 디코딩한다."""
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _format_slack_ts(raw_ts: str | float | None) -> str:
    if raw_ts is None:
        return ""
    try:
        dt = datetime.fromtimestamp(float(raw_ts), tz=timezone.utc)
        return dt.strftime("%H:%M")
    except (ValueError, TypeError, OSError):
        return ""


class NotionExportConnector(KnowledgeConnector):
    """Notion Markdown/CSV 내보내기 디렉터리 커넥터."""

    connector_type = "notion_export"

    def __init__(
        self,
        root_path: Path | str,
        *,
        source_name: str | None = None,
        acl_rules: dict[str, list[str]] | None = None,
        default_groups: list[str] | None = None,
    ) -> None:
        self.root_path = Path(root_path)
        super().__init__(
            source_name or self.root_path.name or "notion",
            acl_rules=acl_rules,
            default_groups=default_groups,
        )

    def discover(self) -> list[ConnectorDocument]:
        if not self.root_path.is_dir():
            return []
        docs: list[ConnectorDocument] = []
        for path in sorted(self.root_path.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(self.root_path)
            if _has_hidden_part(rel):
                continue
            if path.suffix.lower() not in {".md", ".markdown", ".csv"}:
                continue
            cleaned_parts = [
                _clean_notion_stem(p) for p in rel.parts[:-1]
            ] + [f"{_clean_notion_stem(path.stem)}{path.suffix.lower()}"]
            rel_logical = "/".join(cleaned_parts)
            display_title = _clean_notion_stem(path.stem)
            text = _read_text_with_fallback(path).strip()
            if not text:
                continue
            root_clean = _clean_notion_stem(self.root_path.name)
            acl_target = f"{root_clean}/{rel_logical}" if root_clean else rel_logical
            dept, acl_groups = map_source_acl(
                acl_target,
                connector_type=self.connector_type,
                acl_rules=self.acl_rules,
                default_groups=self.default_groups,
            )
            docs.append(
                ConnectorDocument(
                    external_id=f"notion:{self.source_name}:{rel.as_posix()}",
                    filename=f"notion/{self.source_name}/{rel.as_posix()}",
                    connector_type=self.connector_type,
                    source_name=self.source_name,
                    title=display_title,
                    content=text,
                    source_path=str(path),
                    department=dept,
                    acl_groups=acl_groups,
                    metadata={
                        "relative_path": rel.as_posix(),
                        "display_path": rel_logical,
                        "title": display_title,
                    },
                    updated_at=datetime.fromtimestamp(
                        path.stat().st_mtime, tz=timezone.utc
                    ).isoformat(),
                )
            )
        return docs


class SlackExportConnector(KnowledgeConnector):
    """Slack 채널 JSON 내보내기 디렉터리 커넥터."""

    connector_type = "slack_export"

    def __init__(
        self,
        root_path: Path | str,
        *,
        source_name: str | None = None,
        acl_rules: dict[str, list[str]] | None = None,
        default_groups: list[str] | None = None,
    ) -> None:
        self.root_path = Path(root_path)
        super().__init__(
            source_name or self.root_path.name or "slack",
            acl_rules=acl_rules,
            default_groups=default_groups,
        )

    def _load_users(self) -> dict[str, str]:
        users_file = self.root_path / "users.json"
        if not users_file.is_file():
            return {}
        try:
            raw = json.loads(users_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        mapping: dict[str, str] = {}
        if isinstance(raw, list):
            for u in raw:
                if not isinstance(u, dict) or not u.get("id"):
                    continue
                profile = u.get("profile") or {}
                name = (
                    profile.get("display_name")
                    or profile.get("real_name")
                    or u.get("real_name")
                    or u.get("name")
                    or u["id"]
                )
                mapping[str(u["id"])] = str(name)
        return mapping

    def discover(self) -> list[ConnectorDocument]:
        if not self.root_path.is_dir():
            return []
        users = self._load_users()
        docs: list[ConnectorDocument] = []
        for channel_dir in sorted(p for p in self.root_path.iterdir() if p.is_dir()):
            if channel_dir.name.startswith("."):
                continue
            channel_name = channel_dir.name
            dept, acl_groups = map_source_acl(
                f"#{channel_name}",
                connector_type=self.connector_type,
                acl_rules=self.acl_rules,
                default_groups=self.default_groups,
            )
            for day_file in sorted(channel_dir.glob("*.json")):
                if day_file.name.startswith("."):
                    continue
                try:
                    messages = json.loads(day_file.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if not isinstance(messages, list):
                    continue
                lines: list[str] = [f"# #{channel_name} ({day_file.stem})"]
                msg_count = 0
                for msg in messages:
                    if not isinstance(msg, dict):
                        continue
                    body = str(msg.get("text") or "").strip()
                    if not body:
                        continue
                    uid = str(msg.get("user") or msg.get("username") or "unknown")
                    author = users.get(uid, uid)
                    hhmm = _format_slack_ts(msg.get("ts"))
                    prefix = f"[{hhmm}] " if hhmm else ""
                    lines.append(f"- {prefix}**{author}**: {body}")
                    msg_count += 1
                if msg_count == 0:
                    continue
                content = "\n".join(lines)
                docs.append(
                    ConnectorDocument(
                        external_id=f"slack:{self.source_name}:{channel_name}/{day_file.name}",
                        filename=f"slack/{self.source_name}/{channel_name}/{day_file.stem}.md",
                        connector_type=self.connector_type,
                        source_name=self.source_name,
                        title=f"#{channel_name} ({day_file.stem})",
                        content=content,
                        source_path=str(day_file),
                        department=dept,
                        acl_groups=acl_groups,
                        metadata={
                            "workspace": self.source_name,
                            "channel": channel_name,
                            "message_count": msg_count,
                        },
                        updated_at=datetime.fromtimestamp(
                            day_file.stat().st_mtime, tz=timezone.utc
                        ).isoformat(),
                    )
                )
        return docs


class LocalFolderConnector(KnowledgeConnector):
    """로컬 팀 공유 폴더 커넥터 (폴더 경로 기반 ACL 자동 매핑 + 증분 동기화)."""

    connector_type = "local_folder"

    def __init__(
        self,
        root_path: Path | str,
        *,
        source_name: str | None = None,
        acl_rules: dict[str, list[str]] | None = None,
        default_groups: list[str] | None = None,
    ) -> None:
        self.root_path = Path(root_path)
        super().__init__(
            source_name or self.root_path.name or "local",
            acl_rules=acl_rules,
            default_groups=default_groups,
        )

    def _read_content(self, path: Path) -> str:
        if path.suffix.lower() in _TEXT_EXTS:
            return _read_text_with_fallback(path).strip()
        try:
            parsed = parse_document(path)
            return preprocess_pages(parsed.pages).strip()
        except Exception:  # noqa: BLE001
            return ""

    def discover(self) -> list[ConnectorDocument]:
        if not self.root_path.is_dir():
            return []
        docs: list[ConnectorDocument] = []
        root_name = self.root_path.name
        for path in sorted(self.root_path.rglob("*")):
            if not path.is_file():
                continue
            rel_path = path.relative_to(self.root_path)
            if _has_hidden_part(rel_path):
                continue
            rel = rel_path.as_posix()
            text = self._read_content(path)
            if not text:
                continue
            acl_target = f"{root_name}/{rel}" if root_name else rel
            dept, acl_groups = map_source_acl(
                acl_target,
                connector_type=self.connector_type,
                acl_rules=self.acl_rules,
                default_groups=self.default_groups,
            )
            docs.append(
                ConnectorDocument(
                    external_id=f"local:{self.source_name}:{rel}",
                    filename=f"local/{self.source_name}/{rel}",
                    connector_type=self.connector_type,
                    source_name=self.source_name,
                    content=text,
                    source_path=str(path),
                    department=dept,
                    acl_groups=acl_groups,
                    metadata={"relative_path": rel},
                    updated_at=datetime.fromtimestamp(
                        path.stat().st_mtime, tz=timezone.utc
                    ).isoformat(),
                )
            )
        return docs


def create_connector(
    connector_type: str,
    root_path: Path | str,
    *,
    source_name: str | None = None,
    acl_rules: dict[str, list[str]] | None = None,
    default_groups: list[str] | None = None,
) -> KnowledgeConnector:
    """커넥터 유형 문자열로 적절한 커넥터 인스턴스를 생성한다."""
    ctype = connector_type.strip().lower()
    if ctype == "notion_export":
        return NotionExportConnector(
            root_path,
            source_name=source_name,
            acl_rules=acl_rules,
            default_groups=default_groups,
        )
    if ctype == "slack_export":
        return SlackExportConnector(
            root_path,
            source_name=source_name,
            acl_rules=acl_rules,
            default_groups=default_groups,
        )
    if ctype == "local_folder":
        return LocalFolderConnector(
            root_path,
            source_name=source_name,
            acl_rules=acl_rules,
            default_groups=default_groups,
        )
    raise ValueError(f"지원하지 않는 커넥터 유형입니다: {connector_type}")


def ingest_connector_document(doc: ConnectorDocument) -> dict[str, Any]:
    """커넥터 문서를 청킹·임베딩·ACL 메타데이터와 함께 Elasticsearch에 색인한다."""
    settings = get_settings()
    chunks = build_chunks(doc.filename, chunk_by_window(doc.content))
    if not chunks:
        return {"filename": doc.filename, "chunk_count": 0}
    embedder = get_embedder()
    vectors = embedder.embed([c.text for c in chunks])
    client = get_client()
    create_index(client, settings.es_index, embedder.dimension)
    delete_document(client, settings.es_index, doc.filename)
    roles = list(doc.acl_groups) if doc.acl_groups else list(settings.default_access_roles)
    n = index_chunks(
        client,
        settings.es_index,
        chunks,
        vectors,
        content_hash=doc.content_hash,
        department=doc.department,
        access_roles=roles,
    )
    invalidate_query_cache()
    return {"filename": doc.filename, "chunk_count": n}


def delete_connector_document(filename: str) -> int:
    """소스에서 삭제된 커넥터 문서의 모든 청크를 Elasticsearch에서 제거한다."""
    settings = get_settings()
    deleted = delete_document(get_client(), settings.es_index, filename)
    invalidate_query_cache()
    return deleted
