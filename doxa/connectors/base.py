"""커넥터 추상 인터페이스, SHA-256 기반 증분 동기화 상태 추적기, 소스 ACL 매핑."""

from __future__ import annotations

import hashlib
import json
import re
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

SyncAction = Literal["add", "update", "skip"]

# 폴더명/채널명/워크스페이스 경로 세그먼트 → (department, acl_groups) 기본 엔터프라이즈 매핑
_DEFAULT_ACL_KEYWORDS: list[tuple[tuple[str, ...], str, list[str]]] = [
    (("finance", "fin", "재무", "회계"), "finance", ["finance", "admin"]),
    (("hr", "people", "인사", "채용"), "hr", ["hr", "admin"]),
    (("legal", "법무", "계약"), "legal", ["legal", "admin"]),
    (("security", "infosec", "보안"), "security", ["security", "admin"]),
    (("engineering", "eng", "dev", "개발", "기술"), "engineering", ["engineering", "admin"]),
    (("executive", "exec", "경영", "임원"), "executive", ["executive", "admin"]),
    (("sales", "영업"), "sales", ["sales", "admin"]),
]
_RESTRICTED_MARKERS = ("private", "confidential", "secret", "restricted", "기밀", "대외비", "비공개")


def sha256_text(text: str) -> str:
    """문자열 본문의 SHA-256 해시(hex)를 반환한다."""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def map_source_acl(
    source_path_or_channel: str,
    *,
    connector_type: str = "local_folder",
    acl_rules: dict[str, list[str]] | None = None,
    default_groups: list[str] | None = None,
) -> tuple[str | None, list[str]]:
    """소스 경로·채널·워크스페이스 이름을 DoXA ``(department, acl_groups)``로 매핑한다.

    우선순위:
    1) 사용자 지정 ``acl_rules`` (키가 경로나 채널 세그먼트와 일치하거나 접두사 매칭)
    2) 내장 엔터프라이즈 부서/채널 규칙 (예: ``finance/``, ``#hr-private``, ``재무/``)
    3) 기본 그룹 (``default_groups`` 또는 ``["public"]``)
    """
    raw = (source_path_or_channel or "").strip()
    normalized = raw.replace("\\", "/").lstrip("#").lower()
    segments = [s for s in re.split(r"[/_\-\s#]+", normalized) if s]

    # 1) 사용자 지정 ACL 규칙 우선 적용
    if acl_rules:
        for rule_key, groups in acl_rules.items():
            rk = rule_key.strip().replace("\\", "/").lstrip("#").lower()
            if not rk:
                continue
            if (
                normalized == rk
                or normalized.startswith(f"{rk}/")
                or f"/{rk}/" in f"/{normalized}/"
                or rk in segments
            ):
                cleaned = list(dict.fromkeys(str(g).strip() for g in groups if str(g).strip()))
                dept = cleaned[0] if cleaned and cleaned[0] not in ("public", "admin") else None
                return dept, cleaned or list(default_groups or ["public"])

    # 2) 내장 부서/보안 키워드 규칙
    department: str | None = None
    acl_groups: list[str] = []
    for keywords, dept_name, mapped_groups in _DEFAULT_ACL_KEYWORDS:
        if any(seg in keywords for seg in segments):
            department = dept_name
            acl_groups = list(mapped_groups)
            break

    is_restricted = any(seg in _RESTRICTED_MARKERS for seg in segments)
    if is_restricted:
        if not acl_groups:
            acl_groups = ["admin"]
        else:
            acl_groups = [g for g in acl_groups if g != "public"]
            if "admin" not in acl_groups:
                acl_groups.append("admin")

    if acl_groups:
        return department, list(dict.fromkeys(acl_groups))

    # 3) 기본 공개 그룹 (커넥터 유형에 따라 기본값 유지)
    _ = connector_type
    fallback = list(default_groups or ["public"])
    return department, list(dict.fromkeys(fallback))


@dataclass(slots=True)
class ConnectorDocument:
    """외부/로컬 지식 소스에서 수집한 정규화 문서 단위."""

    external_id: str
    filename: str
    connector_type: str
    source_name: str
    content: str
    source_path: str | None = None
    department: str | None = None
    acl_groups: list[str] = field(default_factory=lambda: ["public"])
    title: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    updated_at: str | None = None
    _content_hash: str | None = field(default=None, repr=False)

    @property
    def content_hash(self) -> str:
        """문서 본문의 SHA-256 해시."""
        if self._content_hash is None:
            self._content_hash = sha256_text(self.content)
        return self._content_hash


