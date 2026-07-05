# 🔎 DoXA — Enterprise AI Search

[![CI](https://github.com/rena-data/search-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/rena-data/search-ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/)

사내 문서(PDF · Word · PPT · Excel · CSV · Markdown · HWP · Jupyter · TXT · 이미지)를 **폴더 색인 또는 업로드**하면
**OCR · 파싱 · 임베딩**을 거쳐 **검색 + AI(RAG) 답변**을 제공하는 엔터프라이즈 문서 검색 시스템.

> 📌 개인 학습/포트폴리오 프로젝트 · **전 구간 로컬/무료(비용 0)** · 온프레미스(데이터 외부 유출 0) 지향.

**주요 기능:** 10개 포맷 파서(Jupyter·TXT 포함) · 스캔 OCR(한글, 전처리 개선) · 하이브리드(키워드+의미) 검색 ·
RAG 챗봇(내용 답변 + 파일 개수/목록 질의) · 폴더 자동 색인(증분·삭제 동기화·**내용 중복 방지**) · 대시보드 · 로그인 · 문서 삭제/복구

## 🖼️ 화면
| 대시보드 | 문서 목록 · 미리보기 | AI 답변(RAG) |
|:---:|:---:|:---:|
| ![대시보드](docs/screenshots/dashboard.png) | ![문서 목록](docs/screenshots/documents.png) | ![RAG 답변](docs/screenshots/chat.png) |

> 파일명 등 개인정보는 마스킹한 실제 실행 화면입니다.

---

## 🎯 왜 이 프로젝트인가 (학습 동기)
Python 자동화·Streamlit 경험은 있지만 **OCR · Elasticsearch · Document Parser · RAG**는
직접 다뤄본 적이 없었다. 이 네 가지는 실무 엔터프라이즈 검색 시스템의 핵심인데, 튜토리얼만으로는
"왜 이렇게 설계하는지"가 잡히지 않았다.

그래서 **실제 사내 문서 검색 시스템을 처음부터 끝까지** 직접 만들어 보며 배운다:

| 배우려는 것 | 이 프로젝트에서 다루는 방식 |
|---|---|
| **Document Parser** | 10개 포맷(PDF/DOCX/PPTX/XLSX/CSV/MD/TXT/HWP/IPYNB/이미지) 파서를 인터페이스로 추상화 |
| **OCR** | 이미지/스캔 PDF에서 텍스트 추출(흑백·대비·업스케일 전처리로 인식률 향상) + 후처리 |
| **Elasticsearch** | 인덱스 매핑, BM25 + 벡터 하이브리드 검색 |
| **RAG** | 검색 → Top-K → 프롬프트 → LLM → 근거 있는 답변 |
| **실무 엔지니어링** | Clean Architecture, 타입/Pydantic, 로깅, 테스트, Docker, CI |

각 단계를 **Sprint 단위**로 진행하며, 개념 → 설계 → 구현 → 리뷰 → 테스트 → 회고 순으로 기록한다.

---

## 🧩 어떤 프로젝트인가 (개요)
문서를 넣으면 검색 가능한 상태로 만드는 **색인 파이프라인**과, 질문에 근거를 들어 답하는
**RAG 질의 파이프라인** 두 축으로 구성된다.

```mermaid
flowchart LR
    U[👤 사용자] --> ST[Streamlit]
    ST --> API[FastAPI]

    subgraph Ingest["📥 색인 파이프라인"]
      direction TB
      P[Parser] --> O[OCR] --> C[Text Cleaning] --> CH[Chunking] --> E[Embedding · ko-sroberta] --> ES[(Elasticsearch)]
    end

    subgraph Query["💬 질의 · RAG"]
      direction TB
      R[Top-K Retrieval<br/>BM25 + Vector] --> PR[Prompt] --> LLM[LLM · Ollama] --> A[AI Answer]
    end

    API --> Ingest
    API --> R
    ES --> R
    A --> ST
```

## 🔁 개발 워크플로우
```mermaid
flowchart LR
    A[Sprint 목표] --> B[개념·설계] --> C[구현] --> D[코드 리뷰] --> E[테스트]
    E --> F{통과?}
    F -- No --> C
    F -- Yes --> G[회고] --> H[Sprint 종료 커밋] --> A
```
- 브랜치: `main` 직접 커밋(개인 프로젝트) · **Sprint/Phase 종료 시 1 커밋**
- 커밋 규칙: 제목 영문 / 본문 국문
- 매 Sprint: ① 목표 ② 기술 ③ 구조 ④ 구현 ⑤ 리뷰 ⑥ 리팩토링 ⑦ 테스트 ⑧ 실무주의 ⑨ 면접Q ⑩ 회고

---

## 📊 진행 상황
| Sprint | Phase | 내용 | 상태 |
|:---:|:---:|---|:---:|
| **1** | 1 | 기획 · 아키텍처 · 스택 · 스캐폴드(/health) | ✅ 완료 |
| **2** | 2·3 | 샘플 생성기 + Parser 4종(PDF/DOCX/PPTX/XLSX) + 메타데이터 | ✅ 완료 |
| **3** | 4 | OCR(Tesseract·이미지/스캔PDF·후처리) | ✅ 완료 |
| **4** | 5·6 | 텍스트 전처리 + Chunking(슬라이딩 윈도우, 문자 기준) | ✅ 완료 |
| **5** | 7·8 | Embedding(ko-sroberta) + Elasticsearch(BM25·하이브리드) | ✅ 완료 |
| **6** | 9 | FastAPI 통합(upload/search/document/delete) | ✅ 완료 |
| **7** | 10 | RAG(retrieve → prompt → Ollama → answer) | ✅ 완료 |
| **8** | 11 | Streamlit UI(업로드·검색·AI답변·문서 미리보기) | ✅ 완료 |
| **9** | 12·13 | Docker Compose 전체(ES+Ollama+API+UI) + 요청 로깅/모니터링 | ✅ 완료 |
| **10** | 14·15 | 성능 개선(스캔 PDF 병렬 OCR·상태 캐시) + README 마감 | ✅ 완료 |

> ✅ **10 스프린트 로드맵 완주.** 이후는 필요 시 확장(표 인식·재랭킹 등).

> 그 외(로드맵 확장): CSV/MD/HWP/**Jupyter/TXT** 파서 · **OCR 전처리 개선** · 폴더 자동 색인 · **내용(해시) 중복 방지** ·
> 검색 하이라이트/발췌 · 대시보드 · 로그인 · 문서 삭제/**복구** · **파일 개수 질의 챗봇** · qwen2.5:7b 기본 ·
> **cross-encoder 재랭킹** · **네이티브 표 추출**(PDF·DOCX) · 스캔 배치 렌더 OCR
> 상세 백로그: [docs/backlog.md](docs/backlog.md)

---

## 🧰 기술 스택
Python 3.11 · FastAPI · Streamlit · Elasticsearch 8.x(nori 한글 형태소) · PyMuPDF(표 추출 `find_tables`) ·
python-docx/pptx · openpyxl · olefile(HWP) · Tesseract(스캔 표는 →PaddleOCR 선택) ·
SentenceTransformers(ko-sroberta 임베딩 + cross-encoder 재랭킹) · Ollama(qwen2.5, →OpenAI 선택) · Docker

선정 근거: [docs/adr-0001-tech-stack-selection.md](docs/adr-0001-tech-stack-selection.md) ·
아키텍처 상세: [docs/architecture.md](docs/architecture.md)

## 🚀 실행
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

pytest                              # 테스트
python scripts/generate_samples.py  # data/samples/ 에 포맷별 샘플 생성(파서 확인용)
uvicorn doxa.main:app --reload      # ① API (터미널1) → http://localhost:8000/docs
streamlit run ui/streamlit_app.py   # ② UI  (터미널2) → http://localhost:8501

docker compose up --build           # (선택) 전체 스택(ES+Ollama+API+UI) → UI http://localhost:8501
docker compose exec ollama ollama pull qwen2.5:7b   # 최초 1회 모델 받기(볼륨에 유지)
```
> 🐳 **전체 스택 통합(Sprint 9):** `docker compose up` 하나로 Elasticsearch·Ollama·API·UI가 함께 뜹니다
> (색인 데이터·모델·임베딩 캐시는 볼륨에 유지). 모든 요청은 `request_id`와 함께 접근 로그(응답 `X-Request-ID` 헤더)로 남습니다.
> macOS는 Docker에서 GPU를 못 써 Ollama가 느리므로, 개발 중엔 네이티브 `ollama serve`(brew)를 권장합니다.

> ⚙️ **OCR 사전 요구(이미지·스캔 PDF):** 시스템에 Tesseract + 한글팩 필요 —
> `brew install tesseract` 후 `kor.traineddata` 설치(또는 `brew install tesseract-lang`).
> 없으면 자동으로 영어(eng)로 폴백하고 경고 로그를 남깁니다.

> 🔎 **검색(Elasticsearch) 사용:** `docker compose up -d elasticsearch` 로 ES를 띄운 뒤 색인/검색.
> 첫 임베딩 시 한글 모델(~440MB)이 자동 다운로드됩니다. ES 이미지는 한글 형태소 분석기(nori) 포함.
> 데모(BM25 vs 하이브리드 비교): `python -m scripts.demo_search`

> ⚡ **재랭킹 기본 ON:** 검색·RAG는 cross-encoder 재랭킹을 기본 사용합니다 —
> **첫 검색 시 재랭커(~470MB)가 추가로 다운로드**되고 매 검색마다 CPU 재채점이 붙습니다(정밀도↑·지연 소폭↑).
> 끄려면 `DOXA_RERANK_ENABLED=false`.

> 🤖 **AI 답변(RAG, `/ask`) 사용:** 로컬 LLM Ollama 필요 —
> `brew install ollama` → `ollama serve` → `ollama pull qwen2.5:7b`(권장, 답변 품질↑) 또는 `qwen2.5:3b`(가벼움).
> 모델은 `DOXA_LLM_MODEL` 로 지정. 없으면 `/ask`가 502를 반환합니다(검색·업로드는 정상).

### 🔌 API 예시
```bash
curl -F "file=@문서.pdf" localhost:8000/upload            # 업로드 → 자동 색인
curl "localhost:8000/search?q=매출&mode=hybrid"           # 검색(bm25|hybrid)
curl -G localhost:8000/ask --data-urlencode "q=매출 어때?"  # RAG: AI가 문서 근거로 답변
curl localhost:8000/document/문서.pdf                     # 문서 청크 조회
curl -X DELETE localhost:8000/document/문서.pdf           # 문서 삭제
# 대화형 문서: http://localhost:8000/docs
```

> 🔒 **UI 로그인(보안):** 접속 시 아이디/비밀번호 필요 — 기본 `admin` / `doxa1234` (**반드시 변경**).
> 변경: `DOXA_LOGIN_USER`, `DOXA_LOGIN_PW`. 로그인 끄기: `DOXA_AUTH_ENABLED=false`.
> (데모용 단순 인증. 실무에선 SSO/LDAP 연동 권장)
>
> ⚠️ **이 로그인은 UI(Streamlit)만 보호합니다.** FastAPI(:8000)에는 자체 인증이 없으므로
> 외부에 노출하면 안 됩니다(docker-compose는 loopback 바인딩). 운영에선 API에도 인증(API 키/SSO)이 필요합니다.

### 📂 폴더 자동 색인 (실무형: 업로드 대신 서버 경로 연결)
```bash
# 폴더의 문서를 스캔해 자동 색인 (증분 + 삭제 동기화)
python -m scripts.ingest_folder /path/to/문서폴더 --recursive
python -m scripts.ingest_folder /경로A /경로B --recursive   # 여러 폴더 동시(콤마로 .env에도 가능)
#  경로 생략 시 DOXA_DOCS_DIR(기본 data/inbox) 사용

# 업로드 탭 켜기 (기본은 숨김 — 폴더 색인이 기본 방식이라)
DOXA_UPLOAD_ENABLED=true streamlit run ui/streamlit_app.py
```
- 안 바뀐 파일은 **건너뛰고**, 폴더에서 사라진 파일은 색인에서도 **제거**(동기화)합니다.
- 문서 식별자는 폴더 기준 상대경로라 하위 폴더 파일도 구분됩니다.
- cron/스케줄러에 걸면 주기적 자동 동기화가 됩니다.

## 📁 구조
```
doxa/            # 애플리케이션 패키지
  api/           # FastAPI 앱 팩토리 · 라우트(health/documents/search)
  core/          # 설정 · 로깅 · 예외 (cross-cutting)
  schemas/       # Pydantic 경계 계약
  models/        # 핵심 모델/엔티티 (ParsedDocument)
  parsers/       # 포맷별 파서 10종(PDF/DOCX/PPTX/XLSX/CSV/MD/HWP/IPYNB/TXT/이미지) + 레지스트리
  ocr/           # OCR 엔진(Tesseract) + 후처리
  preprocess.py  # 텍스트 정리(특수문자·공백·머리글/바닥글·중복 제거)
  chunking.py    # 청킹(슬라이딩 윈도우, 문자 기준·overlap)
  embedding.py   # 임베딩(ko-sroberta, 로컬)
  llm.py         # 로컬 LLM(Ollama) 호출
  search/        # Elasticsearch 색인·BM25·하이브리드 검색
  services/      # 유스케이스(업로드 색인 파이프라인·검색 오케스트레이션)
ui/              # Streamlit 사용자 UI (백엔드 API 호출)
scripts/         # 샘플 생성기 · 검색 데모 · 폴더 자동색인(ingest_folder)
docs/            # 아키텍처 · ADR · 백로그
tests/           # pytest
```
