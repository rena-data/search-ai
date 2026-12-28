"""DoXA Streamlit UI 순수 헬퍼 함수 모음.

Streamlit 런타임 없이 단위 테스트가 가능하도록 HTML 렌더링(안전한 이스케이프),
인용 카드 조립, 부서/ACL 배지·필터, 4-Way 검색 벤치마크 로더/요약을 분리한다.
"""

from __future__ import annotations

import copy
import html
import json
import re
from pathlib import Path
from typing import Any

ALL_DEPARTMENTS = "전체"
UNASSIGNED_DEPARTMENT = "미지정"
ALL_FORMATS = "전체"
UNKNOWN_FORMAT = "기타"

# CI에서 측정한 4-Way 검색 벤치마크 기준선 (eval_report.json 부재 시 폴백)
BASELINE_BENCHMARK_RESULTS: dict[str, dict[str, Any]] = {
    "bm25": {
        "recall@1": 0.9615,
        "recall@3": 0.9615,
        "recall@5": 0.9615,
        "mrr@5": 0.9808,
        "ndcg@5": 0.9749,
        "latency": {"p50": 11.2, "p95": 17.9, "mean": 12.1},
    },
    "dense": {
        "recall@1": 0.9231,
        "recall@3": 0.9615,
        "recall@5": 0.9615,
        "mrr@5": 0.9615,
        "ndcg@5": 0.9615,
        "latency": {"p50": 48.5, "p95": 67.8, "mean": 51.0},
    },
    "hybrid_rrf": {
        "recall@1": 0.9615,
        "recall@3": 0.9808,
        "recall@5": 1.0000,
        "mrr@5": 0.9808,
        "ndcg@5": 0.9854,
        "latency": {"p50": 54.3, "p95": 72.8, "mean": 57.2},
    },
    "hybrid_rrf_rerank": {
        "recall@1": 0.9615,
        "recall@3": 1.0000,
        "recall@5": 1.0000,
        "mrr@5": 0.9744,
        "ndcg@5": 0.9812,
        "latency": {"p50": 782.0, "p95": 977.4, "mean": 815.6},
    },
}

_MODE_LABELS: dict[str, str] = {
    "bm25": "BM25 (키워드)",
    "dense": "Dense (벡터 kNN)",
    "hybrid_rrf": "Hybrid (RRF)",
    "hybrid_rrf_rerank": "Hybrid + Rerank",
}


def highlight_terms_html(text: str, query: str | None) -> str:
    """텍스트를 HTML 이스케이프한 뒤 검색어 토큰을 단일 패스로 <mark> 강조한다.

    HTML 이스케이프를 먼저 수행하고 단일 정규식으로 치환하므로 XSS와
    `<mark>` 태그 내부 중첩 치환을 모두 방지한다.
    """
    escaped = html.escape(text or "")
    if not query or not query.strip():
        return escaped
    terms = sorted(
        {t for t in re.split(r"\s+", query.strip()) if t},
        key=len,
        reverse=True,
    )
    if not terms:
        return escaped
    pattern = re.compile(
        "(" + "|".join(re.escape(html.escape(t)) for t in terms) + ")",
        flags=re.IGNORECASE,
    )
    return pattern.sub(r"<mark>\1</mark>", escaped)


def text_block_html(text: str, query: str | None) -> str:
    """본문을 원문 그대로(마크다운 미해석) 보여주는 HTML 블록. 검색어는 <mark> 강조."""
    body = highlight_terms_html(text, query)
    return (
        '<div class="doxa-snippet-body" style="white-space:pre-wrap; word-break:break-word; '
        f'font-size:13.5px; line-height:1.65; color:#334155">{body}</div>'
    )


