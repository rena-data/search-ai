"""폴더 색인 증분/삭제 계산(plan_changes) 및 v2 manifest·prefix-root 테스트 — 인프라 불필요."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from scripts import ingest_folder as mod
from scripts.ingest_folder import ingest_folder, migrate_manifest, plan_changes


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


def test_plan_changes_skips_when_mtime_changes_but_md5_matches():
    current = {
        "same.txt": {"mtime": 200.0, "size": 12, "md5": "abc123"},
        "changed.txt": {"mtime": 200.0, "size": 12, "md5": "def456"},
    }
    manifest = {
        "same.txt": {"mtime": 100.0, "size": 12, "md5": "abc123"},
        "changed.txt": {"mtime": 100.0, "size": 12, "md5": "old999"},
    }
    to_ingest, to_delete = plan_changes(current, manifest)
    assert to_ingest == ["changed.txt"]
    assert to_delete == []


def test_md5_skip_on_mtime_touch_updates_manifest_without_reingest(tmp_path, monkeypatch):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    target = docs_dir / "note.txt"
    target.write_text("hello doxa", encoding="utf-8")
    manifest_file = tmp_path / "manifest.json"

    calls: list[tuple[Path, str]] = []

    def fake_ingest(path: Path, doc_id: str) -> dict:
        calls.append((path, doc_id))
        return {"chunks": 1}

    monkeypatch.setattr(mod, "_manifest_path", lambda _root: manifest_file)
    monkeypatch.setattr(mod, "ingest_file", fake_ingest)
    monkeypatch.setattr(mod, "remove_document", lambda _doc_id: None)

    # 1차 실행: 신규 색인
    res1 = ingest_folder(docs_dir)
    assert res1["ingested"] == 1
    assert len(calls) == 1
    saved1 = json.loads(manifest_file.read_text(encoding="utf-8"))
    expected_md5 = hashlib.md5(b"hello doxa").hexdigest()
    assert saved1["note.txt"]["md5"] == expected_md5
    assert saved1["note.txt"]["size"] == len(b"hello doxa")

    # mtime만 변경(내용 동일)
    new_mtime = saved1["note.txt"]["mtime"] + 120.0
    os.utime(target, (new_mtime, new_mtime))

    # 2차 실행: md5 동일 → 재색인 건너뛰고 manifest mtime만 갱신
    res2 = ingest_folder(docs_dir)
    assert res2["ingested"] == 0
    assert res2["skipped"] == 1
    assert len(calls) == 1  # 재호출 없음
    saved2 = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert abs(saved2["note.txt"]["mtime"] - new_mtime) < 1.0
    assert saved2["note.txt"]["md5"] == expected_md5

    # 내용 변경 → 재색인
    target.write_text("hello doxa v2", encoding="utf-8")
    res3 = ingest_folder(docs_dir)
    assert res3["ingested"] == 1
    assert len(calls) == 2


def test_v1_float_manifest_auto_migration(tmp_path, monkeypatch):
    # 순수 변환 함수 검증
    migrated = migrate_manifest({"legacy.txt": 1234.5})
    assert migrated == {"legacy.txt": {"mtime": 1234.5, "size": -1, "md5": ""}}

    docs_dir = tmp_path / "legacy_docs"
    docs_dir.mkdir()
    doc = docs_dir / "legacy.txt"
    doc.write_text("same content", encoding="utf-8")
    mtime = doc.stat().st_mtime

    # v1 포맷({rel_path: float_mtime}) manifest 파일 준비
    manifest_file = tmp_path / "v1_manifest.json"
    manifest_file.write_text(json.dumps({"legacy.txt": mtime}), encoding="utf-8")

    calls: list[str] = []
    monkeypatch.setattr(mod, "_manifest_path", lambda _root: manifest_file)
    monkeypatch.setattr(mod, "ingest_file", lambda _p, doc_id: calls.append(doc_id) or {})
    monkeypatch.setattr(mod, "remove_document", lambda _doc_id: None)

    res = ingest_folder(docs_dir)
    assert res["ingested"] == 0
    assert res["skipped"] == 1
    assert calls == []

    # 디스크에 v2 포맷으로 자동 마이그레이션 저장되었는지 확인
    upgraded = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert isinstance(upgraded["legacy.txt"], dict)
    assert upgraded["legacy.txt"]["mtime"] == mtime
    assert upgraded["legacy.txt"]["size"] == len(b"same content")
    assert upgraded["legacy.txt"]["md5"] == hashlib.md5(b"same content").hexdigest()


def test_prefix_root_and_multi_root_prevent_collisions(tmp_path, monkeypatch):
    dir_a = tmp_path / "team_a"
    dir_b = tmp_path / "team_b"
    (dir_a / "sub").mkdir(parents=True)
    (dir_b / "sub").mkdir(parents=True)
    file_a = dir_a / "sub" / "report.txt"
    file_b = dir_b / "sub" / "report.txt"
    file_a.write_text("team A report", encoding="utf-8")
    file_b.write_text("team B report", encoding="utf-8")

    manifests = {
        dir_a.resolve(): tmp_path / "m_a.json",
        dir_b.resolve(): tmp_path / "m_b.json",
    }
    monkeypatch.setattr(mod, "_manifest_path", lambda root: manifests[root.resolve()])

    recorded: list[tuple[Path, str]] = []

    def fake_ingest(path: Path, doc_id: str) -> dict:
        assert path.exists()
        recorded.append((path.resolve(), doc_id))
        return {"chunks": 1}

    monkeypatch.setattr(mod, "ingest_file", fake_ingest)
    monkeypatch.setattr(mod, "remove_document", lambda _doc_id: None)

    # 1) 다중 폴더 CLI 실행 → --prefix-root 미지정이어도 자동 접두어 활성화
    monkeypatch.setattr(sys, "argv", ["ingest_folder", str(dir_a), str(dir_b), "--recursive"])
    mod.main()

    doc_ids = {doc_id for _, doc_id in recorded}
    assert doc_ids == {"team_a/sub/report.txt", "team_b/sub/report.txt"}

    # 2) 단일 폴더 + --prefix-root 명시 플래그 검증
    recorded.clear()
    manifests[dir_a.resolve()].unlink()
    monkeypatch.setattr(
        sys, "argv", ["ingest_folder", str(dir_a), "--recursive", "--prefix-root"]
    )
    mod.main()
    assert recorded == [(file_a.resolve(), "team_a/sub/report.txt")]
