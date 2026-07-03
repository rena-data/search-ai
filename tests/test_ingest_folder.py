"""폴더 색인 증분/삭제 계산(plan_changes) 테스트 — 인프라 불필요."""

from __future__ import annotations

from scripts.ingest_folder import plan_changes


def test_new_and_changed_are_ingested_unchanged_skipped():
    current = {"a.pdf": 100.0, "b.pdf": 200.0, "c.pdf": 300.0}
    manifest = {"a.pdf": 100.0, "b.pdf": 150.0}  # a=동일, b=수정, c=신규
    to_ingest, to_delete = plan_changes(current, manifest)
    assert set(to_ingest) == {"b.pdf", "c.pdf"}  # a는 건너뜀(동일)
    assert to_delete == []


def test_removed_file_is_deleted():
    current = {"a.pdf": 100.0}
    manifest = {"a.pdf": 100.0, "gone.pdf": 50.0}
    to_ingest, to_delete = plan_changes(current, manifest)
    assert to_ingest == []
    assert to_delete == ["gone.pdf"]


def test_empty_manifest_ingests_all():
    to_ingest, to_delete = plan_changes({"a.pdf": 1.0, "b.pdf": 2.0}, {})
    assert set(to_ingest) == {"a.pdf", "b.pdf"}
    assert to_delete == []
