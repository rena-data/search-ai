"""DoXA Streamlit UI — FastAPI 백엔드를 호출하는 사용자 화면.

- 왼쪽 사이드바: 텍스트 클릭형 메뉴(업로드 / 검색 / 문서)
- 우측 하단 🤖 버튼 → 카카오톡식 챗봇 창(내 메시지 즉시 표시 후 백그라운드로 답 생성)
- 챗봇 말풍선은 색을 직접 지정해 다크/라이트 어느 테마에서도 잘 보인다.

실행:  API(uvicorn) + ES/Ollama가 켜진 상태에서
       streamlit run ui/streamlit_app.py
"""

from __future__ import annotations

import hmac
import html
import json
import os
import unicodedata
from collections import Counter
from datetime import datetime
from urllib.parse import quote

import altair as alt
import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

from doxa.eval_history import (
    LATENCY_SLA_MS,
    compute_regression_deltas,
    eval_history_changelog_rows,
    load_eval_history,
)

try:
    from ui.helpers import (
        ALL_DEPARTMENTS,
        ALL_FORMATS,
        UNKNOWN_FORMAT,
        benchmark_rows,
        extract_departments,
        extract_formats,
        filter_hits,
        format_score,
        linkify_citations_html,
        load_benchmark_report,
        render_acl_badges_html,
        render_citation_inspector_html,
        render_filter_chip_bar_html,
        snippet,
        summarize_benchmark_tradeoff,
        text_block_html,
    )
except ImportError:
    from helpers import (  # type: ignore[no-redef]
        ALL_DEPARTMENTS,
        ALL_FORMATS,
        UNKNOWN_FORMAT,
        benchmark_rows,
        extract_departments,
        extract_formats,
        filter_hits,
        format_score,
        linkify_citations_html,
        load_benchmark_report,
        render_acl_badges_html,
        render_citation_inspector_html,
        render_filter_chip_bar_html,
        snippet,
        summarize_benchmark_tradeoff,
        text_block_html,
    )

st.set_page_config(page_title="DoXA 검색", page_icon="🔎", layout="wide")


API = os.getenv("DOXA_API_URL", "http://localhost:8000")

# Enterprise Knowledge Search — 단일 코발트 블루 토널 차트 팔레트
_BLUE_BENCH_RANGE = ["#94A3B8", "#60A5FA", "#2563EB", "#1E3A8A"]
_BLUE_DONUT_RANGE = ["#1E3A8A", "#2563EB", "#3B82F6", "#60A5FA", "#93C5FD", "#BFDBFE", "#CBD5E1"]

