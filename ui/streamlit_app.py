"""DoXA Streamlit UI — FastAPI 백엔드를 호출하는 사용자 화면.

레이아웃:
- 왼쪽 사이드바: 업로드 / 검색 / 문서 메뉴
- 우측 하단: 떠 있는 🤖 버튼 → 클릭 시 챗봇 형식으로 AI 답변(RAG)

실행:  API(uvicorn) + ES/Ollama가 켜진 상태에서
       streamlit run ui/streamlit_app.py

UI는 백엔드 API를 HTTP로만 호출한다(doxa 내부 미import) → 관심사 분리.
"""

from __future__ import annotations

import os

import requests
import streamlit as st

API = os.getenv("DOXA_API_URL", "http://localhost:8000")

st.set_page_config(page_title="DoXA 검색", page_icon="🔎", layout="wide")

# 떠 있는 챗봇 버튼/패널 스타일.
# ponytail: Streamlit의 `.st-key-<key>` 클래스에 CSS를 얹어 고정 배치한다.
# 버전이 이 클래스를 바꾸면 위젯이 그냥 본문에 인라인으로 뜬다(기능은 유지).
st.markdown(
    """
    <style>
    .st-key-chat_fab { position: fixed; bottom: 24px; right: 28px; z-index: 1001; }
    .st-key-chat_fab button {
        width: 60px; height: 60px; border-radius: 50%; font-size: 26px;
        box-shadow: 0 4px 14px rgba(0,0,0,.28);
    }
    .st-key-chat_panel {
        position: fixed; bottom: 96px; right: 28px; width: 372px; max-height: 66vh;
        overflow-y: auto; background: var(--background-color, #fff);
        border: 1px solid rgba(0,0,0,.12); border-radius: 16px;
        box-shadow: 0 8px 30px rgba(0,0,0,.18); padding: 14px 16px; z-index: 1000;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.session_state.setdefault("chat_open", False)
st.session_state.setdefault("chat_history", [])  # [(role, text, sources)]


def render_hits(hits: list[dict]) -> None:
    for h in hits:
        score = f"{h['score']:.3f}" if h.get("score") is not None else "-"
        st.markdown(f"**📄 {h['filename']}**  ·  score `{score}`")
        st.write(h["text"])
        st.divider()


# ─────────────────────────── 사이드바 메뉴 ───────────────────────────
st.sidebar.title("🔎 DoXA")
st.sidebar.caption("Enterprise AI Search")
page = st.sidebar.radio(
    "메뉴", ["📤 업로드", "🔎 검색", "📄 문서"], label_visibility="collapsed"
)
st.sidebar.divider()
st.sidebar.caption(f"API: {API}")
st.sidebar.caption("우측 하단 🤖 를 눌러 AI에게 질문하세요.")

# ─────────────────────────── 메인 화면 ───────────────────────────
if page == "📤 업로드":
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

elif page == "🔎 검색":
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

elif page == "📄 문서":
    st.title("📄 문서 미리보기 · 삭제")
    fn = st.text_input("파일명 (예: sample.docx)", key="doc_fn")
    if fn:
        r = requests.get(f"{API}/document/{fn}")
        if r.ok:
            d = r.json()
            st.caption(f"청크 {d['chunk_count']}개")
            render_hits(d["chunks"])
            if st.button("🗑️ 이 문서 삭제"):
                dr = requests.delete(f"{API}/document/{fn}")
                if dr.ok:
                    st.success(f"삭제됨: {dr.json().get('deleted')}개 청크")
                else:
                    st.error(dr.text)
        elif r.status_code == 404:
            st.warning("해당 문서를 찾을 수 없습니다.")
        else:
            st.error(f"{r.status_code}: {r.text}")

# ─────────────────────── 우측 하단 떠 있는 AI 챗봇 ───────────────────────
if st.button("✖" if st.session_state.chat_open else "🤖", key="chat_fab", help="AI 도우미"):
    st.session_state.chat_open = not st.session_state.chat_open

if st.session_state.chat_open:
    with st.container(key="chat_panel"):
        st.markdown("#### 🤖 DoXA 도우미")
        with st.chat_message("assistant", avatar="🤖"):
            st.write("무엇을 도와드릴까요?")
        for role, text, sources in st.session_state.chat_history:
            with st.chat_message(role, avatar="🤖" if role == "assistant" else "🧑"):
                st.write(text)
                if sources:
                    with st.expander(f"근거 {len(sources)}건"):
                        for s in sources:
                            st.markdown(f"**{s['filename']}**")
                            st.caption(s["text"])
        with st.form("chat_form", clear_on_submit=True):
            msg = st.text_input(
                "메시지", label_visibility="collapsed", placeholder="무엇이든 물어보세요…"
            )
            sent = st.form_submit_button("보내기", use_container_width=True)
        if sent and msg.strip():
            st.session_state.chat_history.append(("user", msg, None))
            try:
                r = requests.get(f"{API}/ask", params={"q": msg, "size": 5}, timeout=180)
                if r.ok:
                    d = r.json()
                    st.session_state.chat_history.append(
                        ("assistant", d["answer"], d["sources"])
                    )
                else:
                    st.session_state.chat_history.append(
                        ("assistant", f"⚠️ 오류 {r.status_code} — Ollama가 켜져 있나요?", None)
                    )
            except Exception as exc:  # noqa: BLE001
                st.session_state.chat_history.append(("assistant", f"⚠️ 연결 실패: {exc}", None))
            st.rerun()
