"""폴더의 문서를 스캔해 자동 색인한다(증분 + 삭제 동기화).

실행:
  python -m scripts.ingest_folder [폴더경로 ...] [--recursive] [--force] [--prefix-root]
  - 폴더경로 생략 시 설정값(DOXA_DOCS_DIR, 기본 data/inbox)
  - --recursive/-r : 하위 폴더까지 스캔
  - --force        : 기록(manifest) 무시하고 전부 재색인
  - --prefix-root  : doc_id 앞에 최상위 폴더명 접두어 부여(다중 폴더 시 자동 활성화)

기존 ingest_file 파이프라인(파싱→OCR→청킹→임베딩→색인)을 그대로 재사용한다.
- 증분: 폴더별 manifest(json)에 {mtime, size, md5}를 기록(레거시 v1 float manifest 자동 마이그레이션).
  mtime만 바뀌고 md5가 동일하면 재파싱/재임베딩을 건너뛰고 메타데이터만 갱신한다.
- 삭제: 폴더에서 사라진 파일은 색인에서도 제거(동기화).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from doxa.core.config import get_settings
from doxa.parsers import supported_suffixes
from doxa.services.documents import ingest_file, remove_document

SUPPORTED = supported_suffixes()
_MD5_CHUNK_SIZE = 65_536


def _manifest_path(root: Path) -> Path:
    """루트별 manifest 경로(루트 경로 해시로 분리 → 폴더 바꿔도 섞이지 않음)."""
    tag = hashlib.md5(str(root).encode()).hexdigest()[:8]
    return Path("data") / f".ingest_{tag}.json"


def _file_md5(path: Path) -> str:
    """파일의 MD5 해시를 청크 단위로 계산한다."""
    h = hashlib.md5()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(_MD5_CHUNK_SIZE), b""):
            h.update(chunk)
    return h.hexdigest()


def migrate_manifest(raw: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """레거시 v1({rel_path: float_mtime}) manifest를 v2({doc_id: {mtime, size, md5}})로 정규화."""
    migrated: dict[str, dict[str, Any]] = {}
    for doc_id, value in raw.items():
        if isinstance(value, dict):
            migrated[doc_id] = {
                "mtime": float(value.get("mtime", 0.0)),
                "size": int(value["size"]) if value.get("size") is not None else -1,
                "md5": str(value.get("md5") or ""),
            }
        elif isinstance(value, (int, float)):
            migrated[doc_id] = {"mtime": float(value), "size": -1, "md5": ""}
    return migrated


def _load(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    return migrate_manifest(json.loads(path.read_text(encoding="utf-8")))


def _save(path: Path, data: dict[str, dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _make_doc_id(root: Path, rel: Path, prefix_root: bool) -> str:
    rel_str = rel.as_posix()
    return f"{root.name}/{rel_str}" if prefix_root else rel_str


def _scan(
    root: Path,
    recursive: bool,
    prefix_root: bool = False,
    manifest: dict[str, dict[str, Any]] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Path]]:
    """지원 확장자 파일을 스캔해 ({doc_id: {mtime, size, md5}}, {doc_id: Path})를 반환한다.

    기존 v2 manifest와 mtime·size가 모두 일치하면 파일을 다시 읽지 않고 기존 md5를 재사용한다.
    """
    files = root.rglob("*") if recursive else root.glob("*")
    meta: dict[str, dict[str, Any]] = {}
    paths: dict[str, Path] = {}
    prev_map = manifest or {}

    for p in files:
        if not p.is_file() or p.suffix.lower() not in SUPPORTED:
            continue
        rel = p.relative_to(root)
        # ~$: 오피스 임시, .: 숨김 파일/폴더(.ipynb_checkpoints 등) → 경로 어디든 있으면 제외
        if any(part.startswith(("~$", ".")) for part in rel.parts):
            continue
        doc_id = _make_doc_id(root, rel, prefix_root)
        st = p.stat()
        mtime = float(st.st_mtime)
        size = int(st.st_size)

        prev = prev_map.get(doc_id)
        if (
            isinstance(prev, dict)
            and prev.get("md5")
            and float(prev.get("mtime", -1.0)) == mtime
            and int(prev.get("size", -1)) == size
        ):
            md5 = str(prev["md5"])
        else:
            md5 = _file_md5(p)

        meta[doc_id] = {"mtime": mtime, "size": size, "md5": md5}
        paths[doc_id] = p
    return meta, paths


def _entry_changed(cur: float | dict[str, Any], prev: float | dict[str, Any] | None) -> bool:
    if prev is None:
        return True
    if not isinstance(cur, dict) and not isinstance(prev, dict):
        return float(cur) != float(prev)

    cur_mtime = float(cur["mtime"]) if isinstance(cur, dict) else float(cur)
    prev_mtime = float(prev["mtime"]) if isinstance(prev, dict) else float(prev)
    cur_size = cur.get("size") if isinstance(cur, dict) else None
    prev_size = prev.get("size") if isinstance(prev, dict) else None
    cur_md5 = str(cur.get("md5") or "") if isinstance(cur, dict) else ""
    prev_md5 = str(prev.get("md5") or "") if isinstance(prev, dict) else ""

    if cur_md5 and prev_md5:
        return cur_md5 != prev_md5
    if cur_mtime != prev_mtime:
        return True
    if cur_size is not None and prev_size is not None and int(prev_size) >= 0:
        return int(cur_size) != int(prev_size)
    return False


def plan_changes(current: dict[str, Any], manifest: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(색인/갱신할 목록, 삭제할 목록)을 계산한다(순수 함수, v1/v2 모두 호환)."""
    to_ingest = [doc for doc, entry in current.items() if _entry_changed(entry, manifest.get(doc))]
    to_delete = [doc for doc in manifest if doc not in current]
    return to_ingest, to_delete