_GLOBAL_STYLE = """
<style>
@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css');
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600;700&display=swap');

:root {
    --doxa-canvas: #F6F8FC;
    --doxa-bg: #FFFFFF;
    --doxa-surface: #F8FAFC;
    --doxa-surface-2: #F1F5F9;
    --doxa-surface-hover: #EEF2F7;
    --doxa-ink: #0F172A;
    --doxa-ink-2: #334155;
    --doxa-muted: #64748B;
    --doxa-border: #E2E8F0;
    --doxa-border-strong: #CBD5E1;
    --doxa-accent: #2563EB;
    --doxa-accent-hover: #1D4ED8;
    --doxa-accent-deep: #1E40AF;
    --doxa-accent-soft: #EFF6FF;
    --doxa-accent-border: #BFDBFE;
    --doxa-shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.04), 0 1px 3px rgba(15, 23, 42, 0.03);
    --doxa-shadow-md: 0 2px 6px rgba(15, 23, 42, 0.04), 0 10px 24px rgba(15, 23, 42, 0.05);
    --doxa-shadow-lg: 0 8px 24px rgba(15, 23, 42, 0.08), 0 20px 48px rgba(15, 23, 42, 0.08);
    --doxa-font-sans: 'Pretendard Variable', 'Pretendard', 'Inter', -apple-system, BlinkMacSystemFont, 'Malgun Gothic', sans-serif;
    --doxa-font-mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

/* Streamlit 상단 기본 크롬(Deploy 버튼·장식 바) 숨김 */
header[data-testid="stHeader"] {
    background: transparent !important;
}
.stDeployButton,
[data-testid="stAppDeployButton"],
div[data-testid="stDecoration"] {
    display: none !important;
}

/* 기본 캔버스 & 타이포그래피 (Fancy Enterprise Knowledge Search) */
html, body, .stApp {
    background-color: var(--doxa-canvas) !important;
    background-image:
        radial-gradient(ellipse 80% 42% at 50% -12%, rgba(37, 99, 235, 0.085) 0%, rgba(37, 99, 235, 0.025) 48%, transparent 72%);
    background-attachment: fixed;
    color: var(--doxa-ink);
    font-family: var(--doxa-font-sans);
    -webkit-font-smoothing: antialiased;
    -moz-osx-font-smoothing: grayscale;
}
.stApp .block-container {
    padding-top: 2.1rem;
    padding-bottom: 3.5rem;
    max-width: 1220px;
}
.stApp h1 {
    color: var(--doxa-ink);
    font-family: var(--doxa-font-sans);
    font-weight: 800;
    letter-spacing: -0.03em;
    font-size: 1.85rem;
    line-height: 1.25;
}
.stApp h2, .stApp h3 {
    color: var(--doxa-ink);
    font-family: var(--doxa-font-sans);
    font-weight: 700;
    letter-spacing: -0.02em;
}
.stApp p, .stApp li { color: var(--doxa-ink-2); }
.stApp code {
    font-family: var(--doxa-font-mono);
    font-size: 0.84em;
    background: var(--doxa-accent-soft);
    color: var(--doxa-accent-deep);
    padding: 0.12em 0.42em;
    border-radius: 6px;
    border: 1px solid rgba(191, 219, 254, 0.7);
}
.stApp [data-testid="stCaptionContainer"] { color: var(--doxa-muted); }
.stApp hr { border-color: var(--doxa-border); }

/* 검색어 하이라이트 (<mark>) — 코발트 틴트 */
mark, .doxa-snippet-body mark {
    background: linear-gradient(180deg, rgba(219, 234, 254, 0.85) 0%, rgba(191, 219, 254, 0.95) 100%);
    color: #0F172A;
    padding: 1px 4px;
    border-radius: 4px;
    font-weight: 600;
    box-shadow: inset 0 -1px 0 rgba(37, 99, 235, 0.25);
}

/* 기본 버튼 (Cobalt Blue Gradient Primary + Crisp Elevated Secondary) */
.stApp button[kind="primary"],
.stApp [data-testid="stFormSubmitButton"] button[kind="primary"],
.stApp [data-testid="stFormSubmitButton"] button[kind="primaryFormSubmit"] {
    background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%) !important;
    color: #FFFFFF !important;
    border: 1px solid rgba(29, 78, 216, 0.85) !important;
    border-radius: 10px !important;
    font-weight: 600 !important;
    letter-spacing: -0.01em;
    box-shadow: 0 1px 2px rgba(29, 78, 216, 0.22), 0 4px 12px rgba(37, 99, 235, 0.20) !important;
    transition: transform .15s ease, box-shadow .15s ease, filter .15s ease !important;
}
.stApp button[kind="primary"] *,
.stApp [data-testid="stFormSubmitButton"] button[kind="primary"] *,
.stApp [data-testid="stFormSubmitButton"] button[kind="primaryFormSubmit"] * {
    color: #FFFFFF !important;
}
.stApp button[kind="primary"]:hover,
.stApp [data-testid="stFormSubmitButton"] button[kind="primary"]:hover {
    background: linear-gradient(135deg, #1D4ED8 0%, #1E40AF 100%) !important;
    border-color: #1E40AF !important;
    box-shadow: 0 2px 4px rgba(29, 78, 216, 0.28), 0 8px 20px rgba(37, 99, 235, 0.28) !important;
    transform: translateY(-1px);
}
.stApp button[kind="primary"]:active,
.stApp [data-testid="stFormSubmitButton"] button[kind="primary"]:active {
    transform: translateY(0);
}
.stApp button[kind="secondary"] {
    background-color: var(--doxa-bg) !important;
    color: var(--doxa-ink-2) !important;
    border: 1px solid var(--doxa-border) !important;
    border-radius: 10px !important;
    font-weight: 500 !important;
    box-shadow: var(--doxa-shadow-sm);
    transition: background-color .15s ease, border-color .15s ease, color .15s ease, box-shadow .15s ease !important;
}
.stApp button[kind="secondary"]:hover {
    background-color: var(--doxa-surface) !important;
    border-color: var(--doxa-border-strong) !important;
    color: var(--doxa-ink) !important;
    box-shadow: 0 2px 6px rgba(15, 23, 42, 0.06);
}

/* 입력 필드, 셀렉트, 업로더, 익스팬더, 카드 컨테이너 (OS 다크모드에서도 라이트 고대비 보장) */
.stApp [data-testid="stTextInput"] label,
.stApp [data-testid="stTextInput"] label p,
.stApp [data-testid="stSelectbox"] label,
.stApp [data-testid="stSelectbox"] label p,
.stApp [data-testid="stForm"] label,
.stApp [data-testid="stForm"] label p {
    color: var(--doxa-ink-2) !important;
    font-weight: 600 !important;
    font-size: 0.84rem !important;
}
.stApp [data-testid="stTextInput"] div[data-baseweb="input"],
.stApp [data-testid="stTextInput"] div[data-baseweb="base-input"],
.stApp [data-testid="stSelectbox"] div[data-baseweb="select"] > div {
    background-color: #FFFFFF !important;
    border: 1px solid var(--doxa-border-strong) !important;
    border-radius: 10px !important;
    box-shadow: inset 0 1px 2px rgba(15, 23, 42, 0.02);
    transition: border-color .15s ease, box-shadow .15s ease;
}
.stApp [data-testid="stTextInput"] input {
    background-color: #FFFFFF !important;
    color: var(--doxa-ink) !important;
    -webkit-text-fill-color: var(--doxa-ink) !important;
    caret-color: var(--doxa-accent) !important;
    border: none !important;
    font-family: var(--doxa-font-sans) !important;
}
.stApp [data-testid="stTextInput"] input::placeholder {
    color: #94A3B8 !important;
    -webkit-text-fill-color: #94A3B8 !important;
}
.stApp [data-testid="stTextInput"] button {
    color: var(--doxa-muted) !important;
}
.stApp [data-testid="stTextInput"] div[data-baseweb="input"]:focus-within,
.stApp [data-testid="stSelectbox"] div[data-baseweb="select"] > div:focus-within {
    border-color: var(--doxa-accent) !important;
    box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.14) !important;
}
.stApp [data-testid="stVerticalBlockBorderWrapper"] {
    border: 1px solid var(--doxa-border) !important;
    border-radius: 14px !important;
    background-color: var(--doxa-bg) !important;
    box-shadow: var(--doxa-shadow-sm);
}
.stApp [data-testid="stExpander"] {
    background-color: var(--doxa-bg) !important;
    border: 1px solid var(--doxa-border) !important;
    border-radius: 14px !important;
    box-shadow: var(--doxa-shadow-sm);
    overflow: hidden;
}
.stApp [data-testid="stExpander"] details summary {
    font-weight: 600;
    color: var(--doxa-ink);
}
.stApp [data-testid="stFileUploader"] section {
    background-color: var(--doxa-bg) !important;
    border: 1.5px dashed var(--doxa-border-strong) !important;
    border-radius: 14px !important;
}
.stApp [data-testid="stAlert"] {
    border-radius: 12px !important;
    border-width: 1px !important;
}

/* 세그먼트 필 탭 (.stTabs) */
.stApp .stTabs [data-baseweb="tab-list"],
.stApp [data-testid="stTabs"] [data-baseweb="tab-list"] {
    gap: 4px;
    background: var(--doxa-surface-2);
    border: 1px solid var(--doxa-border);
    border-radius: 12px;
    padding: 4px;
    width: fit-content;
    margin-bottom: 14px;
}
.stApp .stTabs [data-baseweb="tab-highlight"],
.stApp [data-testid="stTabs"] [data-baseweb="tab-highlight"],
.stApp .stTabs [data-baseweb="tab-border"],
.stApp [data-testid="stTabs"] [data-baseweb="tab-border"] {
    display: none !important;
}
.stApp .stTabs button[role="tab"],
.stApp [data-testid="stTabs"] button[role="tab"] {
    color: var(--doxa-muted) !important;
    font-weight: 600 !important;
    font-size: 0.88rem !important;
    border-radius: 9px !important;
    padding: 0.42rem 0.95rem !important;
    border: 1px solid transparent !important;
    background: transparent !important;
    transition: background-color .15s ease, color .15s ease, box-shadow .15s ease !important;
}
.stApp .stTabs button[role="tab"]:hover,
.stApp [data-testid="stTabs"] button[role="tab"]:hover {
    color: var(--doxa-ink) !important;
    background: rgba(255, 255, 255, 0.55) !important;
}
.stApp .stTabs button[role="tab"][aria-selected="true"],
.stApp [data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
    background: var(--doxa-bg) !important;
    color: var(--doxa-accent) !important;
    border-color: rgba(226, 232, 240, 0.9) !important;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.07), 0 1px 1px rgba(15, 23, 42, 0.04) !important;
}

/* 데이터프레임 (elevated rounded card + JetBrains Mono tabular-nums) */
.stApp [data-testid="stDataFrame"] {
    background: var(--doxa-bg);
    border: 1px solid var(--doxa-border);
    border-radius: 14px;
    overflow: hidden;
    box-shadow: var(--doxa-shadow-sm);
}
.stApp [data-testid="stDataFrame"],
.stApp [data-testid="stDataFrame"] * {
    font-variant-numeric: tabular-nums;
}

/* 사이드바: crisp #FFFFFF 표면 + 비겹침 내비게이션 + 코발트 좌측 3px 액센트 활성 필 */
section[data-testid="stSidebar"] {
    background-color: var(--doxa-bg) !important;
    border-right: 1px solid var(--doxa-border) !important;
    box-shadow: 1px 0 12px rgba(15, 23, 42, 0.025);
}
section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {
    padding-top: 1.1rem;
}
section[data-testid="stSidebar"] [data-testid="stElementContainer"] {
    flex: 0 0 auto !important;
}
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
    gap: 0.42rem;
}
section[data-testid="stSidebar"] .stButton>button {
    justify-content: flex-start !important;
    text-align: left !important;
    border-radius: 10px !important;
    padding: 0.56rem 0.85rem !important;
    font-size: 0.91rem !important;
    line-height: 1.35 !important;
    min-height: 40px !important;
    box-shadow: none !important;
    transform: none !important;
}
section[data-testid="stSidebar"] button[kind="primary"] {
    background: linear-gradient(90deg, #EFF6FF 0%, #F5F9FF 100%) !important;
    color: var(--doxa-accent-hover) !important;
    border: 1px solid var(--doxa-accent-border) !important;
    border-left: 3px solid var(--doxa-accent) !important;
    font-weight: 700 !important;
    box-shadow: 0 1px 2px rgba(37, 99, 235, 0.08) !important;
}
section[data-testid="stSidebar"] button[kind="primary"] * {
    color: var(--doxa-accent-hover) !important;
}
section[data-testid="stSidebar"] button[kind="primary"]:hover {
    background: linear-gradient(90deg, #DBEAFE 0%, #EFF6FF 100%) !important;
    border-color: #93C5FD !important;
    border-left: 3px solid var(--doxa-accent-hover) !important;
}
section[data-testid="stSidebar"] button[kind="secondary"] {
    border: 1px solid transparent !important;
    border-left: 3px solid transparent !important;
    background: transparent !important;
    color: #475569 !important;
    font-weight: 500 !important;
}
section[data-testid="stSidebar"] button[kind="secondary"]:hover {
    background: var(--doxa-surface) !important;
    color: var(--doxa-ink) !important;
}
section[data-testid="stSidebar"] .st-key-logout button {
    border: 1px solid var(--doxa-border) !important;
    border-left: 1px solid var(--doxa-border) !important;
    background: var(--doxa-bg) !important;
    justify-content: center !important;
    color: var(--doxa-muted) !important;
    font-weight: 600 !important;
    font-size: 0.84rem !important;
    min-height: 36px !important;
    box-shadow: var(--doxa-shadow-sm) !important;
}
section[data-testid="stSidebar"] .st-key-logout button:hover {
    border-color: var(--doxa-border-strong) !important;
    background: var(--doxa-surface) !important;
    color: var(--doxa-ink) !important;
}

/* 사이드바 DX 브랜드 카드 & 하단 시스템 상태 카드 */
.doxa-brand-card {
    display: flex;
    align-items: center;
    gap: 11px;
    padding: 12px 13px;
    margin-bottom: 10px;
    border-radius: 14px;
    background: linear-gradient(180deg, #FFFFFF 0%, #F8FAFC 100%);
    border: 1px solid var(--doxa-border);
    box-shadow: var(--doxa-shadow-sm);
}
.doxa-brand-monogram {
    width: 38px;
    height: 38px;
    flex: 0 0 38px;
    border-radius: 11px;
    background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 55%, #1E40AF 100%);
    color: #FFFFFF;
    font-family: var(--doxa-font-mono);
    font-size: 14px;
    font-weight: 700;
    letter-spacing: -0.04em;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 4px 12px rgba(37, 99, 235, 0.28), inset 0 1px 0 rgba(255, 255, 255, 0.25);
}
.doxa-brand-meta { min-width: 0; }
.doxa-brand-title {
    font-size: 17px;
    font-weight: 800;
    color: var(--doxa-ink);
    letter-spacing: -0.03em;
    line-height: 1.15;
    display: flex;
    align-items: center;
    gap: 6px;
}
.doxa-brand-pill {
    font-family: var(--doxa-font-mono);
    font-size: 9.5px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--doxa-accent);
    background: var(--doxa-accent-soft);
    border: 1px solid var(--doxa-accent-border);
    padding: 1px 6px;
    border-radius: 999px;
}
.doxa-brand-sub {
    font-size: 11.5px;
    color: var(--doxa-muted);
    margin-top: 2px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.doxa-nav-label {
    font-family: var(--doxa-font-mono);
    font-size: 10.5px;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #94A3B8;
    padding: 8px 6px 10px;
    margin-bottom: 4px;
    display: block;
    line-height: 1.4;
}
.doxa-sidebar-status {
    margin-top: 6px;
    margin-bottom: 8px;
    padding: 12px 13px;
    border-radius: 14px;
    background: var(--doxa-surface);
    border: 1px solid var(--doxa-border);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.8);
}
.doxa-sidebar-status-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    margin-bottom: 8px;
}
.doxa-sidebar-user {
    font-size: 13px;
    font-weight: 700;
    color: var(--doxa-ink);
    display: flex;
    align-items: center;
    gap: 6px;
}
.doxa-sidebar-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: #10B981;
    box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.16);
    flex: 0 0 auto;
}
.doxa-sidebar-roles {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    margin-bottom: 8px;
}
.doxa-sidebar-role {
    font-family: var(--doxa-font-mono);
    font-size: 10.5px;
    font-weight: 600;
    color: var(--doxa-accent-deep);
    background: var(--doxa-accent-soft);
    border: 1px solid var(--doxa-accent-border);
    border-radius: 999px;
    padding: 1px 7px;
}
.doxa-sidebar-api {
    font-family: var(--doxa-font-mono);
    font-size: 10.5px;
    color: var(--doxa-muted);
    background: var(--doxa-bg);
    border: 1px solid var(--doxa-border);
    border-radius: 8px;
    padding: 5px 8px;
    word-break: break-all;
}

/* 로그인 엔터프라이즈 SaaS 카드 */
.doxa-login-head {
    text-align: center;
    margin: 7vh auto 20px;
}
.doxa-login-mark {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 54px;
    height: 54px;
    border-radius: 16px;
    background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 55%, #1E40AF 100%);
    color: #FFFFFF;
    font-family: var(--doxa-font-mono);
    font-size: 20px;
    font-weight: 700;
    letter-spacing: -0.04em;
    margin-bottom: 14px;
    box-shadow: 0 8px 22px rgba(37, 99, 235, 0.30), inset 0 1px 0 rgba(255, 255, 255, 0.30);
}
.doxa-login-kicker {
    display: inline-block;
    font-family: var(--doxa-font-mono);
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--doxa-accent);
    background: var(--doxa-accent-soft);
    border: 1px solid var(--doxa-accent-border);
    padding: 2px 10px;
    border-radius: 999px;
    margin-bottom: 10px;
}
.doxa-login-title {
    font-size: 24px;
    font-weight: 800;
    color: var(--doxa-ink);
    letter-spacing: -0.03em;
    margin: 0;
}
.doxa-login-sub {
    font-size: 13.5px;
    color: var(--doxa-muted);
    margin: 6px 0 0;
}
.doxa-login-hint {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    margin-top: 14px;
    padding: 9px 14px;
    border-radius: 12px;
    background: var(--doxa-bg);
    border: 1px solid var(--doxa-border);
    font-size: 12px;
    color: var(--doxa-ink-2);
    box-shadow: var(--doxa-shadow-sm);
}
.doxa-login-hint code {
    font-family: var(--doxa-font-mono);
    font-weight: 600;
    color: var(--doxa-accent-deep);
    background: var(--doxa-accent-soft);
    border: 1px solid var(--doxa-accent-border);
    padding: 2px 7px;
    border-radius: 6px;
}
.doxa-login-foot {
    text-align: center;
    font-size: 12px;
    color: var(--doxa-muted);
    margin-top: 12px;
}
.st-key-login_card [data-testid="stForm"] {
    background: var(--doxa-bg);
    border: 1px solid var(--doxa-border);
    border-top: 3px solid var(--doxa-accent);
    border-radius: 16px;
    padding: 26px 26px 22px;
    box-shadow: var(--doxa-shadow-lg);
}

/* 떠 있는 AI 도우미 FAB 버튼 (Cobalt Gradient Pro) */
.st-key-chat_fab { position: fixed; bottom: 24px; right: 28px; z-index: 1001; }
.st-key-chat_fab button {
    width: 56px; height: 56px; border-radius: 50% !important; font-size: 22px;
    background: linear-gradient(135deg, #0F172A 0%, #1E293B 100%) !important; color: #FFFFFF !important;
    border: 1px solid rgba(255, 255, 255, 0.14) !important;
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.26);
    transition: background .18s ease, transform .15s ease, box-shadow .18s ease !important;
}
.st-key-chat_fab button:hover {
    background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%) !important;
    box-shadow: 0 10px 28px rgba(37, 99, 235, 0.36);
    transform: translateY(-2px);
}

/* AI 지식 어시스턴트 플로팅 패널 */
.st-key-chat_panel {
    position: fixed; bottom: 92px; right: 28px; width: 420px; z-index: 1000;
    background: var(--doxa-bg); border: 1px solid var(--doxa-border); border-radius: 16px;
    box-shadow: 0 18px 52px rgba(15, 23, 42, 0.16), 0 2px 8px rgba(15, 23, 42, 0.06);
    padding: 0; overflow: hidden;
}
.st-key-chat_panel [data-testid="stVerticalBlock"] { gap: 0; }
.st-key-chat_panel [data-testid="stForm"] {
    background: var(--doxa-surface);
    border: none;
    border-top: 1px solid var(--doxa-border);
    padding: 8px 10px 10px;
    border-radius: 0;
}
.st-key-chat_panel iframe { display: block; border: none; }

/* 대시보드 & 벤치마크 KPI 카드 (상단 코발트 액센트 스트립 + JetBrains Mono tabular-nums) */
.kpi-row { display: flex; gap: 14px; margin: 8px 0 22px; flex-wrap: wrap; }
.kpi {
    position: relative;
    flex: 1;
    min-width: 170px;
    background: var(--doxa-bg);
    border: 1px solid var(--doxa-border);
    border-radius: 14px;
    padding: 18px 20px 16px;
    box-shadow: var(--doxa-shadow-sm);
    overflow: hidden;
    transition: transform .15s ease, box-shadow .15s ease, border-color .15s ease;
}
.kpi::before {
    content: "";
    position: absolute;
    top: 0;
    left: 0;
    right: 0;
    height: 3px;
    background: linear-gradient(90deg, #2563EB 0%, #60A5FA 100%);
}
.kpi:hover {
    transform: translateY(-2px);
    border-color: var(--doxa-accent-border);
    box-shadow: var(--doxa-shadow-md);
}
.kpi .ic {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border-radius: 9px;
    background: var(--doxa-accent-soft);
    border: 1px solid rgba(191, 219, 254, 0.7);
    font-size: 15px;
}
.kpi .num {
    font-family: var(--doxa-font-mono);
    font-size: 27px;
    font-weight: 700;
    line-height: 1.18;
    margin-top: 10px;
    color: var(--doxa-ink);
    letter-spacing: -0.03em;
    font-variant-numeric: tabular-nums;
}
.kpi .lbl {
    font-size: 12.5px;
    color: var(--doxa-muted);
    font-weight: 500;
    margin-top: 4px;
}
.kpi .delta {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    margin-top: 8px;
    padding: 2px 8px;
    border-radius: 999px;
    font-family: var(--doxa-font-mono);
    font-size: 11px;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
}
.kpi .delta.pos {
    background: #ECFDF5;
    color: #047857;
    border: 1px solid #A7F3D0;
}
.kpi .delta.neg {
    background: #FEF2F2;
    color: #B91C1C;
    border: 1px solid #FECACA;
}
.kpi .delta.neutral {
    background: #F1F5F9;
    color: #475569;
    border: 1px solid #E2E8F0;
}

/* 스크롤바 */
::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-thumb {
    background: #CBD5E1; border-radius: 6px;
    border: 2px solid transparent; background-clip: content-box;
}
::-webkit-scrollbar-thumb:hover { background: #94A3B8; }
::-webkit-scrollbar-track { background: transparent; }
.st-key-doclist [data-testid="stVerticalBlock"],
.st-key-docpreview [data-testid="stVerticalBlock"] { min-height: 100%; }

/* 시스템 상태 칩 */
.doxa-status { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin: 2px 0 18px; }
.doxa-status .lbl { font-size: 12px; color: var(--doxa-muted); margin-right: 4px; font-weight: 600; }
.doxa-chip {
    display: inline-flex; align-items: center; gap: 6px; padding: 5px 12px; border-radius: 999px;
    border: 1px solid var(--doxa-border); background: var(--doxa-bg); color: var(--doxa-ink-2);
    font-size: 12px; font-weight: 600; letter-spacing: 0.01em;
    box-shadow: var(--doxa-shadow-sm);
}
.doxa-chip .d { width: 7px; height: 7px; border-radius: 50%; flex: 0 0 auto; }
.doxa-chip.ok .d { background: #10B981; box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.16); }
.doxa-chip.down { border-color: #FECACA; background: #FEF2F2; color: #B91C1C; }
.doxa-chip.down .d { background: #EF4444; animation: doxa-blink 1.2s ease-in-out infinite; }
@keyframes doxa-blink {
    0%, 100% { opacity: 1; box-shadow: 0 0 0 0 rgba(239, 68, 68, 0.45); }
    50% { opacity: 0.35; box-shadow: 0 0 0 4px rgba(239, 68, 68, 0); }
}

/* 부서 / ACL 권한 pill 배지 */
.doxa-badges { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin: 4px 0 8px; }
.doxa-badge {
    display: inline-flex; align-items: center; gap: 4px; padding: 2px 9px; border-radius: 999px;
    font-size: 11.5px; font-weight: 500; letter-spacing: 0.01em; line-height: 1.45;
    background: var(--doxa-surface); color: var(--doxa-ink-2); border: 1px solid var(--doxa-border);
}
.doxa-badge.dept { background: var(--doxa-bg); color: var(--doxa-ink); border-color: var(--doxa-border-strong); font-weight: 600; }
.doxa-badge.dept.muted { background: var(--doxa-surface); color: var(--doxa-muted); border-color: var(--doxa-border); }
.doxa-badge.role { background: var(--doxa-accent-soft); color: var(--doxa-accent-deep); border-color: var(--doxa-accent-border); }
.doxa-badge.role.public { background: var(--doxa-bg); color: var(--doxa-muted); border-color: var(--doxa-border); }

/* 컴팩트 검색 필터 칩 바 */
.doxa-filter-bar, .kk-filter-bar {
    display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin: 6px 0 16px;
    padding: 8px 12px; border-radius: 12px;
    background: var(--doxa-bg); border: 1px solid var(--doxa-border);
    box-shadow: var(--doxa-shadow-sm);
}
.doxa-fchip {
    display: inline-flex; align-items: center; gap: 4px; padding: 3px 10px; border-radius: 999px;
    font-size: 12px; font-weight: 500;
    background: var(--doxa-surface); color: var(--doxa-ink-2); border: 1px solid var(--doxa-border);
}
.doxa-fchip.active {
    background: var(--doxa-accent-soft); color: var(--doxa-accent);
    border-color: var(--doxa-accent-border); font-weight: 600;
}
.doxa-fchip.count {
    margin-left: auto;
    font-family: var(--doxa-font-mono);
    background: var(--doxa-surface-2); color: var(--doxa-ink);
    border-color: var(--doxa-border);
    font-weight: 600;
    font-variant-numeric: tabular-nums;
}

/* 검색 결과 헤더 메타 & 스코어 칩 */
.doxa-hit-head {
    display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 4px;
}
.doxa-hit-fn { font-size: 15px; font-weight: 700; color: var(--doxa-ink); letter-spacing: -0.015em; }
.doxa-hit-score {
    font-family: var(--doxa-font-mono);
    font-size: 11px; font-weight: 600; color: var(--doxa-accent-deep);
    background: var(--doxa-accent-soft); border: 1px solid var(--doxa-accent-border);
    padding: 2px 8px; border-radius: 999px; font-variant-numeric: tabular-nums;
}

@media (prefers-reduced-motion: reduce) {
    * { transition: none !important; animation: none !important; }
}
</style>
"""


