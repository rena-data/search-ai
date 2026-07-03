"""DoXA Streamlit UI — FastAPI 백엔드를 호출하는 사용자 화면.

- 왼쪽 사이드바: 텍스트 클릭형 메뉴(업로드 / 검색 / 문서)
- 우측 하단 🤖 버튼 → 카카오톡식 챗봇 창(내 메시지 즉시 표시 후 백그라운드로 답 생성)
- 챗봇 말풍선은 색을 직접 지정해 다크/라이트 어느 테마에서도 잘 보인다.

실행:  API(uvicorn) + ES/Ollama가 켜진 상태에서
       streamlit run ui/streamlit_app.py
"""

from __future__ import annotations

import html
import os
from urllib.parse import quote

import requests
import streamlit as st

API = os.getenv("DOXA_API_URL", "http://localhost:8000")

st.set_page_config(page_title="DoXA 검색", page_icon="🔎", layout="wide")

# ponytail: Streamlit 내부 클래스(.st-key-*, [data-testid], kind=)에 CSS를 얹는다.
# 버전이 이 훅을 바꾸면 위젯이 본문에 인라인으로 뜬다(기능은 유지).
st.markdown(
    """
    <style>
    /* 사이드바 메뉴: 텍스트 클릭형 (활성=빨강 pill, 나머지=투명 링크) */
    section[data-testid="stSidebar"] .stButton>button{ justify-content:flex-start; text-align:left; }
    section[data-testid="stSidebar"] button[kind="secondary"]{ border-color:transparent; background:transparent; font-weight:500; }
    section[data-testid="stSidebar"] button[kind="secondary"]:hover{ background:rgba(128,128,128,.14); }

    /* 떠 있는 AI 버튼 */
    .st-key-chat_fab{ position:fixed; bottom:24px; right:28px; z-index:1001; }
    .st-key-chat_fab button{ width:60px; height:60px; border-radius:50%; font-size:27px;
        background:#ff4b4b !important; color:#fff !important; border:none !important;
        box-shadow:0 5px 16px rgba(255,75,75,.45); }

    /* 챗봇 카드 (카카오톡 느낌, 색 직접 지정 → 테마 무관 가독) */
    .st-key-chat_panel{ position:fixed; bottom:96px; right:28px; width:390px; z-index:1000;
        background:#b2c7d9; border:1px solid rgba(0,0,0,.18); border-radius:16px;
        box-shadow:0 14px 44px rgba(0,0,0,.42); padding:0; overflow:hidden; }
    .st-key-chat_panel [data-testid="stVerticalBlock"]{ gap:0; }
    .st-key-chat_panel [data-testid="stForm"]{ background:transparent; border:none; padding:8px 10px; }

    .kk-hd{ background:#9bb3c9; color:#1a1a1a; font-weight:700; padding:12px 15px;
        display:flex; align-items:center; gap:8px; font-size:15px; }
    .kk-dot{ width:8px; height:8px; border-radius:50%; background:#25c366; }
    .kk-msgs{ height:min(60vh,520px); overflow-y:auto; padding:14px 12px;
        display:flex; flex-direction:column; gap:9px; }
    .kk-row{ display:flex; align-items:flex-end; gap:7px; }
    .kk-row.me{ flex-direction:row-reverse; }
    .kk-av{ width:30px; height:30px; flex:0 0 30px; border-radius:11px; background:#fff;
        display:grid; place-items:center; font-size:16px; }
    .kk-bub{ max-width:74%; padding:9px 12px; border-radius:14px; font-size:14px; line-height:1.45;
        word-break:break-word; color:#1a1a1a; }
    .kk-bub.bot{ background:#fff; border-top-left-radius:4px; }
    .kk-bub.me{ background:#fee500; border-top-right-radius:4px; }
    .kk-typing{ color:#888; letter-spacing:3px; }
    .kk-src{ margin-top:7px; font-size:12px; }
    .kk-src summary{ cursor:pointer; color:#1f7a4d; }
    .kk-si{ margin-top:4px; color:#333; }
    .kk-si b{ color:#111; }
    @media (prefers-reduced-motion:reduce){ *{ transition:none !important; } }
    </style>
    """,
    unsafe_allow_html=True,
)