def snippet(text: str, query: str | None, width: int = 200) -> str:
    """키워드가 처음 나오는 줄부터 일부만 발췌한다. 매칭 없으면 앞부분."""
    raw = text or ""
    terms = [t.lower() for t in re.split(r"\s+", (query or "").strip()) if t]
    lines = [ln for ln in raw.splitlines() if ln.strip()]
    hit = next((i for i, ln in enumerate(lines) if any(t in ln.lower() for t in terms)), -1)
    if hit == -1:
        return raw[:width] + ("…" if len(raw) > width else "")
    out: list[str] = []
    total = 0
    for ln in lines[hit:]:
        out.append(ln)
        total += len(ln)
        if total >= width:
            break
    tail = "…" if (hit + len(out) < len(lines) or total >= width) else ""
    return "\n".join(out) + tail


def format_score(score: float | None) -> str:
    """관련도 점수를 소수점 3자리 문자열로 포맷한다."""
    return f"{score:.3f}" if isinstance(score, (int, float)) else "-"


def render_acl_badges_html(
    department: str | None,
    access_roles: list[str] | None,
) -> str:
    """검색 결과 카드용 부서(department) 및 접근 권한(access_roles) pill 배지 HTML."""
    dept = (department or "").strip()
    dept_html = (
        f'<span class="doxa-badge dept">🏢 {html.escape(dept)}</span>'
        if dept
        else f'<span class="doxa-badge dept muted">🏢 {UNASSIGNED_DEPARTMENT}</span>'
    )
    roles = [str(r).strip() for r in (access_roles or []) if str(r).strip()]
    if not roles:
        roles = ["public"]
    role_pills = "".join(
        f'<span class="doxa-badge role{" public" if r == "public" else ""}">'
        f'{"🔓" if r == "public" else "🔐"} {html.escape(r)}</span>'
        for r in roles
    )
    return f'<div class="doxa-badges">{dept_html}{role_pills}</div>'


def extract_departments(hits: list[dict[str, Any]]) -> list[str]:
    """검색 결과 목록에서 부서 필터 선택지 목록을 생성한다."""
    depts = sorted({(h.get("department") or "").strip() for h in hits if (h.get("department") or "").strip()})
    has_unassigned = any(not (h.get("department") or "").strip() for h in hits)
    options = [ALL_DEPARTMENTS, *depts]
    if has_unassigned and depts:
        options.append(UNASSIGNED_DEPARTMENT)
    elif has_unassigned and hits:
        options.append(UNASSIGNED_DEPARTMENT)
    return options


def filter_hits_by_department(
    hits: list[dict[str, Any]],
    department: str | None,
) -> list[dict[str, Any]]:
    """선택한 부서로 검색 결과를 필터링한다."""
    if not department or department == ALL_DEPARTMENTS:
        return list(hits)
    if department == UNASSIGNED_DEPARTMENT:
        return [h for h in hits if not (h.get("department") or "").strip()]
    target = department.strip()
    return [h for h in hits if (h.get("department") or "").strip() == target]


def file_extension(filename: str | None) -> str:
    """파일명에서 소문자 확장자를 추출한다. 확장자가 없으면 ``기타``."""
    raw = (filename or "").strip()
    base = raw.rsplit("/", 1)[-1]
    if "." not in base:
        return UNKNOWN_FORMAT
    ext = base.rsplit(".", 1)[-1].strip().lower()
    return ext or UNKNOWN_FORMAT


def extract_formats(hits: list[dict[str, Any]]) -> list[str]:
    """검색 결과 목록에서 파일 형식 필터 선택지 목록을 생성한다."""
    exts = sorted({file_extension(h.get("filename")) for h in hits if h.get("filename")})
    return [ALL_FORMATS, *exts]


def filter_hits_by_format(
    hits: list[dict[str, Any]],
    file_format: str | None,
) -> list[dict[str, Any]]:
    """선택한 파일 형식으로 검색 결과를 필터링한다."""
    if not file_format or file_format == ALL_FORMATS:
        return list(hits)
    target = file_format.strip().lower()
    return [h for h in hits if file_extension(h.get("filename")) == target]