def _inject_global_css() -> None:
    """Enterprise Knowledge Search 공통 스타일시트를 주입한다."""
    st.markdown(_GLOBAL_STYLE, unsafe_allow_html=True)


def _api_headers() -> dict[str, str]:
    """백엔드 API 호출용 인증 헤더(JWT Bearer 우선, 없으면 X-API-Key)."""
    token = st.session_state.get("auth_token")
    if token:
        return {"Authorization": f"Bearer {token}"}
    api_key = os.getenv("DOXA_API_KEY", "").strip()
    if api_key:
        return {"X-API-Key": api_key}
    return {}


def _require_login() -> None:
    """접근 전 로그인(아이디/비밀번호). DOXA_AUTH_ENABLED=false 면 생략."""
    if os.getenv("DOXA_AUTH_ENABLED", "true").strip().lower() in ("false", "0", "no", "off"):
        st.session_state.setdefault("auth_user", "guest")
        st.session_state.setdefault("auth_roles", ["public"])
        return
    if st.session_state.get("authed"):
        return

    _, center, _ = st.columns([1.15, 1.35, 1.15])
    with center:
        st.markdown(
            '<div class="doxa-login-head">'
            '<div class="doxa-login-mark">DX</div>'
            '<div><span class="doxa-login-kicker">Enterprise Knowledge Search</span></div>'
            '<div class="doxa-login-title">DoXA 워크스페이스 로그인</div>'
            '<div class="doxa-login-sub">하이브리드 RAG · 인용 검증 · 사내 지식 검색 포털</div>'
            "</div>",
            unsafe_allow_html=True,
        )
        with st.container(key="login_card"):
            with st.form("login_form"):
                user = st.text_input("아이디", placeholder="사내 계정 아이디를 입력하세요")
                pw = st.text_input("비밀번호", type="password", placeholder="비밀번호를 입력하세요")
                ok = st.form_submit_button("로그인", type="primary", use_container_width=True)
        st.markdown(
            '<div class="doxa-login-hint">'
            "<span>로컬 데모 계정</span>"
            "<code>admin / doxa1234</code>"
            "</div>"
            '<div class="doxa-login-foot">🔒 RBAC · JWT 기반 사내 지식 검색 접근 제어</div>',
            unsafe_allow_html=True,
        )
        if ok:
            # 1) 백엔드 /auth/token 으로 JWT + 역할 수신 시도
            try:
                tr = requests.post(
                    f"{API}/auth/token", json={"username": user, "password": pw}, timeout=5
                )
                if tr.ok:
                    tdata = tr.json()
                    st.session_state.authed = True
                    st.session_state.auth_token = tdata["access_token"]
                    st.session_state.auth_user = tdata.get("username", user)
                    st.session_state.auth_roles = tdata.get("roles", ["public"])
                    st.session_state.auth_department = tdata.get("department", "general")
                    st.rerun()
                if tr.status_code == 401 and "JWT" not in tr.text:
                    st.error("아이디 또는 비밀번호가 올바르지 않습니다.")
                    st.stop()
            except Exception:  # noqa: BLE001
                pass

            # 2) 로컬 데모 모드 폴백(DOXA_JWT_SECRET 미설정 또는 API 미실행 시)
            exp_u = os.getenv("DOXA_LOGIN_USER", "admin")
            exp_p = os.getenv("DOXA_LOGIN_PW", "doxa1234")
            # compare_digest: 타이밍 공격 방지. bytes로 비교(str은 비ASCII 입력 시 TypeError → 한글 비번 크래시)
            if hmac.compare_digest(user.encode(), exp_u.encode()) and hmac.compare_digest(
                pw.encode(), exp_p.encode()
            ):
                st.session_state.authed = True
                st.session_state.auth_user = user
                st.session_state.auth_roles = ["admin", "public"]
                st.session_state.auth_department = "all"
                st.rerun()
            st.error("아이디 또는 비밀번호가 올바르지 않습니다.")
    st.stop()