st.session_state.setdefault("page", "up")
st.session_state.setdefault("chat_open", False)
st.session_state.setdefault("chat_history", [])   # [{"role","text","sources"?}]
st.session_state.setdefault("chat_pending", None)

PAGES = {"up": "📤 업로드", "se": "🔎 검색", "do": "📄 문서"}


def render_hits(hits: list[dict]) -> None:
    for h in hits:
        score = f"{h['score']:.3f}" if h.get("score") is not None else "-"
        st.markdown(f"**📄 {h['filename']}**  ·  score `{score}`")
        st.write(h["text"])
        st.divider()


def build_chat_html(history: list[dict], pending: str | None) -> str:
    parts = [
        '<div class="kk-hd"><span class="kk-dot"></span>🤖 DoXA 도우미</div>',
        '<div class="kk-msgs">',
        '<div class="kk-row bot"><div class="kk-av">🤖</div>'
        '<div class="kk-bub bot">무엇을 도와드릴까요?</div></div>',
    ]
    for m in history:
        text = html.escape(m["text"]).replace("\n", "<br>")
        if m["role"] == "user":
            parts.append(f'<div class="kk-row me"><div class="kk-bub me">{text}</div></div>')
        else:
            files_html = ""
            if m.get("files"):
                fitems = "".join(
                    f'<div class="kk-si"><b>📄 {html.escape(f["filename"])}</b> · 매칭 {f["matches"]}건</div>'
                    for f in m["files"]
                )
                files_html = (
                    f'<details class="kk-src" open><summary>📁 관련 파일 {len(m["files"])}개</summary>'
                    f"{fitems}</details>"
                )
            src = ""
            if m.get("sources"):
                items = "".join(
                    f'<div class="kk-si"><b>{html.escape(s["filename"])}</b> · '
                    f'{html.escape(s["text"][:70])}…</div>'
                    for s in m["sources"]
                )
                src = f'<details class="kk-src"><summary>📎 근거 {len(m["sources"])}건</summary>{items}</details>'
            parts.append(
                f'<div class="kk-row bot"><div class="kk-av">🤖</div>'
                f'<div class="kk-bub bot">{text}{files_html}{src}</div></div>'
            )
    if pending:
        parts.append(
            '<div class="kk-row bot"><div class="kk-av">🤖</div>'
            '<div class="kk-bub bot kk-typing">● ● ●</div></div>'
        )
    parts.append("</div>")
    return "".join(parts)


# ─────────────────────────── 사이드바 (텍스트 클릭 메뉴) ───────────────────────────
st.sidebar.title("🔎 DoXA")
st.sidebar.caption("Enterprise AI Search")
for key, label in PAGES.items():
    if st.sidebar.button(
        label,
        key=f"nav_{key}",
        use_container_width=True,
        type="primary" if st.session_state.page == key else "secondary",
    ):
        st.session_state.page = key
        st.rerun()
st.sidebar.divider()
st.sidebar.caption(f"API: {API}")
st.sidebar.caption("우측 하단 🤖 를 눌러 AI에게 질문하세요.")

# ─────────────────────────── 메인 화면 ───────────────────────────
if st.session_state.page == "up":
    st.title("📤 문서 업로드")
    st.caption("올리면 파싱 → OCR → 전처리 → 청킹 → 임베딩 → 색인이 자동 실행됩니다.")
    f = st.file_uploader(
        "파일 선택", type=["pdf", "docx", "pptx", "xlsx", "png", "jpg", "jpeg"]
    )
    if f and st.button("업로드", type="primary"):
        with st.spinner("색인 중..."):
            r = requests.post(f"{API}/upload", files={"file": (f.name, f.getvalue())})
        if r.ok:
            d = r.json()
            st.success(f"✅ {d['filename']} ({d['filetype']}) — 청크 {d['chunks']}개 색인 완료")
        else:
            st.error(f"실패 {r.status_code}: {r.text}")