def filter_hits(
    hits: list[dict[str, Any]],
    *,
    department: str | None = None,
    file_format: str | None = None,
) -> list[dict[str, Any]]:
    """부서(department)와 파일 형식(file_format)을 동시에 적용해 검색 결과를 필터링한다."""
    out = filter_hits_by_department(hits, department)
    return filter_hits_by_format(out, file_format)


def render_filter_chip_bar_html(
    *,
    active_department: str = ALL_DEPARTMENTS,
    active_format: str = ALL_FORMATS,
    filtered_count: int = 0,
    total_count: int = 0,
) -> str:
    """검색 화면의 활성 필터 상태(파일 형식 + 부서 + 결과 수)를 컴팩트 칩 바로 렌더링한다."""
    dept_active = bool(active_department and active_department != ALL_DEPARTMENTS)
    fmt_active = bool(active_format and active_format != ALL_FORMATS)
    dept_cls = " active" if dept_active else ""
    fmt_cls = " active" if fmt_active else ""
    fmt_label = (
        f".{active_format.upper()}"
        if fmt_active and active_format != UNKNOWN_FORMAT
        else active_format
    )
    chips = [
        f'<span class="doxa-fchip{fmt_cls}">🗂️ 형식: {html.escape(fmt_label)}</span>',
        f'<span class="doxa-fchip{dept_cls}">🏢 부서: {html.escape(active_department or ALL_DEPARTMENTS)}</span>',
        f'<span class="doxa-fchip count">📋 {filtered_count} / {total_count}건</span>',
    ]
    return f'<div class="doxa-filter-bar">{"".join(chips)}</div>'


def linkify_citations_html(
    escaped_text: str,
    msg_id: int,
    valid_indices: set[int] | None = None,
) -> str:
    """이미 HTML 이스케이프된 답변 본문의 [N] 표기를 클릭 가능한 인용 점프 링크 배지로 변환한다."""
    def _repl(mt: re.Match[str]) -> str:
        num = int(mt.group(1))
        if valid_indices is not None and num not in valid_indices:
            return mt.group(0)
        return (
            f'<a class="kk-cite kk-cite-link" href="#cite-{msg_id}-{num}" '
            f'data-cite-target="cite-{msg_id}-{num}" '
            f'data-verify-target="verify-{msg_id}-{num}" '
            f'title="근거 [{num}]로 이동" aria-label="근거 {num}로 이동">{num}</a>'
        )

    return re.sub(r"\[(\d+)\]", _repl, escaped_text)


_CONNECTOR_LABELS: dict[str, str] = {
    "notion_export": "Notion Export",
    "slack_export": "Slack Export",
    "local_folder": "Local Workspace",
}