_inject_global_css()
_require_login()
# 폴더 자동색인이 기본이므로 업로드 탭은 기본 숨김. 로컬 테스트용으로 켜려면
# DOXA_UPLOAD_ENABLED=true.
UPLOAD_ENABLED = os.getenv("DOXA_UPLOAD_ENABLED", "false").strip().lower() in (
    "true", "1", "yes", "on",
)
# 문서 추가 안내(폴더 색인이 기본, 업로드가 켜져 있을 때만 업로드 메뉴 언급)
_ADD_HINT = "`python -m scripts.ingest_folder <문서폴더>` 로 폴더를 색인하세요." + (
    " (또는 '📤 업로드' 메뉴)" if UPLOAD_ENABLED else ""
)

st.session_state.setdefault("page", "dash")
if not UPLOAD_ENABLED and st.session_state.page == "up":
    st.session_state.page = "dash"
st.session_state.setdefault("search_mode", "hybrid")
st.session_state.setdefault("chat_open", False)
st.session_state.setdefault("chat_history", [])   # [{"role","text","sources"?}]
st.session_state.setdefault("chat_pending", None)

PAGES = {"dash": "📊 대시보드", "se": "🔎 검색", "do": "📄 문서"}
if UPLOAD_ENABLED:
    PAGES = {"dash": "📊 대시보드", "up": "📤 업로드", "se": "🔎 검색", "do": "📄 문서"}


def _text_html(text: str, query: str | None) -> str:
    """본문을 '있는 그대로'(마크다운 미해석) 보여주는 HTML. 검색어는 <mark>로 강조."""
    return text_block_html(text, query)


def render_hits(hits: list[dict], query: str | None = None) -> None:
    """청크 전체 표시(문서 미리보기용)."""
    for h in hits:
        score = format_score(h.get("score"))
        st.markdown(
            f'<div class="doxa-hit-head">'
            f'<span class="doxa-hit-fn">📄 {html.escape(str(h["filename"]))}</span>'
            f'<span class="doxa-hit-score">score {score}</span>'
            f"</div>",
            unsafe_allow_html=True,
        )
        st.html(_text_html(h["text"], query))
        st.divider()


def _snippet(text: str, query: str, width: int = 200) -> str:
    """키워드가 처음 나오는 '줄'부터 몇 줄만 보여준다(앞의 잡음 줄은 제외)."""
    return snippet(text, query, width=width)


def render_search_results(hits: list[dict], query: str) -> None:
    """검색 결과: 부서/ACL 배지 + 키워드 주변 발췌 + 전체는 문서 미리보기로 연결."""
    for h in hits:
        score = format_score(h.get("score"))
        c1, c2 = st.columns([5, 1])
        with c1:
            st.markdown(
                f'<div class="doxa-hit-head">'
                f'<span class="doxa-hit-fn">📄 {html.escape(str(h["filename"]))}</span>'
                f'<span class="doxa-hit-score">score {score}</span>'
                f"</div>",
                unsafe_allow_html=True,
            )
            st.markdown(
                render_acl_badges_html(h.get("department"), h.get("access_roles")),
                unsafe_allow_html=True,
            )
            st.html(_text_html(_snippet(h["text"], query), query))
        if c2.button("📄 미리보기", key=f"goprev_{h['id']}", use_container_width=True):
            st.session_state.preview = h["filename"]  # 문서 페이지에서 이 문서 미리보기
            st.session_state.page = "do"
            st.rerun()
        st.divider()


@st.dialog("🗑️ 삭제한 문서 복구")
def _restore_dialog() -> None:
    """실수로 지운 문서 목록을 팝업으로 보여주고 재색인(복구)한다."""
    trash = st.session_state.get("trash", [])
    if not trash:
        st.caption("복구할 삭제 항목이 없습니다. (문서를 삭제하면 여기에 모입니다)")
        return
    st.caption("아래 문서를 다시 색인합니다. (세션 동안만 보관)")
    for i, t in enumerate(trash):
        c1, c2 = st.columns([5, 1])
        c1.write(f"📄 {t['filename']}  ·  {len(t['texts'])}청크")
        if c2.button("↩️ 복구", key=f"rst_{i}", use_container_width=True):
            payload: dict = {"filename": t["filename"], "texts": t["texts"]}
            if t.get("department") is not None:
                payload["department"] = t["department"]
            if t.get("access_roles") is not None:
                payload["access_roles"] = t["access_roles"]
            r = requests.post(
                f"{API}/restore",
                json=payload,
                headers=_api_headers(),
            )
            if r.ok:
                st.session_state.trash = [x for j, x in enumerate(trash) if j != i]
                st.toast(f"복구됨: {t['filename']}")
                st.rerun()
            else:
                st.error(f"복구 실패({r.status_code}) — 항목은 그대로 보관돼요.")


