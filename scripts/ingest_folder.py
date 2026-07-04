"""폴더의 문서를 스캔해 자동 색인한다(증분 + 삭제 동기화).

실행:
  python -m scripts.ingest_folder [폴더경로] [--recursive] [--force]
  - 폴더경로 생략 시 설정값(DOXA_DOCS_DIR, 기본 data/inbox)
  - --recursive/-r : 하위 폴더까지 스캔
  - --force        : 기록(manifest) 무시하고 전부 재색인

기존 ingest_file 파이프라인(파싱→OCR→청킹→임베딩→색인)을 그대로 재사용한다.
- 증분: 폴더별 manifest(json)에 파일 수정시각을 기록 → 안 바뀐 파일은 건너뜀.
- 삭제: 폴더에서 사라진 파일은 색인에서도 제거(동기화).
문서 식별자는 '루트 기준 상대경로'라 하위 폴더 파일도 구분되고 경로가 그대로 보인다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from doxa.core.config import get_settings
from doxa.parsers import supported_suffixes
from doxa.services.documents import ingest_file, remove_document

SUPPORTED = supported_suffixes()


def _manifest_path(root: Path) -> Path:
    """루트별 manifest 경로(루트 경로 해시로 분리 → 폴더 바꿔도 섞이지 않음)."""
    tag = hashlib.md5(str(root).encode()).hexdigest()[:8]
    return Path("data") / f".ingest_{tag}.json"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _scan(root: Path, recursive: bool) -> dict[str, float]:
    """{상대경로: 수정시각} — 지원 확장자 파일만(임시·숨김 파일/폴더 제외)."""
    files = root.rglob("*") if recursive else root.glob("*")
    out: dict[str, float] = {}
    for p in files:
        if not p.is_file() or p.suffix.lower() not in SUPPORTED:
            continue
        rel = p.relative_to(root)
        # ~$: 오피스 임시, .: 숨김 파일/폴더(.ipynb_checkpoints 등) → 경로 어디든 있으면 제외
        if any(part.startswith(("~$", ".")) for part in rel.parts):
            continue
        out[str(rel)] = p.stat().st_mtime
    return out


def plan_changes(current: dict, manifest: dict) -> tuple[list[str], list[str]]:
    """(색인/갱신할 목록, 삭제할 목록)을 계산한다(순수 함수)."""
    to_ingest = [doc for doc, mtime in current.items() if manifest.get(doc) != mtime]
    to_delete = [doc for doc in manifest if doc not in current]
    return to_ingest, to_delete


def ingest_folder(root: Path, recursive: bool = False, force: bool = False) -> dict:
    manifest = {} if force else _load(_manifest_path(root))
    current = _scan(root, recursive)
    to_ingest, to_delete = plan_changes(current, manifest)

    ingested = failed = duplicated = 0
    for doc_id in to_ingest:
        try:
            res = ingest_file(root / doc_id, doc_id)  # doc_id = 상대경로 → 식별자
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
    args = ap.parse_args()

    # 여러 폴더: CLI 인자 여러 개 또는 DOXA_DOCS_DIR 콤마 구분(예: /경로A,/경로B)
    # ponytail: 문서 식별자가 '폴더 기준 상대경로'라, 다른 폴더에 같은 상대경로 파일이 있으면
    #           덮어씀(나중 폴더 우선). 폴더별로 이름이 겹치면 상위 폴더명을 접두어로 붙이는 식으로 보강.
    raw = args.folders or get_settings().docs_dir.split(",")
    roots = [Path(p.strip()).expanduser().resolve() for p in raw if p.strip()]
    if not any(r.is_dir() for r in roots):
        print(f"색인할 폴더가 없습니다: {[str(r) for r in roots]}")
        sys.exit(1)

    for root in roots:
        if not root.is_dir():
            print(f"⚠️ 폴더 없음, 건너뜀: {root}")
            continue
        print(f"📂 대상 폴더: {root}  (recursive={args.recursive})")
        ingest_folder(root, recursive=args.recursive, force=args.force)


if __name__ == "__main__":
    main()