def ingest_folder(
    root: Path,
    recursive: bool = False,
    force: bool = False,
    prefix_root: bool = False,
) -> dict[str, int]:
    manifest = {} if force else _load(_manifest_path(root))
    current, paths = _scan(root, recursive, prefix_root=prefix_root, manifest=manifest)
    to_ingest, to_delete = plan_changes(current, manifest)

    ingested = failed = duplicated = 0
    to_ingest_set = set(to_ingest)

    for doc_id in to_ingest:
        try:
            res = ingest_file(paths[doc_id], doc_id)  # doc_id = 상대경로(또는 root 접두어 포함)
            manifest[doc_id] = current[doc_id]
            if res.get("duplicate_of"):  # 내용 동일한 파일이 이미 있음 → 색인 안 함
                duplicated += 1
                print(f"  ⊘ 중복(내용 동일), 건너뜀: {doc_id}")
            else:
                ingested += 1
                print(f"  ✓ 색인: {doc_id}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  ✗ 실패: {doc_id} — {exc}")

    # mtime만 바뀌고 md5가 동일한 파일이나 v1→v2 마이그레이션 대상은 재색인 없이 메타데이터만 갱신
    for doc_id, entry in current.items():
        if doc_id not in to_ingest_set:
            manifest[doc_id] = entry

    for doc_id in to_delete:
        remove_document(doc_id)
        manifest.pop(doc_id, None)
        print(f"  − 삭제: {doc_id}")

    _save(_manifest_path(root), manifest)
    skipped = len(current) - ingested - failed - duplicated
    print(
        f"\n완료 — 색인 {ingested} · 중복 {duplicated} · 건너뜀 {skipped} "
        f"· 삭제 {len(to_delete)} · 실패 {failed}"
    )
    return {
        "ingested": ingested,
        "duplicated": duplicated,
        "skipped": skipped,
        "removed": len(to_delete),
        "failed": failed,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="폴더 문서 자동 색인(증분·삭제 동기화)")
    ap.add_argument("folders", nargs="*", help="스캔할 폴더(여러 개 가능, 생략 시 DOXA_DOCS_DIR)")
    ap.add_argument("--recursive", "-r", action="store_true", help="하위 폴더까지")
    ap.add_argument("--force", action="store_true", help="기록 무시하고 전부 재색인")
    ap.add_argument(
        "--prefix-root",
        action="store_true",
        help="doc_id 앞에 최상위 폴더명 접두어 부여(다중 폴더 지정 시 자동 활성화)",
    )
    args = ap.parse_args()

    # 여러 폴더: CLI 인자 여러 개 또는 DOXA_DOCS_DIR 콤마 구분(예: /경로A,/경로B)
    raw = args.folders or get_settings().docs_dir.split(",")
    roots = [Path(p.strip()).expanduser().resolve() for p in raw if p.strip()]
    if not any(r.is_dir() for r in roots):
        print(f"색인할 폴더가 없습니다: {[str(r) for r in roots]}")
        sys.exit(1)

    use_prefix = args.prefix_root or len(roots) > 1
    for root in roots:
        if not root.is_dir():
            print(f"⚠️ 폴더 없음, 건너뜀: {root}")
            continue
        print(f"📂 대상 폴더: {root}  (recursive={args.recursive}, prefix_root={use_prefix})")
        ingest_folder(root, recursive=args.recursive, force=args.force, prefix_root=use_prefix)


if __name__ == "__main__":
    main()