def infer_connector_source(
    filename: str | None,
    entry: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """문서 메타데이터 또는 경로 접두사에서 커넥터 출처(유형 라벨, 워크스페이스/채널)를 추론한다."""
    info = entry or {}
    explicit_type = str(info.get("connector_type") or "").strip().lower()
    explicit_source = str(info.get("source_name") or "").strip()
    if explicit_type:
        label = _CONNECTOR_LABELS.get(explicit_type, explicit_type)
        return label, explicit_source or "connected"

    raw = str(filename or "").strip().replace("\\", "/")
    parts = [p for p in raw.split("/") if p]
    if parts:
        head = parts[0].lower()
        if head == "notion":
            return "Notion Export", parts[1] if len(parts) > 1 else "workspace"
        if head == "slack":
            if len(parts) >= 4:
                ws, ch = parts[1], parts[2]
                ch_label = ch if ch.startswith("#") else f"#{ch}"
                return "Slack Export", f"{ws} · {ch_label}"
            ch = parts[1] if len(parts) > 1 else "channel"
            return "Slack Export", ch if ch.startswith("#") else f"#{ch}"
        if head == "local":
            return "Local Workspace", parts[1] if len(parts) > 1 else "folder"
    return "Direct Upload", (parts[0] if len(parts) > 1 else "uploaded")


def find_matched_terms(text: str, query: str | None) -> list[str]:
    """질문 토큰 중 원문 발췌에 실제로 매칭된 검색어 목록을 반환한다."""
    if not text or not query or not query.strip():
        return []
    lower_text = text.lower()
    seen: set[str] = set()
    matched: list[str] = []
    for raw_tok in re.split(r"\s+", query.strip()):
        tok = raw_tok.strip()
        if not tok:
            continue
        low = tok.lower()
        if low in seen:
            continue
        if low in lower_text:
            seen.add(low)
            matched.append(tok)
    return matched


def render_citation_verification_panel_html(
    entry: dict[str, Any],
    *,
    index: int,
    query: str | None = None,
    msg_id: int = 0,
    active: bool = True,
) -> str:
    """선택한 인용 `[N]`의 원문 근거 하이라이트 검증 패널 HTML을 생성한다.

    매칭된 질문 키워드 하이라이트(`<mark>`), 문서 ACL/부서 배지, 커넥터 출처 정보를 함께 표시한다.
    """
    filename = str(entry.get("filename") or "unknown")
    fname_esc = html.escape(filename)
    score_str = format_score(entry.get("score"))
    raw_text = str(entry.get("text") or entry.get("snippet") or "")
    excerpt = snippet(raw_text, query, width=320)
    highlighted_excerpt = highlight_terms_html(excerpt, query)
    acl_html = render_acl_badges_html(entry.get("department"), entry.get("access_roles"))
    conn_label, conn_source = infer_connector_source(filename, entry)
    conn_html = (
        f'<span class="kk-verify-conn">🔌 {html.escape(conn_label)} · '
        f"{html.escape(conn_source)}</span>"
    )
    matched_terms = find_matched_terms(excerpt, query)
    if matched_terms:
        term_chips = "".join(
            f'<span class="kk-verify-term">{html.escape(t)}</span>' for t in matched_terms[:8]
        )
        terms_html = f'<div class="kk-verify-terms">🎯 매칭 키워드: {term_chips}</div>'
    else:
        terms_html = ""

    active_cls = " active" if active else ""
    return (
        f'<section id="verify-{msg_id}-{index}" class="kk-verify-panel{active_cls}" '
        f'data-verify-group="verify-group-{msg_id}" data-verify-idx="{index}">'
        f'<div class="kk-verify-head">'
        f'<span class="kk-verify-title">🔍 원문 근거 하이라이트 검증 패널</span>'
        f'<span class="kk-cite kk-cite-num">{index}</span>'
        f'<span class="kk-score">score {score_str}</span>'
        f"</div>"
        f'<div class="kk-verify-file">📄 {fname_esc}</div>'
        f'<div class="kk-verify-meta">{conn_html}{acl_html}</div>'
        f"{terms_html}"
        f'<div class="kk-verify-excerpt">{highlighted_excerpt}</div>'
        f"</section>"
    )


def render_citation_inspector_html(
    sources: list[dict[str, Any]] | None,
    citations: list[dict[str, Any]] | None,
    query: str | None = None,
    msg_id: int = 0,
) -> str:
    """RAG 답변 하단의 클릭·확장 가능한 인용 근거 카드 목록 HTML을 생성한다.

    각 카드에는 `[N] filename`, 관련도 점수(`score`), 부서/권한 메타데이터,
    그리고 질문 키워드가 `<mark>`로 강조된 청크 발췌문이 안전하게 이스케이프되어 표시된다.
    """
    src_list = list(sources or [])
    cite_list = [c for c in (citations or []) if isinstance(c, dict) and "index" in c]
    cited_map: dict[int, dict[str, Any]] = {int(c["index"]): c for c in cite_list}

    entries: list[tuple[int, dict[str, Any], bool]] = []
    seen_indices: set[int] = set()
    for idx, s in enumerate(src_list, start=1):
        seen_indices.add(idx)
        c_info = cited_map.get(idx)
        merged = {
            "filename": s.get("filename") or (c_info.get("filename") if c_info else "unknown"),
            "text": s.get("text") or (c_info.get("snippet") if c_info else ""),
            "score": s.get("score") if s.get("score") is not None else (c_info.get("score") if c_info else None),
            "department": s.get("department"),
            "access_roles": s.get("access_roles"),
            "connector_type": s.get("connector_type"),
            "source_name": s.get("source_name"),
        }
        entries.append((idx, merged, idx in cited_map))

    # sources에 없지만 citations에만 존재하는 항목도 누락 없이 표시
    for c in cite_list:
        idx = int(c["index"])
        if idx not in seen_indices:
            entries.append(
                (
                    idx,
                    {
                        "filename": c.get("filename", "unknown"),
                        "text": c.get("snippet", ""),
                        "score": c.get("score"),
                        "department": c.get("department"),
                        "access_roles": c.get("access_roles"),
                    },
                    True,
                )
            )

    if not entries:
        return ""

    cited_count = sum(1 for _, _, is_cited in entries if is_cited)
    default_verify_idx = next((idx for idx, _, is_cited in entries if is_cited), entries[0][0])
    jump_chips: list[str] = []
    cards: list[str] = []
    verify_panels: list[str] = []
    for idx, entry, is_cited in entries:
        fname = html.escape(str(entry["filename"]))
        short_fn = html.escape(str(entry["filename"]).rsplit("/", 1)[-1])
        score_str = format_score(entry.get("score"))
        snip_raw = snippet(str(entry.get("text") or ""), query, width=220)
        snip_html = highlight_terms_html(snip_raw, query)
        cited_cls = " cited" if is_cited else ""
        open_attr = " open" if is_cited else ""
        cited_tag = '<span class="kk-cited-tag">인용됨</span>' if is_cited else ""
        jump_chips.append(
            f'<a class="kk-cite kk-cite-chip{cited_cls}" href="#cite-{msg_id}-{idx}" '
            f'data-cite-target="cite-{msg_id}-{idx}" '
            f'data-verify-target="verify-{msg_id}-{idx}" title="{fname}">'
            f'<span class="kk-cite-num">{idx}</span>'
            f'<span class="kk-cite-chip-fn">{short_fn}</span></a>'
        )
        verify_panels.append(
            render_citation_verification_panel_html(
                entry,
                index=idx,
                query=query,
                msg_id=msg_id,
                active=(idx == default_verify_idx),
            )
        )
        meta_parts: list[str] = []
        if entry.get("department"):
            meta_parts.append(f"🏢 {html.escape(str(entry['department']))}")
        if entry.get("access_roles"):
            roles_txt = ", ".join(html.escape(str(r)) for r in entry["access_roles"])
            meta_parts.append(f"🔐 {roles_txt}")
        meta_html = f'<div class="kk-cite-meta">{" · ".join(meta_parts)}</div>' if meta_parts else ""
        cards.append(
            f'<details id="cite-{msg_id}-{idx}" class="kk-cite-card{cited_cls}"{open_attr}>'
            f"<summary>"
            f'<span class="kk-cite kk-cite-num">{idx}</span> '
            f'<span class="kk-cite-fn">{fname}</span>'
            f'<span class="kk-score">score {score_str}</span>'
            f"{cited_tag}"
            f"</summary>"
            f'<div class="kk-cite-body">{meta_html}<div class="kk-cite-snip">{snip_html}</div></div>'
            f"</details>"
        )

    outer_open = " open" if cited_count > 0 else ""
    summary_tail = f" (인용 {cited_count}건)" if cited_count > 0 else ""
    jumpbar_html = f'<div class="kk-cite-jumpbar">{"".join(jump_chips)}</div>'
    verify_wrap_html = (
        f'<div class="kk-verify-wrap" id="verify-group-{msg_id}">{"".join(verify_panels)}</div>'
    )
    return (
        f"{jumpbar_html}"
        f"{verify_wrap_html}"
        f'<details class="kk-src"{outer_open}>'
        f"<summary>📎 근거 {len(entries)}건{summary_tail}</summary>"
        f'<div class="kk-cite-list">{"".join(cards)}</div>'
        f"</details>"
    )


def load_benchmark_report(
    search_paths: list[Path] | None = None,
) -> tuple[dict[str, dict[str, Any]], str]:
    """eval_report.json을 로드한다. 파일이 없거나 손상된 경우 CI 기준선으로 폴백한다."""
    if search_paths is None:
        root = Path(__file__).resolve().parents[1]
        candidates = [
            Path("eval_report.json"),
            root / "eval_report.json",
            root / "eval" / "eval_report.json",
            root / "eval" / "report.json",
        ]
    else:
        candidates = list(search_paths)

    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and data and all(
            isinstance(v, dict) and "latency" in v for v in data.values()
        ):
            return data, str(path)

    return copy.deepcopy(BASELINE_BENCHMARK_RESULTS), "CI baseline"


def benchmark_rows(results: dict[str, dict[str, Any]], top_k: int = 5) -> list[dict[str, Any]]:
    """벤치마크 결과 dict를 표/차트용 행 리스트로 변환한다."""
    rows: list[dict[str, Any]] = []
    for mode, summary in results.items():
        lat = summary.get("latency") or {}
        rows.append(
            {
                "mode": mode,
                "label": _MODE_LABELS.get(mode, mode),
                "recall@1": round(float(summary.get("recall@1", 0.0)), 4),
                "recall@3": round(float(summary.get("recall@3", 0.0)), 4),
                f"recall@{top_k}": round(float(summary.get(f"recall@{top_k}", 0.0)), 4),
                f"mrr@{top_k}": round(float(summary.get(f"mrr@{top_k}", 0.0)), 4),
                f"ndcg@{top_k}": round(float(summary.get(f"ndcg@{top_k}", 0.0)), 4),
                "p50_ms": round(float(lat.get("p50", 0.0)), 1),
                "p95_ms": round(float(lat.get("p95", 0.0)), 1),
            }
        )
    return rows


def summarize_benchmark_tradeoff(
    results: dict[str, dict[str, Any]],
    top_k: int = 5,
) -> dict[str, Any]:
    """4-Way 벤치마크의 지연(Latency) vs 재현율(Recall/MRR) 핵심 요약을 계산한다."""
    rows = benchmark_rows(results, top_k=top_k)
    if not rows:
        return {
            "best_mrr_mode": "-",
            "best_mrr": 0.0,
            "best_recall3_mode": "-",
            "best_recall3": 0.0,
            "fastest_mode": "-",
            "fastest_p95_ms": 0.0,
            "summary_text": "벤치마크 데이터가 없습니다.",
        }

    mrr_key = f"mrr@{top_k}"
    best_mrr_row = max(rows, key=lambda r: (r[mrr_key], -r["p95_ms"]))
    best_rec3_row = max(rows, key=lambda r: (r["recall@3"], r[mrr_key], -r["p95_ms"]))
    fastest_row = min(rows, key=lambda r: r["p95_ms"])

    summary_text = (
        f"최고 MRR@{top_k}는 `{best_mrr_row['mode']}` ({best_mrr_row[mrr_key]:.4f}, P95 {best_mrr_row['p95_ms']:.1f}ms), "
        f"최고 Recall@3는 `{best_rec3_row['mode']}` ({best_rec3_row['recall@3']:.4f}, P95 {best_rec3_row['p95_ms']:.1f}ms), "
        f"최저 지연은 `{fastest_row['mode']}` (P95 {fastest_row['p95_ms']:.1f}ms)입니다."
    )
    return {
        "best_mrr_mode": best_mrr_row["mode"],
        "best_mrr": best_mrr_row[mrr_key],
        "best_recall3_mode": best_rec3_row["mode"],
        "best_recall3": best_rec3_row["recall@3"],
        "fastest_mode": fastest_row["mode"],
        "fastest_p95_ms": fastest_row["p95_ms"],
        "summary_text": summary_text,
    }