@dataclass(slots=True)
class SyncItemResult:
    """개별 문서 동기화 처리 결과."""

    external_id: str
    filename: str
    action: Literal["add", "update", "skip", "delete", "failed"]
    content_hash: str
    department: str | None = None
    acl_groups: list[str] = field(default_factory=list)
    chunk_count: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "external_id": self.external_id,
            "filename": self.filename,
            "action": self.action,
            "content_hash": self.content_hash,
            "department": self.department,
            "acl_groups": list(self.acl_groups),
            "chunk_count": self.chunk_count,
            "error": self.error,
        }


@dataclass(slots=True)
class SyncReport:
    """증분 동기화 실행 요약 리포트."""

    connector_type: str
    source_name: str
    dry_run: bool
    total_discovered: int = 0
    added: int = 0
    updated: int = 0
    skipped: int = 0
    deleted: int = 0
    failed: int = 0
    items: list[SyncItemResult] = field(default_factory=list)
    synced_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "connector_type": self.connector_type,
            "source_name": self.source_name,
            "dry_run": self.dry_run,
            "total_discovered": self.total_discovered,
            "added": self.added,
            "updated": self.updated,
            "skipped": self.skipped,
            "deleted": self.deleted,
            "failed": self.failed,
            "synced_at": self.synced_at,
            "items": [item.to_dict() for item in self.items],
        }


class SyncState:
    """SHA-256 콘텐츠 해시 기반 증분 동기화 상태 추적기.

    ``state_path``를 지정하면 JSON 파일로 영속화하며, ``None``이면 인메모리로 동작한다.
    """

    def __init__(self, state_path: Path | str | None = None) -> None:
        self.state_path = Path(state_path) if state_path is not None else None
        self.records: dict[str, dict[str, Any]] = {}
        self.last_sync_at: str | None = None
        if self.state_path is not None and self.state_path.is_file():
            self.load()

    def classify(self, doc: ConnectorDocument) -> SyncAction:
        """문서가 신규(add), 변경(update), 미변경(skip)인지 판별한다."""
        existing = self.records.get(doc.external_id)
        if existing is None:
            return "add"
        same_hash = existing.get("content_hash") == doc.content_hash
        same_acl = sorted(existing.get("acl_groups") or []) == sorted(doc.acl_groups)
        same_dept = existing.get("department") == doc.department
        if same_hash and same_acl and same_dept:
            return "skip"
        return "update"

    def mark_synced(self, doc: ConnectorDocument) -> None:
        """동기화가 완료된 문서의 해시와 ACL 메타데이터를 기록한다."""
        now = datetime.now(timezone.utc).isoformat()
        self.records[doc.external_id] = {
            "content_hash": doc.content_hash,
            "filename": doc.filename,
            "connector_type": doc.connector_type,
            "source_name": doc.source_name,
            "department": doc.department,
            "acl_groups": list(doc.acl_groups),
            "synced_at": now,
        }
        self.last_sync_at = now

    def remove(self, external_id: str) -> bool:
        """상태에서 특정 문서를 제거한다."""
        return self.records.pop(external_id, None) is not None

    def load(self) -> None:
        """JSON 상태 파일에서 동기화 이력을 불러온다."""
        if self.state_path is None or not self.state_path.is_file():
            return
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if isinstance(data, dict):
            recs = data.get("records")
            if isinstance(recs, dict):
                self.records = recs
            self.last_sync_at = data.get("last_sync_at")

    def save(self) -> None:
        """현재 동기화 이력을 JSON 상태 파일에 저장한다."""
        if self.state_path is None:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "last_sync_at": self.last_sync_at,
            "records": self.records,
        }
        self.state_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def summary(self) -> dict[str, Any]:
        """커넥터별 추적 문서 수 등 상태 요약을 반환한다."""
        by_connector: dict[str, int] = {}
        for rec in self.records.values():
            ctype = str(rec.get("connector_type") or "unknown")
            by_connector[ctype] = by_connector.get(ctype, 0) + 1
        return {
            "state_path": str(self.state_path) if self.state_path is not None else None,
            "tracked_documents": len(self.records),
            "by_connector": by_connector,
            "last_sync_at": self.last_sync_at,
        }