elif st.session_state.page == "se":
    st.title("🔎 검색")
    q = st.text_input("검색어", key="search_q")
    mode = st.radio(
        "방식", ["hybrid", "bm25"], horizontal=True, help="hybrid=키워드+의미 · bm25=키워드"
    )
    if q:
        r = requests.get(f"{API}/search", params={"q": q, "mode": mode, "size": 10})
        if r.ok:
            hits = r.json()["results"]
            st.caption(f"결과 {len(hits)}건")
            render_hits(hits)
        else:
            st.error(f"{r.status_code}: {r.text}")

elif st.session_state.page == "do":
    st.title("📄 문서 목록")
    st.caption("업로드된 문서를 확인·삭제하고, 아래에서 내용을 미리봅니다.")
    r = requests.get(f"{API}/documents")
    if not r.ok:
        st.error(f"{r.status_code}: {r.text}")
    else:
        docs = r.json()["documents"]
        if not docs:
            st.info("아직 업로드된 문서가 없습니다. '📤 업로드' 메뉴에서 파일을 올려보세요.")
        else:
            st.caption(f"총 {len(docs)}개 문서")
            for d in docs:
                c1, c2 = st.columns([5, 1])
                c1.markdown(f"**📄 {d['filename']}**  ·  청크 {d['chunks']}개")
                if c2.button("🗑️ 삭제", key=f"del_{d['filename']}", use_container_width=True):
                    requests.delete(f"{API}/document/{quote(d['filename'], safe='')}")
                    st.toast(f"삭제됨: {d['filename']}")
                    st.rerun()
            st.divider()
            sel = st.selectbox("미리보기할 문서", ["—"] + [d["filename"] for d in docs])
            if sel and sel != "—":
                pr = requests.get(f"{API}/document/{quote(sel, safe='')}")
                if pr.ok:
                    render_hits(pr.json()["chunks"])

# ─────────────────────── 우측 하단 카카오톡식 AI 챗봇 ───────────────────────
if st.button("✖" if st.session_state.chat_open else "🤖", key="chat_fab", help="AI 도우미"):
    st.session_state.chat_open = not st.session_state.chat_open
    st.rerun()

if st.session_state.chat_open:
    with st.container(key="chat_panel"):
        st.markdown(
            build_chat_html(st.session_state.chat_history, st.session_state.chat_pending),
            unsafe_allow_html=True,
        )
        with st.form("chat_form", clear_on_submit=True):
            c1, c2 = st.columns([4, 1])
            msg = c1.text_input(
                "메시지", label_visibility="collapsed", placeholder="무엇이든 물어보세요…"
            )
            sent = c2.form_submit_button("전송", use_container_width=True)

        # 1) 전송 즉시: 내 메시지를 화면에 올리고 rerun (답은 다음 실행에서)
        if sent and msg.strip():
            st.session_state.chat_history.append({"role": "user", "text": msg.strip()})
            st.session_state.chat_pending = msg.strip()
            st.rerun()

        # 2) 대기 중인 질문이 있으면 백그라운드로 답을 받아 붙인다
        if st.session_state.chat_pending:
            question = st.session_state.chat_pending
            try:
                r = requests.get(f"{API}/ask", params={"q": question, "size": 5}, timeout=180)
                if r.ok:
                    d = r.json()
                    st.session_state.chat_history.append(
                        {
                            "role": "assistant",
                            "text": d["answer"],
                            "sources": d["sources"],
                            "files": d.get("files", []),
                        }
                    )
                else:
                    st.session_state.chat_history.append(
                        {"role": "assistant", "text": f"⚠️ 오류 {r.status_code} — Ollama가 켜져 있나요?"}
                    )
            except Exception as exc:  # noqa: BLE001
                st.session_state.chat_history.append(
                    {"role": "assistant", "text": f"⚠️ 연결 실패: {exc}"}
                )
            st.session_state.chat_pending = None
            st.rerun()
