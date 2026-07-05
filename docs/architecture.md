# DoXA — 시스템 아키텍처

## 1. 목표
사내 문서(PDF/Word/PPT/Excel/CSV/HWP/Jupyter/TXT/이미지)를 폴더 색인 또는 업로드하면 **파싱 → OCR → 전처리 → 청킹 →
임베딩 → 색인**을 거쳐 검색 가능한 상태로 만들고, 질의에 대해 **검색 + LLM(RAG)**으로
근거 있는 답변을 제공한다.

## 2. 설계 원칙
- **실용적 Clean Architecture(레이어드)**: 바깥(전달)에서 안(도메인)으로 의존이 흐른다.
- **포트-어댑터는 교체 지점이 실제로 2개 이상인 곳에만** 둔다(투기적 추상화 금지, YAGNI).
  - 파서(포맷별), OCR(Tesseract↔PaddleOCR), 임베딩(로컬↔OpenAI), LLM(Ollama↔OpenAI).
- **설정은 환경으로**(12-factor), **타입은 Pydantic으로** 경계에서 강제.
- **비용 0**: 기본 경로는 전부 로컬/무료. 유료 경로(OpenAI)는 인터페이스 뒤 선택 구현.

## 3. 레이어
```
┌─────────────────────────────────────────────────────────────┐
│ delivery   doxa/api        FastAPI 라우터 · 미들웨어 · 예외핸들러  │
│ contract   doxa/schemas    Pydantic DTO (요청/응답 계약)          │
│ use-case   doxa/services   오케스트레이션 (ingest·search)         │  ✅ Sprint 6
│ adapter    doxa/parsers    포맷별 파서 10종 (ABC + 구현)          │  ✅ Sprint 2·확장
│            doxa/ocr        OCR 엔진 (Tesseract, concrete)         │  ✅ Sprint 3
│            doxa/embedding  임베딩 (ko-sroberta, 로컬)              │  ✅ Sprint 5
│            doxa/search     Elasticsearch 색인/검색                │  ✅ Sprint 5
│            doxa/llm        LLM (Ollama, 로컬)                     │  ✅ Sprint 7
│ models     doxa/models     Document · Chunk 등 핵심 모델/엔티티     │  ✅ Sprint 2
│ cross      doxa/core       config · logging · exceptions          │  ✅ Sprint 1
└─────────────────────────────────────────────────────────────┘
```
> Sprint 1에서는 `api`·`core`·`schemas`만 구현. 나머지는 해당 Phase Sprint에서 추가한다.

## 4. 데이터 흐름 (인덱싱 & 질의)
```mermaid
flowchart TD
    U[사용자] --> ST[Streamlit]
    ST --> API[FastAPI]

    subgraph Ingest [색인 파이프라인]
      API --> P[Parser]
      P --> O[OCR]
      O --> C[Text Cleaning]
      C --> CH[Chunking]
      CH --> E[Embedding · ko-sroberta]
      E --> ES[(Elasticsearch)]
    end

    subgraph Query [질의/RAG]
      API --> R[후보 Retrieval · BM25+Vector RRF]
      ES --> R
      R --> RR[Cross-encoder 재랭킹]
      RR --> PR[Prompt 생성]
      PR --> LLM[LLM · Ollama]
      LLM --> A[AI Answer]
    end
    A --> ST
```

## 5. 기술 스택 (요약)
FastAPI · Streamlit · Elasticsearch 8.x(nori) · PyMuPDF · python-docx/pptx · openpyxl · olefile(HWP) ·
Tesseract(→ PaddleOCR) · SentenceTransformers(ko-sroberta) · Ollama(→ OpenAI 선택) · Docker.
결정 근거는 [ADR-0001](adr-0001-tech-stack-selection.md) 참조.

## 6. 실행 (Sprint 1 기준)
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
uvicorn doxa.main:app --reload   # http://localhost:8000/health
```