class KnowledgeConnector(ABC):
    """엔터프라이즈 지식 소스 커넥터 추상 기반 클래스."""

    connector_type: str = "generic"

    def __init__(
        self,
        source_name: str,
        *,
        acl_rules: dict[str, list[str]] | None = None,
        default_groups: list[str] | None = None,
    ) -> None:
        self.source_name = source_name
        self.acl_rules = acl_rules or {}
        self.default_groups = list(default_groups) if default_groups else ["public"]

    @abstractmethod
    def discover(self) -> list[ConnectorDocument]:
        """소스에서 동기화 대상 문서를 수집해 반환한다."""

    def sync_incremental(
        self,
        state: SyncState,
        *,
        dry_run: bool = False,
        ingest_fn: Callable[[ConnectorDocument], dict[str, Any]] | None = None,
        delete_fn: Callable[[str], Any] | None = None,
    ) -> SyncReport:
        """SHA-256 해시 비교로 신규/변경 문서를 증분 동기화하고 삭제된 문서를 정리한다."""
        docs = self.discover()
        discovered_ids = {doc.external_id for doc in docs}
        report = SyncReport(
            connector_type=self.connector_type,
            source_name=self.source_name,
            dry_run=dry_run,
            total_discovered=len(docs),
        )
        for doc in docs:
            action = state.classify(doc)
            if action == "skip":
                report.skipped += 1
                report.items.append(
                    SyncItemResult(
                        external_id=doc.external_id,
                        filename=doc.filename,
                        action="skip",
                        content_hash=doc.content_hash,
                        department=doc.department,
                        acl_groups=list(doc.acl_groups),
                    )
                )
                continue

            chunk_count = 0
            if not dry_run:
                try:
                    if ingest_fn is not None:
                        res = ingest_fn(doc)
                        chunk_count = int(res.get("chunk_count", 0)) if isinstance(res, dict) else 0
                    state.mark_synced(doc)
                except Exception as exc:  # noqa: BLE001
                    report.failed += 1
                    report.items.append(
                        SyncItemResult(
                            external_id=doc.external_id,
                            filename=doc.filename,
                            action="failed",
                            content_hash=doc.content_hash,
                            department=doc.department,
                            acl_groups=list(doc.acl_groups),
                            error=str(exc),
                        )
                    )
                    continue

            if action == "add":
                report.added += 1
            else:
                report.updated += 1
            report.items.append(
                SyncItemResult(
                    external_id=doc.external_id,
                    filename=doc.filename,
                    action=action,
                    content_hash=doc.content_hash,
                    department=doc.department,
                    acl_groups=list(doc.acl_groups),
                    chunk_count=chunk_count,
                )
            )

        # 소스에서 사라진 기존 색인 문서 정리 (현재 커넥터/소스에 속한 항목만 대상)
        stale_entries = [
            (ext_id, rec)
            for ext_id, rec in list(state.records.items())
            if rec.get("connector_type") == self.connector_type
            and rec.get("source_name") == self.source_name
            and ext_id not in discovered_ids
        ]
        for ext_id, rec in stale_entries:
            stale_filename = str(rec.get("filename") or "")
            stale_hash = str(rec.get("content_hash") or "")
            stale_dept = rec.get("department")
            stale_acl = list(rec.get("acl_groups") or [])
            if not dry_run:
                try:
                    if delete_fn is not None and stale_filename:
                        delete_fn(stale_filename)
                    state.remove(ext_id)
                except Exception as exc:  # noqa: BLE001
                    report.failed += 1
                    report.items.append(
                        SyncItemResult(
                            external_id=ext_id,
                            filename=stale_filename,
                            action="failed",
                            content_hash=stale_hash,
                            department=stale_dept,
                            acl_groups=stale_acl,
                            error=str(exc),
                        )
                    )
                    continue
            report.deleted += 1
            report.items.append(
                SyncItemResult(
                    external_id=ext_id,
                    filename=stale_filename,
                    action="delete",
                    content_hash=stale_hash,
                    department=stale_dept,
                    acl_groups=stale_acl,
                )
            )

        if not dry_run and state.state_path is not None:
            state.save()
        return report
