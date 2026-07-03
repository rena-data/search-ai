"""DoXA Streamlit UI — FastAPI 백엔드를 호출하는 사용자 화면.

실행:  API(uvicorn)와 ES/Ollama가 켜진 상태에서
       streamlit run ui/streamlit_app.py

UI는 백엔드 API를 HTTP로 호출만 한다(doxa 내부를 직접 import하지 않음) → 관심사 분리.
"""

from __future__ import annotations

import os

import requests
import streamlit as st

API = os.getenv("DOXA_API_URL", "http://localhost:8000")

st.set_page_config(page_title="DoXA 검색", page_icon="🔎", layout="wide")
st.title("🔎 DoXA — Enterprise AI Search")
st.caption(f"백엔드 API: {API}")

tab_upload, tab_search, tab_ask, tab_docs = st.tabs(
    ["📤 업로드", "🔎 검색", "🤖 AI 답변", "📄 문서"]
)


def _hits(hits: list[dict]) -> None:
    for h in hits:
        score = f"{h['score']:.3f}" if h.get("score") is not None else "-"
        st.markdown(f"**📄 {h['filename']}**  ·  score `{score}`")
        st.write(h["text"])
        st.divider()


with tab_upload:
    st.subheader("문서 업로드 → 자동 색인")
    st.caption("올리면 파싱 → OCR → 전처리 → 청킹 → 임베딩 → 색인이 자동으로 실행됩니다.")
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

with tab_search:
    st.subheader("검색")
    q = st.text_input("검색어", key="search_q")
    mode = st.radio("방식", ["hybrid", "bm25"], horizontal=True,
                    help="hybrid=키워드+의미 · bm25=키워드")
    if q:
        r = requests.get(f"{API}/search", params={"q": q, "mode": mode, "size": 10})
        if r.ok:
            hits = r.json()["results"]
            st.caption(f"결과 {len(hits)}건")
            _hits(hits)
        else:
            st.error(f"{r.status_code}: {r.text}")

with tab_ask:
    st.subheader("AI에게 질문 (문서 근거 기반 RAG)")
    question = st.text_input("질문", key="ask_q")
    if question and st.button("질문하기", type="primary"):
        with st.spinner("검색 + AI 답변 생성 중..."):
            r = requests.get(f"{API}/ask", params={"q": question, "size": 5})
        if r.ok:
            d = r.json()
            st.markdown("### 💬 답변")
            st.info(d["answer"])
            with st.expander(f"📎 근거 {len(d['sources'])}건 보기"):
                _hits(d["sources"])
        else:
            st.error(f"{r.status_code}: {r.text}\n\nOllama가 켜져 있는지 확인하세요.")

with tab_docs:
    st.subheader("문서 미리보기 · 삭제")
    fn = st.text_input("파일명 (예: sample.docx)", key="doc_fn")
    if fn:
        r = requests.get(f"{API}/document/{fn}")
        if r.ok:
            d = r.json()
            st.caption(f"청크 {d['chunk_count']}개")
            _hits(d["chunks"])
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
