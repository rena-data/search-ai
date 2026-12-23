"""DoXA 오프라인 대규모 코퍼스(1,000+ 문서) 청킹·중복제거·검색 스트레스 벤치마크 CLI.

외부 Elasticsearch / Ollama 의존성 없이 로컬·CI 환경에서 결정론적으로 실행된다:
1. 부서·도메인별 합성 엔터프라이즈 문서 코퍼스 생성(의도적 중복 문서 포함)
2. 텍스트 전처리(`clean_text`) + MD5 중복 제거 + 슬라이딩 윈도우 청킹(`chunk_by_window`) 처리량 측정
3. 인메모리 Okapi BM25 + TF-IDF 역색인 구축 및 `rrf_merge` 기반 하이브리드 융합 지연시간(P50/P95/P99 ms)·QPS 측정
4. `tracemalloc` 기반 피크 메모리(MiB) 프로파일링 및 Markdown/JSON 리포트 출력

실행 예:
    python -m scripts.benchmark_scale --docs 1000 --queries 50
    python -m scripts.benchmark_scale --docs 1500 --queries 100 --json-out eval/scale_report.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import time
import tracemalloc
from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from doxa.chunking import chunk_by_window
from doxa.preprocess import clean_text
from doxa.search.store import rrf_merge

_TOKEN_RE = re.compile(r"[0-9A-Za-z가-힣]+")

_DEPARTMENTS: tuple[dict[str, Any], ...] = (
    {
        "dept": "finance",
        "roles": ["finance", "public"],
        "topics": ["법인카드 정산", "분기 예산 집행", "세금계산서 발행", "결산 감사", "매출 인식 기준"],
        "keywords": ["예산", "회계", "결산", "승인", "전표", "EBITDA", "GAAP", "세무", "법인카드", "지출결의"],
    },
    {
        "dept": "hr",
        "roles": ["hr", "public"],
        "topics": ["연차 휴가 규정", "성과 평가 가이드", "온보딩 체크리스트", "복리후생 안내", "원격근무 정책"],
        "keywords": ["연차", "휴가", "평가", "온보딩", "근태", "급여", "보상", "채용", "교육", "복리후생"],
    },
    {
        "dept": "engineering",
        "roles": ["engineering", "public"],
        "topics": ["마이크로서비스 배포", "장애 대응 런북", "검색 인덱싱 아키텍처", "보안 코드 리뷰", "API 버전 관리"],
        "keywords": [
            "Kubernetes", "Elasticsearch", "BM25", "RRF", "파이프라인",
            "배포", "롤백", "모니터링", "지연시간", "SLA",
        ],
    },
    {
        "dept": "security",
        "roles": ["security", "admin"],
        "topics": ["접근 제어 정책", "OIDC SSO 연동", "암호화 키 관리", "침해사고 대응", "개인정보 보호 수칙"],
        "keywords": ["RBAC", "ACL", "OIDC", "JWKS", "JWT", "암호화", "감사로그", "제로트러스트", "권한", "취약점"],
    },
    {
        "dept": "legal",
        "roles": ["legal", "admin"],
        "topics": ["표준 비밀유지계약", "벤더 SLA 검토", "오픈소스 라이선스", "데이터 처리 위탁", "지식재산권 가이드"],
        "keywords": ["NDA", "계약서", "SLA", "라이선스", "개인정보", "위탁", "준법", "배상", "분쟁", "조항"],
    },
    {
        "dept": "operations",
        "roles": ["operations", "public"],
        "topics": [
            "사내 IT 자산 관리", "데이터센터 이중화", "백업 복구 절차",
            "헬프데스크 에스컬레이션", "구매 발주 프로세스",
        ],
        "keywords": ["자산", "이중화", "백업", "복구", "RPO", "RTO", "티켓", "발주", "운영", "점검"],
    },
)

_QUERY_TEMPLATES: tuple[str, ...] = (
    "{kw1} {kw2} 절차 안내",
    "{topic} 기준 및 승인 방법",
    "{dept} {kw1} 정책 요약",
    "{kw1} 관련 {kw2} 체크리스트",
    "{topic} {kw1} 예외 처리",
)


def tokenize(text: str) -> list[str]:
    """한글·영숫자 기반 경량 토크나이저."""
    return [m.group(0).lower() for m in _TOKEN_RE.finditer(text)]


def percentile(sorted_vals: Sequence[float], p: float) -> float:
    """선형 보간 백분위수(p in [0, 100])."""
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = (p / 100.0) * (len(sorted_vals) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac)


def generate_enterprise_corpus(
    num_docs: int = 1000,
    dup_ratio: float = 0.05,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """결정론적 합성 엔터프라이즈 문서 코퍼스를 생성한다.

    각 문서는 3~5개 문단(약 1,000~1,800자)으로 구성되어 슬라이딩 윈도우 청킹 시
    문서당 2~4개의 청크를 생성하며, ``dup_ratio`` 비율만큼 기존 문서 내용을 복제해
    MD5 중복 제거 경로를 현실적으로 검증한다.
    """
    if num_docs <= 0:
        raise ValueError("num_docs must be > 0")
    if not (0.0 <= dup_ratio < 1.0):
        raise ValueError("dup_ratio must be in [0.0, 1.0)")

    rng = random.Random(seed)
    docs: list[dict[str, Any]] = []
    num_dups = int(num_docs * dup_ratio)
    num_unique = max(1, num_docs - num_dups)

    for idx in range(num_unique):
        spec = _DEPARTMENTS[idx % len(_DEPARTMENTS)]
        dept = spec["dept"]
        topic = rng.choice(spec["topics"])
        kws = rng.sample(spec["keywords"], k=min(5, len(spec["keywords"])))
        doc_code = f"{dept.upper()}-{2024 + (idx % 3)}-{idx:04d}"
        quarter = f"Q{(idx % 4) + 1}"

        paragraphs = [
            f"# [{doc_code}] {topic} 표준 운영 지침 ({quarter})",
            (
                f"본 문서는 {dept} 부서의 {topic} 업무를 수행할 때 준수해야 하는 세부 절차를 정의한다. "
                f"핵심 관리 항목은 {', '.join(kws[:3])}이며, 모든 담당자는 사전 검토와 기록 보관을 완료해야 한다. "
                f"문서 식별자 {doc_code}는 분기별 감사 대상이며 관련 증빙은 최소 3년간 보관한다."
            ),
            (
                f"세부 실행 단계: 1단계 요청 접수 및 {kws[0]} 확인, 2단계 부서장 {kws[1]} 승인, "
                f"3단계 시스템 반영 및 {kws[2]} 검증 순으로 진행한다. "
                f"긴급 변경이 필요한 경우 {kws[3]} 기준에 따라 사후 보고서를 24시간 이내에 제출해야 한다. "
                f"처리 기한 초과 시 자동 알림이 발송되며 SLA 목표 응답 시간은 {15 + (idx % 45)}분이다."
            ),
            (
                f"예외 및 보안 준수 사항: {kws[4]} 관련 데이터는 승인된 역할({', '.join(spec['roles'])})에만 노출된다. "
                f"정기 점검은 매월 {(idx % 28) + 1}일에 수행하고, 이상 징후 발견 시 즉시 보안팀과 공유한다. "
                f"참고 코드 {doc_code}-{kws[0]} 항목은 사내 검색 인덱스에서 최신 버전으로 유지된다."
            ),
        ]
        if idx % 3 == 0:
            paragraphs.append(
                f"부록 사례({doc_code}): 지난 {quarter} 기간 동안 {topic} 프로세스 자동화를 통해 "
                f"{kws[0]} 처리 시간이 {10 + (idx % 40)}% 단축되었으며 "
                f"{kws[1]} 오류율은 0.{(idx % 9) + 1}% 미만으로 유지되었다."
            )

        docs.append(
            {
                "filename": f"{dept}/{doc_code}.md",
                "department": dept,
                "access_roles": list(spec["roles"]),
                "text": "\n\n".join(paragraphs),
            }
        )

    # 의도적 중복 문서 추가(파일명은 다르지만 본문 MD5 동일)
    for dup_idx in range(num_dups):
        src = docs[rng.randrange(num_unique)]
        docs.append(
            {
                "filename": f"duplicates/copy_{dup_idx:04d}_{Path(src['filename']).name}",
                "department": src["department"],
                "access_roles": list(src["access_roles"]),
                "text": src["text"],
            }
        )

    rng.shuffle(docs)
    return docs


def generate_queries(num_queries: int = 50, seed: int = 42) -> list[str]:
    """코퍼스 도메인 어휘에 맞춘 결정론적 벤치마크 질의 목록을 생성한다."""
    if num_queries <= 0:
        raise ValueError("num_queries must be > 0")
    rng = random.Random(seed + 1009)
    queries: list[str] = []
    for i in range(num_queries):
        spec = _DEPARTMENTS[i % len(_DEPARTMENTS)]
        kw1, kw2 = rng.sample(spec["keywords"], k=2)
        topic = rng.choice(spec["topics"])
        tpl = _QUERY_TEMPLATES[i % len(_QUERY_TEMPLATES)]
        queries.append(tpl.format(dept=spec["dept"], topic=topic, kw1=kw1, kw2=kw2))
    return queries


class InMemoryHybridIndex:
    """인메모리 Okapi BM25 + TF-IDF 코사인 역색인 및 RRF 하이브리드 검색기."""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.doc_ids: list[str] = []
        self.doc_lens: list[int] = []
        self.avgdl: float = 0.0
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.idf_bm25: dict[str, float] = {}
        self.idf_tfidf: dict[str, float] = {}
        self.doc_norms: list[float] = []

    def build(self, chunks: Sequence[tuple[str, str]]) -> None:
        """``(chunk_id, text)`` 목록으로 역색인을 구축한다."""
        n = len(chunks)
        self.doc_ids = []
        self.doc_lens = []
        self.postings = defaultdict(list)
        doc_tfs: list[Counter[str]] = []

        total_len = 0
        for doc_idx, (chunk_id, text) in enumerate(chunks):
            tokens = tokenize(text)
            self.doc_ids.append(chunk_id)
            self.doc_lens.append(len(tokens))
            total_len += len(tokens)
            tf = Counter(tokens)
            doc_tfs.append(tf)
            for term, freq in tf.items():
                self.postings[term].append((doc_idx, freq))

        self.avgdl = (total_len / n) if n else 0.0
        self.idf_bm25 = {}
        self.idf_tfidf = {}
        for term, plist in self.postings.items():
            df = len(plist)
            self.idf_bm25[term] = math.log(1.0 + (n - df + 0.5) / (df + 0.5))
            self.idf_tfidf[term] = math.log((n + 1.0) / (df + 1.0)) + 1.0

        self.doc_norms = []
        for tf in doc_tfs:
            sq = 0.0
            for term, freq in tf.items():
                w = (1.0 + math.log(freq)) * self.idf_tfidf[term]
                sq += w * w
            self.doc_norms.append(math.sqrt(sq) if sq > 0.0 else 1.0)

    def search_bm25(self, query: str, top_k: int = 15) -> list[str]:
        """Okapi BM25 상위 ``top_k`` 청크 ID를 반환한다."""
        if not self.doc_ids or top_k <= 0:
            return []
        q_terms = set(tokenize(query))
        scores: dict[int, float] = defaultdict(float)
        avgdl = self.avgdl or 1.0
        k1 = self.k1
        b = self.b

        for term in q_terms:
            plist = self.postings.get(term)
            if not plist:
                continue
            idf = self.idf_bm25[term]
            for doc_idx, freq in plist:
                dl = self.doc_lens[doc_idx]
                denom = freq + k1 * (1.0 - b + b * (dl / avgdl))
                scores[doc_idx] += idf * ((freq * (k1 + 1.0)) / denom)

        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:top_k]
        return [self.doc_ids[idx] for idx, _ in ranked]

    def search_tfidf(self, query: str, top_k: int = 15) -> list[str]:
        """TF-IDF 코사인 유사도 상위 ``top_k`` 청크 ID를 반환한다(RRF 2차 랭킹 신호)."""
        if not self.doc_ids or top_k <= 0:
            return []
        q_tf = Counter(tokenize(query))
        scores: dict[int, float] = defaultdict(float)
        for term, q_freq in q_tf.items():
            plist = self.postings.get(term)
            if not plist:
                continue
            idf = self.idf_tfidf[term]
            q_w = (1.0 + math.log(q_freq)) * idf
            for doc_idx, d_freq in plist:
                d_w = (1.0 + math.log(d_freq)) * idf
                scores[doc_idx] += q_w * d_w

        ranked = sorted(
            scores.items(),
            key=lambda item: (-(item[1] / self.doc_norms[item[0]]), item[0]),
        )[:top_k]
        return [self.doc_ids[idx] for idx, _ in ranked]

    def search_hybrid_rrf(self, query: str, top_k: int = 5, rrf_k: int = 60) -> list[str]:
        """BM25 + TF-IDF 순위를 DoXA ``rrf_merge`` 로 융합한다."""
        pool = max(top_k * 3, 15)
        bm25_ids = self.search_bm25(query, top_k=pool)
        tfidf_ids = self.search_tfidf(query, top_k=pool)
        return rrf_merge(bm25_ids, tfidf_ids, k=rrf_k)[:top_k]


def _latency_stats(samples_ms: Sequence[float]) -> dict[str, float]:
    vals = sorted(float(x) for x in samples_ms)
    return {
        "p50_ms": round(percentile(vals, 50.0), 3),
        "p95_ms": round(percentile(vals, 95.0), 3),
        "p99_ms": round(percentile(vals, 99.0), 3),
        "mean_ms": round(sum(vals) / len(vals), 3) if vals else 0.0,
    }


def run_scale_benchmark(
    *,
    num_docs: int = 1000,
    num_queries: int = 50,
    top_k: int = 5,
    chunk_size: int = 500,
    chunk_overlap: int = 100,
    dup_ratio: float = 0.05,
    seed: int = 42,
) -> dict[str, Any]:
    """전체 오프라인 스케일 벤치마크를 실행하고 구조화된 리포트 딕셔너리를 반환한다."""
    was_tracing = tracemalloc.is_tracing()
    if not was_tracing:
        tracemalloc.start()
    else:
        tracemalloc.reset_peak()

    try:
        t_gen0 = time.perf_counter()
        corpus = generate_enterprise_corpus(num_docs=num_docs, dup_ratio=dup_ratio, seed=seed)
        queries = generate_queries(num_queries=num_queries, seed=seed)
        gen_ms = (time.perf_counter() - t_gen0) * 1000.0

        # 1) 전처리 + MD5 중복 제거 + 슬라이딩 윈도우 청킹
        seen_hashes: dict[str, str] = {}
        chunks: list[tuple[str, str]] = []
        duplicate_docs = 0
        unique_docs = 0

        t_ingest0 = time.perf_counter()
        for doc in corpus:
            cleaned = clean_text(doc["text"])
            digest = hashlib.md5(cleaned.encode("utf-8")).hexdigest()
            if digest in seen_hashes:
                duplicate_docs += 1
                continue
            seen_hashes[digest] = doc["filename"]
            unique_docs += 1
            for idx, piece in enumerate(chunk_by_window(cleaned, size=chunk_size, overlap=chunk_overlap)):
                chunks.append((f"{doc['filename']}#{idx}", piece))
        ingest_sec = max(time.perf_counter() - t_ingest0, 1e-9)

        # 2) 인메모리 역색인 구축
        index = InMemoryHybridIndex()
        t_idx0 = time.perf_counter()
        index.build(chunks)
        index_build_ms = (time.perf_counter() - t_idx0) * 1000.0

        # 3) BM25 단독 & BM25+RRF 융합 질의 지연시간 측정
        bm25_latencies: list[float] = []
        rrf_latencies: list[float] = []
        non_empty_hits = 0

        t_bm25_total0 = time.perf_counter()
        for q in queries:
            t0 = time.perf_counter()
            index.search_bm25(q, top_k=top_k)
            bm25_latencies.append((time.perf_counter() - t0) * 1000.0)
        bm25_total_sec = max(time.perf_counter() - t_bm25_total0, 1e-9)

        t_rrf_total0 = time.perf_counter()
        for q in queries:
            t0 = time.perf_counter()
            hits = index.search_hybrid_rrf(q, top_k=top_k)
            rrf_latencies.append((time.perf_counter() - t0) * 1000.0)
            if hits:
                non_empty_hits += 1
        rrf_total_sec = max(time.perf_counter() - t_rrf_total0, 1e-9)

        current_bytes, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        if not was_tracing:
            tracemalloc.stop()

    return {
        "config": {
            "num_docs": num_docs,
            "num_queries": num_queries,
            "top_k": top_k,
            "chunk_size": chunk_size,
            "chunk_overlap": chunk_overlap,
            "dup_ratio": dup_ratio,
            "seed": seed,
        },
        "corpus_generation_ms": round(gen_ms, 2),
        "ingestion": {
            "total_docs": len(corpus),
            "unique_docs": unique_docs,
            "duplicate_docs": duplicate_docs,
            "total_chunks": len(chunks),
            "elapsed_ms": round(ingest_sec * 1000.0, 2),
            "docs_per_sec": round(len(corpus) / ingest_sec, 1),
            "chunks_per_sec": round(len(chunks) / ingest_sec, 1),
        },
        "index": {
            "indexed_chunks": len(index.doc_ids),
            "vocab_size": len(index.postings),
            "avg_chunk_tokens": round(index.avgdl, 2),
            "build_ms": round(index_build_ms, 2),
        },
        "retrieval": {
            "bm25": {
                **_latency_stats(bm25_latencies),
                "queries_per_sec": round(len(queries) / bm25_total_sec, 1),
            },
            "hybrid_rrf": {
                **_latency_stats(rrf_latencies),
                "queries_per_sec": round(len(queries) / rrf_total_sec, 1),
                "hit_rate": round(non_empty_hits / len(queries), 4) if queries else 0.0,
            },
        },
        "memory": {
            "current_mb": round(current_bytes / (1024 * 1024), 2),
            "peak_mb": round(peak_bytes / (1024 * 1024), 2),
        },
    }


def format_summary_table(report: dict[str, Any]) -> str:
    """벤치마크 결과를 읽기 쉬운 Markdown 요약표로 포맷한다."""
    ing = report["ingestion"]
    idx = report["index"]
    bm25 = report["retrieval"]["bm25"]
    rrf = report["retrieval"]["hybrid_rrf"]
    mem = report["memory"]

    doc_summary = f"{ing['total_docs']:,} ({ing['unique_docs']:,} / {ing['duplicate_docs']:,})"
    ingest_tput = f"{ing['docs_per_sec']:,.1f} docs/s · {ing['chunks_per_sec']:,.1f} chunks/s"
    rrf_lat = f"{rrf['p50_ms']:.2f} / {rrf['p95_ms']:.2f} / {rrf['p99_ms']:.2f} ms"

    lines = [
        "## DoXA Scale Benchmark Report",
        "",
        "| Stage / Metric | Value |",
        "|---|---:|",
        f"| Input Documents (Unique / Deduped) | {doc_summary} |",
        f"| Total Chunks Indexed | {ing['total_chunks']:,} (vocab: {idx['vocab_size']:,}) |",
        f"| Chunking + MD5 Dedup Throughput | {ingest_tput} |",
        f"| In-Memory Index Build Time | {idx['build_ms']:.2f} ms |",
        f"| BM25 Latency (P50 / P95 / P99) | {bm25['p50_ms']:.2f} / {bm25['p95_ms']:.2f} / {bm25['p99_ms']:.2f} ms |",
        f"| BM25 Throughput | {bm25['queries_per_sec']:,.1f} queries/s |",
        f"| Hybrid RRF Latency (P50 / P95 / P99) | {rrf_lat} |",
        f"| Hybrid RRF Throughput | {rrf['queries_per_sec']:,.1f} queries/s |",
        f"| Peak Memory (`tracemalloc`) | {mem['peak_mb']:.2f} MiB (current: {mem['current_mb']:.2f} MiB) |",
    ]
    return "\n".join(lines) + "\n"


def build_history_entry(
    report: dict[str, Any],
    *,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """벤치마크 리포트를 JSONL 이력 저장용 타임스탬프 요약 항목으로 변환한다."""
    ts = timestamp or datetime.now(timezone.utc).isoformat()
    ing = report["ingestion"]
    bm25 = report["retrieval"]["bm25"]
    rrf = report["retrieval"]["hybrid_rrf"]
    return {
        "timestamp": ts,
        "config": dict(report["config"]),
        "ingestion": {
            "total_docs": ing["total_docs"],
            "unique_docs": ing["unique_docs"],
            "duplicate_docs": ing["duplicate_docs"],
            "total_chunks": ing["total_chunks"],
            "docs_per_sec": ing["docs_per_sec"],
            "chunks_per_sec": ing["chunks_per_sec"],
        },
        "bm25": {
            "p50_ms": bm25["p50_ms"],
            "p95_ms": bm25["p95_ms"],
            "p99_ms": bm25["p99_ms"],
            "queries_per_sec": bm25["queries_per_sec"],
        },
        "hybrid_rrf": {
            "p50_ms": rrf["p50_ms"],
            "p95_ms": rrf["p95_ms"],
            "p99_ms": rrf["p99_ms"],
            "queries_per_sec": rrf["queries_per_sec"],
            "hit_rate": rrf["hit_rate"],
        },
        "memory": dict(report["memory"]),
    }


def load_history(history_file: Path) -> list[dict[str, Any]]:
    """JSONL 이력 파일에서 기존 벤치마크 요약 항목 목록을 읽는다."""
    if not history_file.is_file():
        return []
    entries: list[dict[str, Any]] = []
    for raw in history_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            entries.append(parsed)
    return entries


def append_history(history_file: Path, entry: dict[str, Any]) -> None:
    """JSONL 이력 파일 끝에 벤치마크 요약 항목 한 줄을 추가한다."""
    history_file.parent.mkdir(parents=True, exist_ok=True)
    with history_file.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _mode_delta(cur: dict[str, Any], prev: dict[str, Any]) -> dict[str, float | None]:
    cur_p95 = float(cur.get("p95_ms", 0.0))
    prev_p95 = float(prev.get("p95_ms", 0.0))
    cur_qps = float(cur.get("queries_per_sec", 0.0))
    prev_qps = float(prev.get("queries_per_sec", 0.0))
    p95_diff = round(cur_p95 - prev_p95, 3)
    qps_diff = round(cur_qps - prev_qps, 1)
    p95_pct = round((p95_diff / prev_p95) * 100.0, 2) if prev_p95 > 0 else None
    qps_pct = round((qps_diff / prev_qps) * 100.0, 2) if prev_qps > 0 else None
    return {
        "p95_delta_ms": p95_diff,
        "p95_delta_pct": p95_pct,
        "qps_delta": qps_diff,
        "qps_delta_pct": qps_pct,
    }


def compute_history_delta(
    current: dict[str, Any],
    previous: dict[str, Any],
) -> dict[str, Any]:
    """현재 실행과 직전 실행 간의 P95 지연시간·QPS·메모리 변화량(Δ)을 계산한다."""
    cur_peak = float(current.get("memory", {}).get("peak_mb", 0.0))
    prev_peak = float(previous.get("memory", {}).get("peak_mb", 0.0))
    return {
        "previous_timestamp": previous.get("timestamp"),
        "bm25": _mode_delta(current.get("bm25", {}), previous.get("bm25", {})),
        "hybrid_rrf": _mode_delta(current.get("hybrid_rrf", {}), previous.get("hybrid_rrf", {})),
        "peak_mb_delta": round(cur_peak - prev_peak, 2),
    }


def _fmt_signed(val: float, digits: int) -> str:
    return f"{val:+.{digits}f}"


def _fmt_pct(pct: float | None) -> str:
    return f" ({pct:+.1f}%)" if pct is not None else ""


def format_history_delta(delta: dict[str, Any] | None) -> str:
    """직전 실행 대비 P95 Δ · QPS Δ 요약 문자열을 포맷한다."""
    if delta is None:
        return "History: baseline recorded (no previous run to compare)."
    prev_ts = delta.get("previous_timestamp") or "unknown"
    rrf = delta["hybrid_rrf"]
    bm25 = delta["bm25"]
    lines = [
        f"### Delta vs Previous Run ({prev_ts})",
        (
            f"- Hybrid RRF: P95 Δ {_fmt_signed(rrf['p95_delta_ms'], 3)} ms{_fmt_pct(rrf['p95_delta_pct'])}, "
            f"QPS Δ {_fmt_signed(rrf['qps_delta'], 1)} queries/s{_fmt_pct(rrf['qps_delta_pct'])}"
        ),
        (
            f"- BM25: P95 Δ {_fmt_signed(bm25['p95_delta_ms'], 3)} ms{_fmt_pct(bm25['p95_delta_pct'])}, "
            f"QPS Δ {_fmt_signed(bm25['qps_delta'], 1)} queries/s{_fmt_pct(bm25['qps_delta_pct'])}"
        ),
        f"- Peak Memory Δ: {_fmt_signed(delta['peak_mb_delta'], 2)} MiB",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DoXA 대규모 코퍼스 오프라인 스트레스 벤치마크")
    parser.add_argument("--docs", type=int, default=1000, help="합성 문서 수 (기본 1000)")
    parser.add_argument("--queries", type=int, default=50, help="벤치마크 질의 수 (기본 50)")
    parser.add_argument("--top-k", type=int, default=5, help="Top-K 반환 건수 (기본 5)")
    parser.add_argument("--chunk-size", type=int, default=500, help="청크 크기(문자, 기본 500)")
    parser.add_argument("--chunk-overlap", type=int, default=100, help="청크 중첩(문자, 기본 100)")
    parser.add_argument("--dup-ratio", type=float, default=0.05, help="중복 문서 비율 (기본 0.05)")
    parser.add_argument("--seed", type=int, default=42, help="결정론적 난수 시드 (기본 42)")
    parser.add_argument("--json-out", type=Path, default=None, help="JSON 리포트 저장 경로")
    parser.add_argument(
        "--history-file",
        type=Path,
        default=None,
        help="JSONL 벤치마크 이력 파일 경로(이전 실행 대비 P95 Δ / QPS Δ 출력)",
    )
    args = parser.parse_args(argv)

    report = run_scale_benchmark(
        num_docs=args.docs,
        num_queries=args.queries,
        top_k=args.top_k,
        chunk_size=args.chunk_size,
        chunk_overlap=args.chunk_overlap,
        dup_ratio=args.dup_ratio,
        seed=args.seed,
    )
    print(format_summary_table(report))

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    if args.history_file is not None:
        previous_entries = load_history(args.history_file)
        previous = previous_entries[-1] if previous_entries else None
        entry = build_history_entry(report)
        append_history(args.history_file, entry)
        delta = compute_history_delta(entry, previous) if previous is not None else None
        print(format_history_delta(delta))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