def _ext(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else "무확장자"


def _render_benchmark_tab() -> None:
    """4-Way 검색 정량 평가(BM25 vs Dense vs Hybrid RRF vs Hybrid+Rerank) 벤치마크 탭."""
    results, source_label = load_benchmark_report()
    rows = benchmark_rows(results, top_k=5)
    tradeoff = summarize_benchmark_tradeoff(results, top_k=5)

    st.caption(
        f"데이터 출처: `{source_label}` · 4-Way 검색 품질(Recall / MRR / NDCG) 및 응답 지연(P50 / P95) 비교"
    )

    st.markdown(
        '<div class="kpi-row">'
        f'<div class="kpi"><div class="ic">🏆</div><div class="num">{tradeoff["best_mrr"]:.4f}</div>'
        f'<div class="lbl">최고 MRR@5 ({html.escape(tradeoff["best_mrr_mode"])})</div></div>'
        f'<div class="kpi"><div class="ic">🎯</div><div class="num">{tradeoff["best_recall3"]:.4f}</div>'
        f'<div class="lbl">최고 Recall@3 ({html.escape(tradeoff["best_recall3_mode"])})</div></div>'
        f'<div class="kpi"><div class="ic">⚡</div><div class="num">{tradeoff["fastest_p95_ms"]:.1f}ms</div>'
        f'<div class="lbl">최저 P95 지연 ({html.escape(tradeoff["fastest_mode"])})</div></div>'
        "</div>",
        unsafe_allow_html=True,
    )

    table_df = pd.DataFrame(
        [
            {
                "모드": r["mode"],
                "구성": r["label"],
                "Recall@1": f"{r['recall@1']:.4f}",
                "Recall@3": f"{r['recall@3']:.4f}",
                "Recall@5": f"{r['recall@5']:.4f}",
                "MRR@5": f"{r['mrr@5']:.4f}",
                "NDCG@5": f"{r['ndcg@5']:.4f}",
                "P50 (ms)": f"{r['p50_ms']:.1f}",
                "P95 (ms)": f"{r['p95_ms']:.1f}",
            }
            for r in rows
        ]
    )
    st.subheader("4-Way 검색 모드 비교표")
    st.dataframe(table_df, use_container_width=True, hide_index=True)

    chart_df = pd.DataFrame(rows)
    if not chart_df.empty:
        st.subheader("지연(P95 ms) vs 재현율(Recall@3) 트레이드오프")
        with st.container(border=True):
            scatter = (
                alt.Chart(chart_df)
                .mark_circle(size=180, opacity=0.92, stroke="#FFFFFF", strokeWidth=1.5)
                .encode(
                    x=alt.X(
                        "p95_ms:Q",
                        title="P95 Latency (ms)",
                        axis=alt.Axis(gridColor="#F1F5F9", labelColor="#64748B", titleColor="#475569"),
                    ),
                    y=alt.Y(
                        "recall@3:Q",
                        title="Recall@3",
                        scale=alt.Scale(domain=[0.90, 1.01]),
                        axis=alt.Axis(gridColor="#F1F5F9", labelColor="#64748B", titleColor="#475569"),
                    ),
                    color=alt.Color(
                        "mode:N",
                        scale=alt.Scale(range=_BLUE_BENCH_RANGE),
                        legend=alt.Legend(title="모드", labelColor="#334155", titleColor="#0F172A"),
                    ),
                    tooltip=["mode", "recall@3", "mrr@5", "p50_ms", "p95_ms"],
                )
            )
            labels = (
                alt.Chart(chart_df)
                .mark_text(align="left", dx=10, dy=-6, fontSize=11, color="#0F172A", fontWeight=600)
                .encode(x="p95_ms:Q", y="recall@3:Q", text="mode:N")
            )
            st.altair_chart(
                (scatter + labels).properties(height=280).configure_view(strokeWidth=0),
                use_container_width=True,
            )

    st.info(f"💡 **Latency vs Recall 요약:** {tradeoff['summary_text']}")
    st.divider()
    _render_eval_regression_history()


def _delta_badge_class(delta: float) -> str:
    if delta > 0:
        return "pos"
    if delta < 0:
        return "neg"
    return "neutral"


def _render_eval_regression_history() -> None:
    """스프린트별 검색 품질 회귀 히스토리 (Eval Regression Timeline) 섹션."""
    history, history_source = load_eval_history()
    reg = compute_regression_deltas(history, sla_p95_ms=LATENCY_SLA_MS)

    st.subheader("📈 스프린트별 검색 품질 회귀 히스토리 (Eval Regression Timeline)")
    st.caption(
        f"데이터 출처: `{history_source}` · 총 {reg['count']}개 스프린트 "
        f"({reg['baseline_sprint']} → {reg['latest_sprint']}) · P95 SLA 기준 {LATENCY_SLA_MS:.0f}ms"
    )

    if not history:
        st.info("기록된 평가 회귀 히스토리가 없습니다.")
        return

    latest = reg["latest"]
    deltas = reg["deltas"]
    rec3_d = deltas["recall@3"]
    mrr5_d = deltas["mrr@5"]
    ndcg5_d = deltas["ndcg@5"]
    p95_d = deltas["p95_ms"]
    p95_cls = "pos" if reg["within_sla"] else "neg"
    sla_tag = "SLA 준수" if reg["within_sla"] else "SLA 초과"

    st.markdown(
        '<div class="kpi-row">'
        f'<div class="kpi"><div class="ic">🎯</div><div class="num">{latest["recall@3"]:.4f}</div>'
        f'<div class="lbl">Recall@3 ({html.escape(reg["latest_sprint"])})</div>'
        f'<div class="delta {_delta_badge_class(rec3_d)}">{rec3_d:+.4f} vs {html.escape(reg["baseline_sprint"])}</div></div>'
        f'<div class="kpi"><div class="ic">🏆</div><div class="num">{latest["mrr@5"]:.4f}</div>'
        f'<div class="lbl">MRR@5 ({html.escape(reg["latest_sprint"])})</div>'
        f'<div class="delta {_delta_badge_class(mrr5_d)}">{mrr5_d:+.4f} vs {html.escape(reg["baseline_sprint"])}</div></div>'
        f'<div class="kpi"><div class="ic">📐</div><div class="num">{latest["ndcg@5"]:.4f}</div>'
        f'<div class="lbl">NDCG@5 ({html.escape(reg["latest_sprint"])})</div>'
        f'<div class="delta {_delta_badge_class(ndcg5_d)}">{ndcg5_d:+.4f} vs {html.escape(reg["baseline_sprint"])}</div></div>'
        f'<div class="kpi"><div class="ic">⚡</div><div class="num">{latest["p95_ms"]:.1f}ms</div>'
        f'<div class="lbl">P95 Latency ({html.escape(reg["latest_sprint"])})</div>'
        f'<div class="delta {p95_cls}">{p95_d:+.1f}ms · {sla_tag}</div></div>'
        "</div>",
        unsafe_allow_html=True,
    )

    if reg["has_regression"]:
        st.warning("⚠️ 회귀 감지: " + " · ".join(reg["regression_alerts"]))

    sprint_order = [item["sprint"] for item in history]
    quality_rows: list[dict[str, object]] = []
    for item in history:
        quality_rows.append(
            {"sprint": item["sprint"], "metric": "Recall@3", "score": item["recall@3"], "title": item["title"]}
        )
        quality_rows.append(
            {"sprint": item["sprint"], "metric": "MRR@5", "score": item["mrr@5"], "title": item["title"]}
        )
    quality_df = pd.DataFrame(quality_rows)
    latency_df = pd.DataFrame(history)

    q_col, l_col = st.columns([1, 1])
    with q_col:
        st.markdown("**검색 품질 추이 (Recall@3 & MRR@5)**")
        with st.container(border=True):
            quality_chart = (
                alt.Chart(quality_df)
                .mark_line(strokeWidth=2.6, point={"filled": True, "size": 68})
                .encode(
                    x=alt.X(
                        "sprint:O",
                        sort=sprint_order,
                        title="Sprint",
                        axis=alt.Axis(labelAngle=0, labelColor="#64748B", titleColor="#475569"),
                    ),
                    y=alt.Y(
                        "score:Q",
                        title="Score",
                        scale=alt.Scale(domain=[0.90, 1.01]),
                        axis=alt.Axis(gridColor="#F1F5F9", labelColor="#64748B", titleColor="#475569"),
                    ),
                    color=alt.Color(
                        "metric:N",
                        scale=alt.Scale(domain=["Recall@3", "MRR@5"], range=["#2563EB", "#10B981"]),
                        legend=alt.Legend(title="지표", orient="top", labelColor="#334155", titleColor="#0F172A"),
                    ),
                    tooltip=["sprint", "metric", alt.Tooltip("score:Q", format=".4f"), "title"],
                )
                .properties(height=270)
                .configure_view(strokeWidth=0)
            )
            st.altair_chart(quality_chart, use_container_width=True)

    with l_col:
        st.markdown(f"**P95 응답 지연 추이 (SLA {LATENCY_SLA_MS:.0f}ms 기준선)**")
        with st.container(border=True):
            lat_line = (
                alt.Chart(latency_df)
                .mark_area(
                    color="#2563EB",
                    opacity=0.10,
                    line={"color": "#0F172A", "strokeWidth": 2.4},
                    point={"color": "#2563EB", "filled": True, "size": 72},
                )
                .encode(
                    x=alt.X(
                        "sprint:O",
                        sort=sprint_order,
                        title="Sprint",
                        axis=alt.Axis(labelAngle=0, labelColor="#64748B", titleColor="#475569"),
                    ),
                    y=alt.Y(
                        "p95_ms:Q",
                        title="P95 Latency (ms)",
                        axis=alt.Axis(gridColor="#F1F5F9", labelColor="#64748B", titleColor="#475569"),
                    ),
                    tooltip=["sprint", "mode", alt.Tooltip("p95_ms:Q", format=".1f"), "title"],
                )
            )
            sla_df = pd.DataFrame([{"sla_ms": LATENCY_SLA_MS, "label": f"SLA {LATENCY_SLA_MS:.0f}ms"}])
            sla_rule = (
                alt.Chart(sla_df)
                .mark_rule(color="#10B981", strokeDash=[6, 4], strokeWidth=2.0)
                .encode(y="sla_ms:Q")
            )
            sla_text = (
                alt.Chart(sla_df)
                .mark_text(align="right", dx=-6, dy=-8, fontSize=11, fontWeight=700, color="#10B981")
                .encode(x=alt.value("width"), y="sla_ms:Q", text="label:N")
            )
            st.altair_chart(
                (lat_line + sla_rule + sla_text).properties(height=270).configure_view(strokeWidth=0),
                use_container_width=True,
            )

    st.markdown("**스프린트별 변경 이력 (Sprint Changelog)**")
    changelog_df = pd.DataFrame(eval_history_changelog_rows(history, sla_p95_ms=LATENCY_SLA_MS))
    st.dataframe(changelog_df, use_container_width=True, hide_index=True)


def _render_dashboard() -> None:
    st.title("📊 대시보드")

    # 시스템 상태 (API·ES·Ollama)
    try:
        s = requests.get(f"{API}/status", timeout=5).json()
    except Exception:  # noqa: BLE001
        s = {"api": False, "elasticsearch": False, "ollama": False}
    def _chip(label: str, ok: bool) -> str:  # 정상=ok(초록), 문제=down(빨강 깜빡)
        return f'<span class="doxa-chip {"ok" if ok else "down"}"><span class="d"></span>{label}</span>'

    st.markdown(
        '<div class="doxa-status"><span class="lbl">시스템 상태</span>'
        + _chip("API", bool(s.get("api")))
        + _chip("Elasticsearch", bool(s.get("elasticsearch")))
        + _chip("Ollama AI", bool(s.get("ollama")))
        + "</div>",
        unsafe_allow_html=True,
    )

    tab_overview, tab_bench = st.tabs(["📈 현황 요약", "📊 검색 벤치마크"])

    with tab_bench:
        _render_benchmark_tab()

    with tab_overview:
        try:
            r = requests.get(f"{API}/documents", headers=_api_headers(), timeout=10)
        except Exception:  # noqa: BLE001
            st.error("백엔드 API에 연결할 수 없습니다. uvicorn 서버가 켜져 있는지 확인하세요.")
            return
        if not r.ok:
            st.error(f"문서 목록을 불러오지 못했습니다: {r.status_code}")
            return
        docs = r.json()["documents"]

        total_chunks = sum(d["chunk_count"] for d in docs)
        n_formats = len({_ext(d["filename"]) for d in docs})
        st.markdown(
            '<div class="kpi-row">'
            f'<div class="kpi"><div class="ic">📄</div><div class="num">{len(docs):,}</div><div class="lbl">문서 수</div></div>'
            f'<div class="kpi"><div class="ic">🧩</div><div class="num">{total_chunks:,}</div><div class="lbl">총 청크 수</div></div>'
            f'<div class="kpi"><div class="ic">🗂️</div><div class="num">{n_formats}</div><div class="lbl">파일 형식</div></div>'
            "</div>",
            unsafe_allow_html=True,
        )

        if not docs:
            st.info(f"아직 색인된 문서가 없습니다. {_ADD_HINT}")
            return

        left, right = st.columns([1, 1])
        with left:
            st.subheader("문서 형식 분포")
            counts = Counter(_ext(d["filename"]) for d in docs)
            ranked = counts.most_common()
            rows = [{"형식": f, "개수": n} for f, n in ranked[:6]]
            rest = ranked[6:]  # 나머지는 '기타'로 묶고, 라벨은 2줄(무확장자 제외 · 상위 2개 + 등)
            if rest:
                shown = [f for f, _ in rest if f != "무확장자"][:2]
                label = f"기타\n({', '.join(shown)} 등)" if shown else "기타"
                rows.append({"형식": label, "개수": sum(n for _, n in rest)})
            fmt_df = pd.DataFrame(rows)
            # 도넛(크게·안쪽 구멍 얇게) + 단일 코발트 블루 토널 팔레트 + 우측 범례
            base = alt.Chart(fmt_df).encode(
                theta=alt.Theta("개수:Q", stack=True),
                color=alt.Color(
                    "형식:N",
                    scale=alt.Scale(range=_BLUE_DONUT_RANGE),
                    legend=alt.Legend(
                        title="형식",
                        orient="left",
                        labelColor="#334155",
                        titleColor="#0F172A",
                        labelExpr="split(datum.label, '\\n')",
                    ),
                ),
                tooltip=["형식", "개수"],
            )
            with st.container(border=True):
                st.altair_chart(
                    (
                        base.mark_arc(innerRadius=44, outerRadius=115, stroke="#FFFFFF", strokeWidth=2)
                        + base.mark_text(radius=133, fontSize=12, color="#334155", fontWeight=600).encode(
                            text="개수:Q"
                        )
                    )
                    .properties(height=340)
                    .configure_view(strokeWidth=0),
                    use_container_width=True,
                )
        with right:
            st.subheader("문서 누적 추이")
            days = Counter((d["indexed_at"] or "")[:10] for d in docs if d.get("indexed_at"))
            with st.container(border=True):  # 형식 분포와 동일하게 박스로 감쌈
                if days:
                    cum, rows = 0, []
                    for k in sorted(days):
                        cum += days[k]
                        rows.append({"날짜": f"{int(k[5:7])}/{int(k[8:10])}", "누적 문서 수": cum})
                    # 날짜를 이산값(:O)으로 → 실제 색인일 수만큼만 눈금(하루 내 중복 눈금 방지)
                    st.altair_chart(
                        alt.Chart(pd.DataFrame(rows))
                        .mark_area(
                            color="#2563EB",
                            opacity=0.14,
                            line={"color": "#2563EB", "strokeWidth": 2},
                            point={"color": "#2563EB", "filled": True, "size": 45},
                        )
                        .encode(
                            x=alt.X(
                                "날짜:O",
                                sort=None,
                                title=None,
                                axis=alt.Axis(labelAngle=0, labelColor="#64748B", domainColor="#E2E8F0"),
                            ),
                            y=alt.Y(
                                "누적 문서 수:Q",
                                title=None,
                                axis=alt.Axis(gridColor="#F1F5F9", labelColor="#64748B", domainColor="#E2E8F0"),
                            ),
                            tooltip=["날짜", "누적 문서 수"],
                        )
                        .properties(height=340)
                        .configure_view(strokeWidth=0),
                        use_container_width=True,
                    )
                else:
                    st.caption("색인 시각 정보가 없습니다.")

        # 최근 저장 Top 5 — 전체 폭(하단)이라 긴 파일명도 안 잘림 + 순위(index) 표시
        st.subheader("최근 저장된 파일 Top 5")
        recent = sorted(docs, key=lambda d: d.get("indexed_at") or "", reverse=True)[:5]
        df = pd.DataFrame(
            [
                {
                    "파일": d["filename"],
                    "형식": _ext(d["filename"]),
                    "청크": d["chunk_count"],
                    "저장시각": (d.get("indexed_at") or "-")[:19].replace("T", " "),
                }
                for d in recent
            ]
        )
        df.index = range(1, len(df) + 1)
        df.index.name = "순위"
        st.dataframe(df, use_container_width=True)


def _fmt_time(ts: datetime) -> str:
    return f"{'오전' if ts.hour < 12 else '오후'} {ts.hour % 12 or 12}:{ts.minute:02d}"


def _fmt_date(ts: datetime) -> str:
    return f"{ts.year}년 {ts.month}월 {ts.day}일"


_CHAT_STYLE = """<style>
@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css');
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600;700&display=swap');
*{box-sizing:border-box;}
html,body{margin:0;padding:0;height:100%;}
body{display:flex;flex-direction:column;font-family:'Pretendard Variable','Pretendard','Inter',-apple-system,BlinkMacSystemFont,'Malgun Gothic',sans-serif;background:#F6F8FC;color:#0F172A;-webkit-font-smoothing:antialiased;}
.kk-hd{background:#FFFFFF;color:#0F172A;font-weight:700;padding:13px 16px;display:flex;align-items:center;gap:9px;font-size:14px;border-bottom:1px solid #E2E8F0;letter-spacing:-0.02em;box-shadow:0 1px 2px rgba(15,23,42,.03);}
.kk-dot{width:8px;height:8px;border-radius:50%;background:#10B981;box-shadow:0 0 0 3px rgba(16,185,129,.18);}
.kk-notice{background:#F8FAFC;color:#64748B;font-size:11px;text-align:center;padding:6px 10px;border-bottom:1px solid #E2E8F0;}
.kk-msgs{flex:1;overflow-y:auto;padding:14px 12px;display:flex;flex-direction:column;gap:11px;}
.kk-row{display:flex;align-items:flex-start;gap:8px;}
.kk-row.me{flex-direction:row-reverse;}
.kk-av{width:28px;height:28px;flex:0 0 28px;border-radius:9px;background:linear-gradient(135deg,#EFF6FF 0%,#DBEAFE 100%);border:1px solid #BFDBFE;display:grid;place-items:center;font-size:14px;}
.kk-bub{max-width:82%;padding:10px 13px;border-radius:14px;font-size:13.5px;line-height:1.58;word-break:break-word;color:#0F172A;}
.kk-bub.bot{background:#FFFFFF;border:1px solid #E2E8F0;border-top-left-radius:4px;box-shadow:0 1px 3px rgba(15,23,42,.04);}
.kk-bub.me{background:linear-gradient(135deg,#2563EB 0%,#1D4ED8 100%);color:#FFFFFF;border-top-right-radius:4px;box-shadow:0 2px 8px rgba(37,99,235,.22);}
.kk-typing{color:#64748B;letter-spacing:3px;}
.kk-date{align-self:center;background:#FFFFFF;color:#64748B;border:1px solid #E2E8F0;font-size:11px;font-weight:500;border-radius:999px;padding:2px 10px;margin:4px auto;}
.kk-time{align-self:flex-end;font-family:'JetBrains Mono',monospace;font-size:10px;color:#94A3B8;margin:0 2px 3px;white-space:nowrap;font-variant-numeric:tabular-nums;}
.kk-src{margin-top:9px;font-size:12px;}
.kk-src>summary{cursor:pointer;color:#475569;font-weight:600;font-size:11.5px;padding:3px 0;}
.kk-src>summary:hover{color:#2563EB;}
.kk-si{margin-top:4px;color:#334155;font-size:11.5px;}
.kk-si b{color:#0F172A;}
/* Perplexity 스타일 인라인 인용 숫자 배지 */
.kk-cite,.kk-cite-link{display:inline-flex;align-items:center;justify-content:center;min-width:19px;height:19px;padding:0 5px;border-radius:999px;background:#EFF6FF;color:#1D4ED8;border:1px solid #BFDBFE;font-family:'JetBrains Mono',monospace;font-weight:700;font-size:10.5px;line-height:1;margin:0 2px;vertical-align:middle;text-decoration:none;cursor:pointer;font-variant-numeric:tabular-nums;transition:background-color .15s ease,border-color .15s ease,color .15s ease,transform .12s ease;}
.kk-cite:hover,.kk-cite-link:hover{background:#2563EB;border-color:#2563EB;color:#FFFFFF;transform:translateY(-1px);}
/* 인용 점프 칩 바 */
.kk-cite-jumpbar{display:flex;flex-wrap:wrap;gap:5px;margin-top:10px;}
.kk-cite-chip{display:inline-flex;align-items:center;gap:5px;height:auto;padding:3px 9px 3px 4px;border-radius:999px;font-family:'Pretendard Variable','Pretendard',sans-serif;font-size:11px;font-weight:500;background:#FFFFFF;color:#334155;border:1px solid #E2E8F0;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;box-shadow:0 1px 2px rgba(15,23,42,.03);}
.kk-cite-chip .kk-cite-num{display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;border-radius:999px;background:#F1F5F9;color:#475569;font-family:'JetBrains Mono',monospace;font-size:10px;font-weight:700;flex:0 0 16px;font-variant-numeric:tabular-nums;}
.kk-cite-chip .kk-cite-chip-fn{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.kk-cite-chip.cited{background:#EFF6FF;color:#1D4ED8;border-color:#BFDBFE;font-weight:600;}
.kk-cite-chip.cited .kk-cite-num{background:#2563EB;color:#FFFFFF;}
.kk-cite-chip:hover{background:#EFF6FF;border-color:#93C5FD;color:#1D4ED8;transform:none;}
.kk-cite-chip:hover .kk-cite-num{background:#2563EB;color:#FFFFFF;}
/* 근거 카드 */
.kk-cite-list{display:flex;flex-direction:column;gap:6px;margin-top:6px;}
.kk-cite-card{border:1px solid #E2E8F0;border-radius:11px;background:#FFFFFF;padding:7px 10px;transition:box-shadow .18s ease,border-color .18s ease,background-color .18s ease;}
.kk-cite-card.cited{background:#F8FAFC;border-color:#CBD5E1;border-left:3px solid #2563EB;}
.kk-cite-card.active{border-color:#2563EB;background:#EFF6FF;box-shadow:0 0 0 2px rgba(37,99,235,.16);}
.kk-cite-card.flash{box-shadow:0 0 0 3px rgba(37,99,235,.32);}
.kk-cite-card summary{cursor:pointer;display:flex;align-items:center;gap:5px;flex-wrap:wrap;list-style:none;font-size:11.5px;color:#0F172A;}
.kk-cite-card summary::-webkit-details-marker{display:none;}
.kk-cite-card summary .kk-cite-num{min-width:18px;height:18px;margin:0;}
.kk-cite-fn{font-weight:600;color:#0F172A;word-break:break-all;}
.kk-score{margin-left:auto;font-family:'JetBrains Mono',monospace;font-size:10px;font-weight:600;color:#475569;background:#F1F5F9;border:1px solid #E2E8F0;padding:1px 7px;border-radius:999px;font-variant-numeric:tabular-nums;}
.kk-cited-tag{font-size:10px;font-weight:600;color:#1D4ED8;background:#EFF6FF;border:1px solid #BFDBFE;padding:1px 6px;border-radius:999px;}
.kk-cite-body{margin-top:6px;padding-top:6px;border-top:1px solid #E2E8F0;font-size:11.5px;line-height:1.55;color:#334155;}
.kk-cite-meta{font-size:10.5px;color:#64748B;margin-bottom:4px;font-weight:500;}
.kk-cite-snip{white-space:pre-wrap;word-break:break-word;}
.kk-cite-snip mark,.kk-verify-excerpt mark{background:linear-gradient(180deg,rgba(219,234,254,.9) 0%,rgba(191,219,254,1) 100%);color:#0F172A;padding:1px 3px;border-radius:3px;font-weight:600;}
/* 원문 근거 하이라이트 검증 패널 (Fancy Enterprise Inspector) */
.kk-verify-wrap{margin-top:10px;}
.kk-verify-panel{display:none;border:1px solid #BFDBFE;border-top:3px solid #2563EB;border-radius:12px;background:linear-gradient(180deg,#F8FBFF 0%,#F8FAFC 100%);padding:10px 11px;}
.kk-verify-panel.active{display:block;box-shadow:0 4px 14px rgba(37,99,235,.09);}
.kk-verify-head{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:6px;padding-bottom:6px;border-bottom:1px solid rgba(191,219,254,.65);}
.kk-verify-title{font-size:11px;font-weight:700;color:#1E40AF;letter-spacing:-0.01em;}
.kk-verify-file{font-size:12px;font-weight:700;color:#0F172A;word-break:break-all;margin-bottom:6px;}
.kk-verify-meta{display:flex;flex-wrap:wrap;align-items:center;gap:5px;margin-bottom:7px;}
.kk-verify-conn{display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:999px;font-size:10.5px;font-weight:600;background:#EFF6FF;color:#1D4ED8;border:1px solid #BFDBFE;}
.kk-verify-meta .doxa-badges{display:inline-flex;gap:4px;flex-wrap:wrap;margin:0;}
.kk-verify-meta .doxa-badge{font-size:10.5px;padding:1px 7px;border-radius:999px;background:#FFFFFF;border:1px solid #CBD5E1;color:#334155;}
.kk-verify-terms{display:flex;flex-wrap:wrap;align-items:center;gap:4px;font-size:10.5px;color:#475569;margin-bottom:7px;font-weight:500;}
.kk-verify-term{font-family:'JetBrains Mono',monospace;background:#DBEAFE;color:#1E3A8A;border:1px solid #BFDBFE;border-radius:5px;padding:1px 6px;font-weight:600;font-size:10px;}
.kk-verify-excerpt{background:#FFFFFF;border:1px solid #E2E8F0;border-left:2.5px solid #2563EB;border-radius:9px;padding:8px 10px;font-size:11.5px;line-height:1.6;color:#334155;white-space:pre-wrap;word-break:break-word;box-shadow:inset 0 1px 2px rgba(15,23,42,.02);}
.kk-rewrite-badge{display:inline-block;margin-bottom:6px;padding:3px 8px;border-radius:7px;background:#EFF6FF;border:1px solid #BFDBFE;color:#1D4ED8;font-size:10.5px;font-weight:600;}
.kk-msgs::-webkit-scrollbar{width:6px;}
.kk-msgs::-webkit-scrollbar-thumb{background:#CBD5E1;border-radius:4px;}
</style>"""

# 마지막 '내가 보낸' 메시지를 맨 위로 올려서 그 아래로 답을 보게 한다 + 인용 배지 클릭 시 근거 카드 열기
_CHAT_SCROLL = """<script>
(function(){
  var d=document.querySelector('.kk-msgs'); if(!d) return;
  function go(){
    var u=d.querySelectorAll('.kk-row.me');
    if(u.length){ d.scrollTop = u[u.length-1].offsetTop - 6; }
    else { d.scrollTop = d.scrollHeight; }
  }
  go(); setTimeout(go,80); setTimeout(go,250);
  d.addEventListener('click', function(ev){
    var a=ev.target.closest('a.kk-cite[data-cite-target]');
    if(!a) return;
    ev.preventDefault();
    var verifyId=a.getAttribute('data-verify-target');
    if(verifyId){
      var vpanel=document.getElementById(verifyId);
      if(vpanel){
        var vgroup=vpanel.closest('.kk-verify-wrap');
        if(vgroup){
          vgroup.querySelectorAll('.kk-verify-panel.active').forEach(function(el){ el.classList.remove('active'); });
        }
        vpanel.classList.add('active');
        vpanel.scrollIntoView({behavior:'smooth', block:'nearest'});
      }
    }
    var card=document.getElementById(a.getAttribute('data-cite-target'));
    if(!card) return;
    var outer=card.closest('details.kk-src');
    if(outer) outer.open=true;
    var list=card.closest('.kk-cite-list');
    if(list){
      list.querySelectorAll('.kk-cite-card.active').forEach(function(el){ el.classList.remove('active'); });
    }
    card.open=true;
    card.classList.add('active');
    if(!verifyId){
      card.scrollIntoView({behavior:'smooth', block:'nearest'});
    }
    var sum=card.querySelector('summary');
    if(sum && sum.focus) sum.focus({preventScroll:true});
    card.classList.add('flash');
    setTimeout(function(){ card.classList.remove('flash'); }, 900);
  });
})();
</script>"""


def build_chat_html(history: list[dict], pending: str | None) -> str:
    parts = [
        '<div class="kk-hd"><span class="kk-dot"></span>🤖 DoXA 도우미</div>',
        '<div class="kk-notice">🔒 대화 내용은 저장되지 않아요 · 새로고침하면 사라집니다</div>',
        '<div class="kk-msgs">',
        '<div class="kk-row bot"><div class="kk-av">🤖</div>'
        '<div class="kk-bub bot">무엇을 도와드릴까요?<br>'
        '<span style="color:#777;font-size:12px">예) "매출 어때?" · '
        '"실습이 든 파일 알려줘" · "저장된 파일 몇 개야?"</span></div></div>',
    ]
    last_date = None
    last_user_query = ""
    for msg_idx, m in enumerate(history):
        ts = m.get("ts")
        if ts:
            day = _fmt_date(ts)
            if day != last_date:
                parts.append(f'<div class="kk-date">{day}</div>')
                last_date = day
        time_html = f'<span class="kk-time">{_fmt_time(ts)}</span>' if ts else ""
        text = html.escape(m["text"]).replace("\n", "<br>")
        if m["role"] == "user":
            last_user_query = m["text"]
            parts.append(
                f'<div class="kk-row me"><div class="kk-bub me">{text}</div>{time_html}</div>'
            )
        else:
            text = linkify_citations_html(text, msg_idx)
            rewrite_html = ""
            rw = m.get("rewritten_query")
            orig_q = m.get("query") or last_user_query
            if rw and orig_q and rw.strip() != orig_q.strip():
                rewrite_html = (
                    f'<div class="kk-rewrite-badge">🔄 문맥 반영 검색어: '
                    f"{html.escape(str(rw))}</div><br>"
                )
            files_html = ""
            if m.get("files"):
                fitems = "".join(
                    f'<div class="kk-si"><b>📄 {html.escape(f["filename"])}</b> · 매칭 {f["matches"]}건</div>'
                    for f in m["files"]
                )
                files_html = (
                    f'<details class="kk-src"><summary>📁 관련 파일 {len(m["files"])}개</summary>'
                    f"{fitems}</details>"
                )
            src = render_citation_inspector_html(
                m.get("sources"),
                m.get("citations"),
                query=rw or orig_q,
                msg_id=msg_idx,
            )
            parts.append(
                f'<div class="kk-row bot"><div class="kk-av">🤖</div>'
                f'<div class="kk-bub bot">{rewrite_html}{text}{files_html}{src}</div>{time_html}</div>'
            )
    if pending:
        parts.append(
            '<div class="kk-row bot"><div class="kk-av">🤖</div>'
            '<div class="kk-bub bot kk-typing">● ● ●</div></div>'
        )
    parts.append("</div>")
    return "".join(parts)


# ─────────────────────────── 사이드바 (텍스트 클릭 메뉴) ───────────────────────────
st.sidebar.markdown(
    '<div class="doxa-brand-card">'
    '<div class="doxa-brand-monogram">DX</div>'
    '<div class="doxa-brand-meta">'
    '<div class="doxa-brand-title">DoXA <span class="doxa-brand-pill">PRO</span></div>'
    '<div class="doxa-brand-sub">Enterprise Knowledge Search</div>'
    "</div>"
    "</div>"
    '<div class="doxa-nav-label">Workspace</div>',
    unsafe_allow_html=True,
)
for key, label in PAGES.items():
    if st.sidebar.button(
        label,
        key=f"nav_{key}",
        use_container_width=True,
        type="primary" if st.session_state.page == key else "secondary",
    ):
        st.session_state.page = key
        st.session_state.active_q = ""    # 페이지 진입 시 화면 상태 초기화
        st.session_state.preview = None
        st.rerun()
st.sidebar.divider()
_cur_user = html.escape(str(st.session_state.get("auth_user", "guest")))
_cur_roles = st.session_state.get("auth_roles", ["public"])
_roles_html = "".join(
    f'<span class="doxa-sidebar-role">{html.escape(str(r))}</span>' for r in _cur_roles
)
st.sidebar.markdown(
    '<div class="doxa-sidebar-status">'
    '<div class="doxa-sidebar-status-head">'
    f'<div class="doxa-sidebar-user"><span class="doxa-sidebar-dot"></span>{_cur_user}</div>'
    "</div>"
    f'<div class="doxa-sidebar-roles">{_roles_html}</div>'
    f'<div class="doxa-sidebar-api">API · {html.escape(str(API))}</div>'
    "</div>",
    unsafe_allow_html=True,
)
if st.session_state.get("authed") and st.sidebar.button(
    "🚪 로그아웃", key="logout", use_container_width=True
):
    st.session_state.authed = False
    st.session_state.pop("auth_token", None)
    st.session_state.pop("auth_user", None)
    st.session_state.pop("auth_roles", None)
    st.session_state.pop("auth_department", None)
    st.rerun()

# ─────────────────────────── 메인 화면 ───────────────────────────
if st.session_state.page == "dash":
    _render_dashboard()
elif st.session_state.page == "up":
    st.title("📤 문서 업로드")
    st.caption("파일을 올리면 자동으로 검색·AI 답변이 가능한 상태가 됩니다.")
    with st.expander("어떻게 처리되나요?"):
        st.markdown(
            "업로드 → **글자 추출**(PDF·워드·엑셀·이미지 OCR) → **정리·분할** → "
            "**의미 벡터화** → **검색 색인**. 스캔 이미지의 글자도 읽어냅니다."
        )
    f = st.file_uploader(
        "파일 선택 (PDF · DOCX · PPTX · XLSX · CSV · MD · TXT · HWP · IPYNB · 이미지)",
        type=["pdf", "docx", "pptx", "xlsx", "csv", "md", "markdown", "txt", "hwp",
              "ipynb", "png", "jpg", "jpeg", "tiff", "bmp"],
    )
    uc1, uc2 = st.columns(2)
    up_dept = uc1.text_input("소유 부서 (선택)", value=st.session_state.get("auth_department", ""))
    up_roles = uc2.text_input("허용 역할 (쉼표 구분)", value="public")
    if f and st.button("업로드", type="primary"):
        with st.spinner("색인 중... (파싱·OCR·임베딩)"):
            form_data = {}
            if up_dept.strip():
                form_data["department"] = up_dept.strip()
            if up_roles.strip():
                form_data["access_roles"] = up_roles.strip()
            r = requests.post(
                f"{API}/upload",
                files={"file": (f.name, f.getvalue())},
                data=form_data,
                headers=_api_headers(),
            )
        if r.ok:
            d = r.json()
            st.success(f"✅ {d['filename']} ({d['filetype']}) — 청크 {d['chunk_count']}개 색인 완료")
            st.info("이제 '🔎 검색' 메뉴나 우측 하단 🤖 챗봇에서 이 문서를 찾아보세요.")
        else:
            st.error(f"실패 {r.status_code}: {r.text}")

elif st.session_state.page == "se":
    st.title("🔎 검색")
    st.caption("🔎 **검색**(지금 화면): 키워드로 관련 문장을 **찾아** 목록으로 보여줘요.  예) `매출`, `실습 환경`")
    st.caption("🤖 **AI 도우미**(우측 하단 버튼): 물어보면 **AI가 답을 정리**해 줘요.  예) `매출 어때?`, `.md 파일 몇 개?`")

    # 1) 검색 방식 (버튼) — 검색어보다 위
    b1, b2, _ = st.columns([1.5, 1.5, 3])
    if b1.button(
        "🔀 스마트 검색", use_container_width=True,
        type="primary" if st.session_state.search_mode == "hybrid" else "secondary",
    ):
        st.session_state.search_mode = "hybrid"
        st.session_state.active_q = ""       # 모드 바꾸면 이전 검색어·미리보기 초기화
        st.session_state.preview = None
        st.rerun()
    if b2.button(
        "🔤 키워드 검색", use_container_width=True,
        type="primary" if st.session_state.search_mode == "bm25" else "secondary",
    ):
        st.session_state.search_mode = "bm25"
        st.session_state.active_q = ""
        st.session_state.preview = None
        st.rerun()
    mode = st.session_state.search_mode
    with st.container(border=True):
        if mode == "hybrid":
            st.markdown("🔀 **스마트 검색** — 뜻·문맥으로 찾아요. 질문처럼 물어봐도 되고, 단어가 안 겹쳐도 매칭돼요.")
            st.caption("예) `돈 얼마 벌었어?` → ‘돈’이란 단어가 없어도 **매출** 관련 문장을 찾아냄")
        else:
            st.markdown("🔤 **키워드 검색** — 입력한 단어가 *그대로* 든 문장만. 정확한 용어·파일명에 강해요.")
            st.caption("예) `매출` → **‘매출’이 그대로 든** 문장만 (동의어·오타는 못 잡음)")
        st.markdown(
            "📋 **결과 = 검색어가 든 문장(하이라이트 강조) + 파일명 목록.** "
            "각 결과의 **📄 미리보기**로 그 문서 전체를 볼 수 있어요."
        )
        st.caption("💬 정리된 ‘답’이 필요하면 검색이 아니라 → 🤖 AI 도우미  ·  🔍 검색 또는 Enter로 실행")

    # 2) 검색어 + 검색 버튼 (버튼 또는 Enter로 검색)
    with st.form("search_form"):
        c1, c2 = st.columns([5, 1])
        typed = c1.text_input(
            "검색어",
            label_visibility="collapsed",
            placeholder="예: 매출, 실습 환경, 회의 일정",
            value=st.session_state.get("active_q", ""),
        )
        if c2.form_submit_button("🔍 검색", use_container_width=True, type="primary"):
            st.session_state.active_q = typed.strip()
    q = st.session_state.get("active_q", "")
    if q:
        r = requests.get(
            f"{API}/search",
            params={"q": q, "mode": mode, "size": 10},
            headers=_api_headers(),
        )
        if not r.ok:
            st.error(f"{r.status_code}: {r.text}")
        else:
            hits = r.json()["results"]
            if hits:
                fmt_options = extract_formats(hits)
                dept_options = extract_departments(hits)
                fc1, fc2 = st.columns([1, 1])
                with fc1:
                    if hasattr(st, "pills"):
                        selected_fmt = st.pills(
                            "🗂️ 파일 형식",
                            options=fmt_options,
                            default=ALL_FORMATS,
                            format_func=lambda x: x if x in (ALL_FORMATS, UNKNOWN_FORMAT) else f".{x.upper()}",
                            key="search_format_filter",
                        ) or ALL_FORMATS
                    else:
                        selected_fmt = st.selectbox(
                            "🗂️ 파일 형식",
                            options=fmt_options,
                            index=0,
                            key="search_format_filter",
                        )
                with fc2:
                    if hasattr(st, "pills"):
                        selected_dept = st.pills(
                            "🏢 부서 필터 (RBAC/ACL)",
                            options=dept_options,
                            default=ALL_DEPARTMENTS,
                            key="search_dept_filter",
                        ) or ALL_DEPARTMENTS
                    else:
                        selected_dept = st.selectbox(
                            "🏢 부서 필터 (RBAC/ACL)",
                            options=dept_options,
                            index=0,
                            key="search_dept_filter",
                        )
                filtered_hits = filter_hits(
                    hits,
                    department=selected_dept,
                    file_format=selected_fmt,
                )
                st.markdown(
                    render_filter_chip_bar_html(
                        active_department=selected_dept,
                        active_format=selected_fmt,
                        filtered_count=len(filtered_hits),
                        total_count=len(hits),
                    ),
                    unsafe_allow_html=True,
                )
                if filtered_hits:
                    render_search_results(filtered_hits, q)
                else:
                    st.info(
                        f"선택한 필터(형식 `{selected_fmt}` · 부서 `{selected_dept}`)에 해당하는 검색 결과가 없습니다."
                    )
            else:
                st.info("검색 결과가 없습니다. 다른 단어로 시도하거나 '🔀 스마트 검색'을 써보세요.")

elif st.session_state.page == "do":
    st.title("📄 문서 목록")
    st.caption("업로드된 문서를 확인·삭제하고, 아래에서 내용을 미리봅니다.")
    r = requests.get(f"{API}/documents", headers=_api_headers())
    if not r.ok:
        st.error(f"{r.status_code}: {r.text}")
    else:
        docs = sorted(
            r.json()["documents"],
            key=lambda d: unicodedata.normalize("NFC", d["filename"]).lower(),
        )  # 대소문자 무시(ABC) + 한글(NFC) 가나다 오름차순
        if not docs:
            st.info(f"아직 색인된 문서가 없습니다. {_ADD_HINT}")
        else:
            st.caption(f"총 {len(docs)}개 문서 · ↕ 목록 안에서 스크롤 · 삭제해도 아래에서 복구 가능")

            # 문서 목록 — 고정 높이 스크롤 박스(약 20개 보이고 나머지는 마우스 스크롤)
            with st.container(height=560, border=True, key="doclist"):
                for d in docs:
                    c1, c2, c3 = st.columns([5, 1, 1])
                    c1.markdown(f"📄 {d['filename']}  ·  청크 {d['chunk_count']}")
                    if c2.button("👁️ 미리보기", key=f"prev_{d['filename']}", use_container_width=True):
                        st.session_state.preview = d["filename"]
                        st.rerun()
                    if c3.button("🗑️ 목록 삭제", key=f"del_{d['filename']}", use_container_width=True):
                        # 복구용으로 청크 텍스트를 세션에 보관한 뒤 삭제(최근 10건)
                        pr = requests.get(
                            f"{API}/document/{quote(d['filename'], safe='/')}",
                            headers=_api_headers(),
                        )
                        backed_up = pr.ok
                        if backed_up:
                            doc_data = pr.json()
                            texts = [c["text"] for c in doc_data["chunks"]]
                            st.session_state.trash = (
                                [
                                    {
                                        "filename": d["filename"],
                                        "texts": texts,
                                        "department": doc_data.get("department"),
                                        "access_roles": doc_data.get("access_roles"),
                                    }
                                ]
                                + st.session_state.get("trash", [])
                            )[:10]
                        requests.delete(
                            f"{API}/document/{quote(d['filename'], safe='/')}",
                            headers=_api_headers(),
                        )
                        if st.session_state.get("preview") == d["filename"]:
                            st.session_state.preview = None  # 미리보던 문서 삭제 시 닫기
                        st.toast(
                            f"삭제됨: {d['filename']}"
                            + (" (복구 가능)" if backed_up else " (백업 실패 — 복구 불가)")
                        )
                        st.rerun()

            # 복구 버튼 — 목록 박스 우측 하단에 항상 표시, 클릭 시 팝업(복구 리스트)
            trash = st.session_state.get("trash", [])
            _, rcol = st.columns([3, 1])
            if rcol.button(f"↩️ 삭제 복구 ({len(trash)})", use_container_width=True):
                _restore_dialog()

            # 미리보기 — 목록에서 👁️ 누른 문서를 박스(스크롤)로 표시
            sel = st.session_state.get("preview")
            if sel:
                head, close = st.columns([5, 1])
                head.subheader(f"👁️ 미리보기 {sel}")
                if close.button("✖ 미리보기 닫기", use_container_width=True):
                    st.session_state.preview = None
                    st.rerun()
                pr = requests.get(
                    f"{API}/document/{quote(sel, safe='/')}",
                    headers=_api_headers(),
                )
                if pr.ok:
                    with st.container(height=420, border=True, key="docpreview"):
                        render_hits(pr.json()["chunks"])

# ─────────────────────── 우측 하단 카카오톡식 AI 챗봇 ───────────────────────
if st.button("✖" if st.session_state.chat_open else "🤖", key="chat_fab", help="AI 도우미"):
    st.session_state.chat_open = not st.session_state.chat_open
    st.rerun()

if st.session_state.chat_open:
    with st.container(key="chat_panel"):
        components.html(
            _CHAT_STYLE
            + build_chat_html(st.session_state.chat_history, st.session_state.chat_pending)
            + _CHAT_SCROLL,
            height=620,
            scrolling=False,
        )
        with st.form("chat_form", clear_on_submit=True):
            c1, c2 = st.columns([4, 1])
            msg = c1.text_input(
                "메시지", label_visibility="collapsed", placeholder="무엇이든 물어보세요…"
            )
            sent = c2.form_submit_button("전송", use_container_width=True)

        # 1) 전송 즉시: 내 메시지를 화면에 올리고 rerun (답은 다음 실행에서)
        if sent and msg.strip():
            st.session_state.chat_history.append(
                {"role": "user", "text": msg.strip(), "ts": datetime.now()}
            )
            st.session_state.chat_pending = msg.strip()
            st.rerun()

        # 2) 대기 중인 질문이 있으면 SSE 스트리밍(/ask/stream)으로 답을 받아 붙인다
        if st.session_state.chat_pending:
            question = st.session_state.chat_pending
            stream_placeholder = st.empty()
            try:
                recent_turns = [
                    {"role": h["role"], "text": h["text"]}
                    for h in st.session_state.chat_history[:-1][-6:]
                    if h.get("role") in ("user", "assistant") and h.get("text")
                ]
                ask_params: dict[str, object] = {"q": question, "size": 5}
                if recent_turns:
                    ask_params["history"] = json.dumps(recent_turns, ensure_ascii=False)
                with requests.get(
                    f"{API}/ask/stream",
                    params=ask_params,
                    headers=_api_headers(),
                    stream=True,
                    timeout=180,
                ) as r:
                    if r.ok:
                        ev_name = None
                        tokens: list[str] = []
                        done_payload: dict | None = None
                        err_msg: str | None = None
                        sources_payload: dict = {"files": [], "sources": []}
                        for raw in r.iter_lines(decode_unicode=True):
                            if raw is None:
                                continue
                            line = raw.strip()
                            if not line:
                                ev_name = None
                                continue
                            if line.startswith("event:"):
                                ev_name = line[6:].strip()
                            elif line.startswith("data:"):
                                payload = json.loads(line[5:].strip())
                                if ev_name == "sources":
                                    sources_payload = payload
                                elif ev_name == "token":
                                    tokens.append(payload.get("delta", ""))
                                    stream_placeholder.markdown(
                                        f"**🤖 응답 생성 중…**\n\n{''.join(tokens)}▌"
                                    )
                                elif ev_name == "done":
                                    done_payload = payload
                                elif ev_name == "error":
                                    err_msg = payload.get("message", "스트리밍 오류")
                        if err_msg:
                            st.session_state.chat_history.append(
                                {"role": "assistant", "text": f"⚠️ {err_msg}", "ts": datetime.now()}
                            )
                        elif done_payload is not None:
                            st.session_state.chat_history.append(
                                {
                                    "role": "assistant",
                                    "query": question,
                                    "rewritten_query": done_payload.get("rewritten_query"),
                                    "text": done_payload.get("answer", "".join(tokens)),
                                    "sources": done_payload.get("sources", sources_payload.get("sources", [])),
                                    "files": done_payload.get("files", sources_payload.get("files", [])),
                                    "citations": done_payload.get("citations", []),
                                    "ts": datetime.now(),
                                }
                            )
                        else:
                            st.session_state.chat_history.append(
                                {
                                    "role": "assistant",
                                    "query": question,
                                    "text": "".join(tokens).strip() or "응답이 비어 있습니다.",
                                    "sources": sources_payload.get("sources", []),
                                    "files": sources_payload.get("files", []),
                                    "citations": [],
                                    "ts": datetime.now(),
                                }
                            )
                    else:
                        st.session_state.chat_history.append(
                            {
                                "role": "assistant",
                                "text": f"⚠️ 오류 {r.status_code} — Ollama가 켜져 있나요?",
                                "ts": datetime.now(),
                            }
                        )
            except Exception as exc:  # noqa: BLE001
                st.session_state.chat_history.append(
                    {"role": "assistant", "text": f"⚠️ 연결 실패: {exc}", "ts": datetime.now()}
                )
            finally:
                stream_placeholder.empty()
            st.session_state.chat_pending = None
            st.rerun()
