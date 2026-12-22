"""검색 품질 정량 평가 CLI — BM25 vs Dense vs Hybrid(RRF) vs Hybrid+Rerank 4-Way 벤치마크.

실행 예:
    python -m scripts.eval_retrieval
    python -m scripts.eval_retrieval --min-mrr 0.60 --json-out eval/report.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from doxa.core.config import get_settings
from doxa.eval.metrics import evaluate_queries
from doxa.search import delete_index, get_client
from doxa.services import documents as doc_svc

DEFAULT_MODES: tuple[str, ...] = ("bm25", "dense", "hybrid_rrf", "hybrid_rrf_rerank")

# 평가 모드 → (search mode, rerank_override)
_MODE_SPEC: dict[str, tuple[str, bool]] = {
    "bm25": ("bm25", False),
    "dense": ("dense", False),
    "hybrid_rrf": ("hybrid", False),
    "hybrid_rrf_rerank": ("hybrid", True),
}


def load_golden_qa(path: Path) -> list[dict]:
    """JSONL 형식 골든 QA 세트를 로드한다."""
    items: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        items.append(json.loads(line))
    return items


def format_markdown_report(results_by_mode: dict[str, dict], top_k: int = 5) -> str:
    """모드별 평가 요약을 GitHub Markdown 비교표로 포맷한다."""
    lines = [
        "## DoXA Retrieval Benchmark Report",
        "",
        f"| Mode | Recall@1 | Recall@3 | Recall@{top_k} | MRR@{top_k} | NDCG@{top_k} | P50 (ms) | P95 (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mode, summary in results_by_mode.items():
        lat = summary["latency"]
        lines.append(
            f"| `{mode}` | {summary.get('recall@1', 0.0):.4f} | {summary.get('recall@3', 0.0):.4f} "
            f"| {summary.get(f'recall@{top_k}', 0.0):.4f} | {summary.get(f'mrr@{top_k}', 0.0):.4f} "
            f"| {summary.get(f'ndcg@{top_k}', 0.0):.4f} | {lat['p50']:.1f} | {lat['p95']:.1f} |"
        )
    return "\n".join(lines) + "\n"


def ingest_corpus(corpus_dir: Path) -> int:
    """평가 코퍼스 디렉터리의 마크다운/텍스트 문서를 모두 색인한다."""
    count = 0
    for path in sorted(corpus_dir.iterdir()):
        if not path.is_file() or path.name.startswith("."):
            continue
        doc_svc.ingest_file(path, path.name)
        count += 1
    return count


def run_benchmark(
    qa_items: list[dict],
    modes: tuple[str, ...] = DEFAULT_MODES,
    top_k: int = 5,
) -> dict[str, dict]:
    """지정된 검색 모드들에 대해 골든 QA 세트를 실행하고 집계 결과를 반환한다."""
    results_by_mode: dict[str, dict] = {}
    for eval_mode in modes:
        search_mode, rerank_flag = _MODE_SPEC[eval_mode]
        records: list[dict] = []
        for item in qa_items:
            t0 = time.perf_counter()
            hits = doc_svc.search(
                item["query"],
                mode=search_mode,
                size=top_k,
                rerank_override=rerank_flag,
                strict_rerank=rerank_flag,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            records.append(
                {
                    "id": item["id"],
                    "category": item.get("category", "unknown"),
                    "relevant": item.get("relevant_docs", []),
                    "retrieved": [h["filename"] for h in hits],
                    "latency_ms": elapsed_ms,
                }
            )
        results_by_mode[eval_mode] = evaluate_queries(
            records, ks=tuple(dict.fromkeys((1, 3, top_k)))
        )
    return results_by_mode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DoXA 4-Way 검색 품질 정량 평가")
    parser.add_argument("--corpus", type=Path, default=Path("eval/corpus"), help="평가 문서 폴더")
    parser.add_argument("--qa", type=Path, default=Path("eval/golden_qa.jsonl"), help="골든 QA JSONL 경로")
    parser.add_argument("--index", default="doxa-eval-chunks", help="평가 전용 ES 인덱스명")
    parser.add_argument("--top-k", type=int, default=5, help="Top-K (기본 5)")
    parser.add_argument(
        "--modes",
        nargs="+",
        choices=list(_MODE_SPEC.keys()),
        default=list(DEFAULT_MODES),
        help="평가할 검색 모드 목록",
    )
    parser.add_argument("--skip-ingest", action="store_true", help="코퍼스 재색인을 건너뜀")
    parser.add_argument("--keep-index", action="store_true", help="종료 후 평가 인덱스를 삭제하지 않음")
    parser.add_argument("--min-mrr", type=float, default=0.0, help="최소 MRR@K 회귀 게이트 임계치")
    parser.add_argument("--gate-mode", default="hybrid_rrf", help="MRR 게이트 기준 모드")
    parser.add_argument("--json-out", type=Path, default=None, help="JSON 리포트 저장 경로")
    parser.add_argument("--markdown-out", type=Path, default=None, help="Markdown 리포트 저장 경로")
    args = parser.parse_args(argv)

    os.environ["DOXA_ES_INDEX"] = args.index
    get_settings.cache_clear()

    client = get_client()
    if not client.ping():
        print("ERROR: Elasticsearch에 연결할 수 없습니다.", file=sys.stderr)
        return 2

    qa_items = load_golden_qa(args.qa)
    try:
        if not args.skip_ingest:
            delete_index(client, args.index)
            n_docs = ingest_corpus(args.corpus)
            print(f"Indexed {n_docs} corpus documents into '{args.index}'.", file=sys.stderr)

        results = run_benchmark(qa_items, modes=tuple(args.modes), top_k=args.top_k)
        md = format_markdown_report(results, top_k=args.top_k)
        print(md)

        if args.markdown_out:
            args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
            args.markdown_out.write_text(md, encoding="utf-8")
        if args.json_out:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(
                json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
            )

        summary_path = os.getenv("GITHUB_STEP_SUMMARY")
        if summary_path:
            with open(summary_path, "a", encoding="utf-8") as sf:
                sf.write(md)

        if args.min_mrr > 0:
            gate_mode = args.gate_mode if args.gate_mode in results else args.modes[-1]
            actual_mrr = results[gate_mode][f"mrr@{args.top_k}"]
            if actual_mrr < args.min_mrr:
                print(
                    f"GATE FAILED: {gate_mode} MRR@{args.top_k}={actual_mrr:.4f} < {args.min_mrr:.4f}",
                    file=sys.stderr,
                )
                return 1
            print(
                f"GATE PASSED: {gate_mode} MRR@{args.top_k}={actual_mrr:.4f} >= {args.min_mrr:.4f}",
                file=sys.stderr,
            )
        return 0
    finally:
        if not args.keep_index and not args.skip_ingest:
            delete_index(client, args.index)
        get_settings.cache_clear()


if __name__ == "__main__":
    raise SystemExit(main())
