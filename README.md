# 🔎 DoXA — Enterprise AI Search

[![CI](https://github.com/rena-data/search-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/rena-data/search-ai/actions/workflows/ci.yml)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)
[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/)

사내 문서(PDF · Word · PPT · Excel · CSV · Markdown · HWP · Jupyter · TXT · 이미지)를 **폴더 색인 또는 업로드**하면
**OCR · 파싱 · 임베딩**을 거쳐 **권한 기반 하이브리드 검색 + 실시간 스트리밍 AI(RAG) 답변**을 제공하는 엔터프라이즈 문서 검색 시스템.

> 📌 개인 학습/포트폴리오 프로젝트 · **전 구간 로컬/무료(비용 0)** · 온프레미스(데이터 외부 유출 0) 지향.

**핵심 프로덕션 기능:**
- **사내 지식 커넥터 프레임워크** (`doxa/connectors/`, `/connectors/status` · `/connectors/sync`): Notion · Slack · 로컬 폴더 SHA-256 증분·삭제 동기화, 루트 폴더 ACL 상속, CP949 인코딩 폴백, 숨김 폴더 자동 제외
- **10개 포맷 로컬 파서 + 레이아웃 보존 OCR + 표 보존 청킹** (`DOXA_OCR_PRESERVE_LAYOUT`, 스캔 PDF 병렬/배치 OCR, 마크다운 표 헤더 보존 청킹 `doxa/chunking.py`)
- **멀티턴 RAG 고도화** (`doxa/services/rag.py`): 대화 이력 기반 Query Rewriting · 저신뢰도 응답 시 자동 재검색 · SSE 실시간 스트리밍(`/ask/stream`)
- **Fancy Enterprise Knowledge Search UI** (`ui/streamlit_app.py`, `ui/helpers.py`): `DX` 코발트 모노그램 로그인 · 비겹침 사이드바 · 코발트 KPI/필 탭 · 인용 `[N]` 클릭 시 원문 `<mark>` 하이라이트 검증 패널 · 포맷/부서 필터 칩 · 4-Way 벤치마크 탭
- **4-Way 검색 품질 정량 평가 CI 벤치마크** (32 Golden QA · 12 문서 코퍼스)
- **FastAPI 엔터프라이즈 인증 & ACL/RBAC** (API Key · HS256 JWT · 선택적 OIDC/JWKS RS256 `doxa/api/oidc.py` + ES 네이티브 `knn.filter`)
- **ACL 격리 스레드 안전 LRU/TTL 쿼리 캐시** (`doxa/core/cache.py`, 단조 `generation` 가드 · 문서 변경 시 자동 무효화)
- **폴더 증분 색인 v2 MD5 Manifest** (`--prefix-root` 다중 루트 충돌 방지 · 삭제 동기화 · 내용 중복 방지)
- **오프라인 1,000+ 문서 스케일 벤치마크 CLI** (`scripts/benchmark_scale.py`, `--history-file` 회귀 Δ 추적)
- **품질 게이트:** `pytest` **138 passed, 10 skipped** · `ruff` **0 errors** · GitHub Actions CI + Eval 잡

## 🖼️ 화면
| 대시보드 | 문서 목록 · 미리보기 | AI 답변(RAG) |
|:---:|:---:|:---:|
| ![대시보드](docs/screenshots/dashboard.png) | ![문서 목록](docs/screenshots/documents.png) | ![RAG 답변](docs/screenshots/chat.png) |

> 파일명 등 개인정보는 마스킹한 실제 실행 화면입니다.

---

## 📈 정량 벤치마크 & 품질 지표

### 1) 4-Way 검색 품질 평가 (32 Golden QA · 12 문서 코퍼스)
`doxa/eval/metrics.py` + `scripts/eval_retrieval.py`로 BM25 / Dense / Hybrid(RRF) / Hybrid+Rerank 4가지 모드를 동일 코퍼스(`eval/corpus/`, `eval/golden_qa.jsonl`)에서 비교하고 CI(`eval-retrieval` 잡)에서 MRR 회귀 게이트를 검증합니다.

| Mode | Recall@3 | MRR@5 | P95 Latency | 특징 |
|---|---:|---:|---:|---|
| `hybrid_rrf` | **0.9872** | **0.9808** | **72.8 ms** | 속도·정확도 균형(운영 기본 권장) |
| `hybrid_rrf_rerank` | **1.0000** | **0.9744** | 977.4 ms | Cross-Encoder 재채점으로 Top-3 재현율 극대화 |

### 2) 오프라인 1,000+ 문서 스케일 벤치마크 (`scripts/benchmark_scale.py`)
Elasticsearch/Ollama 없이 결정론적으로 전처리(`clean_text`) · MD5 중복제거 · 슬라이딩 윈도우 청킹 · 인메모리 BM25/RRF 융합 및 `tracemalloc` 피크 메모리를 측정합니다.

| 항목 | 측정 결과 (1,000+ 문서) |
|---|---:|
| 전처리 + MD5 중복제거 + 청킹 처리량 | **7,542 docs/s** |
| Hybrid RRF 검색 지연시간 (P95) | **22.3 ms** |
| 피크 메모리 (`tracemalloc`) | **27.2 MiB** |

### 3) 코드 품질 & CI
- **테스트:** `pytest` **138 passed, 10 skipped** (ES/Ollama 통합 테스트 10건은 로컬/CI 환경에 따라 자동 skip)
- **정적 분석:** `ruff check .` **0 errors**
- **GitHub Actions (`.github/workflows/ci.yml`):** Push/PR 시 `test`(ruff + Tesseract OCR 포함 pytest), 주간 스케줄 및 수동 실행 시 `eval-retrieval`(ES nori 컨테이너 기동 + 4-Way MRR 게이트) 자동 수행

---

## 🎯 왜 이 프로젝트인가 (학습 동기)
Python 자동화·Streamlit 경험은 있지만 **OCR · Elasticsearch · Document Parser · RAG**는
직접 다뤄본 적이 없었다. 이 네 가지는 실무 엔터프라이즈 검색 시스템의 핵심인데, 튜토리얼만으로는
"왜 이렇게 설계하는지"가 잡히지 않았다.

그래서 **실제 사내 문서 검색 시스템을 처음부터 끝까지** 직접 만들어 보며 배운다:

| 배우려는 것 | 이 프로젝트에서 다루는 방식 |
|---|---|
| **Document Parser** | 10개 포맷(PDF/DOCX/PPTX/XLSX/CSV/MD/TXT/HWP/IPYNB/이미지) 파서를 인터페이스로 추상화 |
| **OCR** | 이미지/스캔 PDF에서 텍스트 추출(전처리·병렬 배치·`DOXA_OCR_PRESERVE_LAYOUT` 표/다단 탭 복원) + 후처리 |
| **Elasticsearch** | nori 한글 형태소 매핑, BM25 + 벡터 RRF 하이브리드 검색, 네이티브 `knn.filter` ACL/RBAC |
| **RAG & Evaluation** | Top-K 검색 → Cross-Encoder 재랭킹 → SSE 스트리밍 답변 + `[1]` 인용 근거 · 4-Way 정량 평가 |
| **실무 엔지니어링** | Clean Architecture, API Key/JWT/OIDC 인증, ACL 격리 LRU/TTL 캐시, 1,000+ 스케일 벤치마크, Docker, CI |

---

## 🧩 아키텍처 개요
문서를 넣으면 검색 가능한 상태로 만드는 **색인 파이프라인**과, 권한을 검증해 근거 있는 답을 스트리밍하는
**RAG 질의 파이프라인** 두 축으로 구성된다.

```mermaid
flowchart LR
    U[👤 사용자] --> ST[Fancy Enterprise UI<br/>필터 칩 · 원문 하이라이트 검증 패널]
    ST --> API[FastAPI<br/>API Key / JWT / OIDC]

    subgraph Ingest["📥 색인 · 커넥터 파이프라인"]
      direction TB
      CN[Connectors<br/>Notion · Slack · Local SHA-256] --> P[10-Format Parser] --> O[OCR · Layout] --> C[Clean & Dedup] --> CH[Table-Aware Chunking] --> E[Embedding · ko-sroberta] --> ES[(Elasticsearch<br/>nori + knn.filter ACL)]
    end

    subgraph Query["💬 질의 · 캐시 · 멀티턴 RAG"]
      direction TB
      QC[ACL-Isolated<br/>LRU/TTL Cache] --> RW[Query Rewriting<br/>& Auto-Retry] --> R[Top-K Retrieval<br/>BM25 + Dense + RRF + Rerank] --> PR[Prompt + Citations] --> LLM[LLM · Ollama] --> A[SSE Stream / Answer]
    end

    API --> Ingest
    API --> QC
    ES --> R
    Ingest -.->|자동 무효화| QC
    A --> ST
```

---

## 📊 진행 상황 & 프로덕션 고도화
| 단계 | 내용 | 상태 |
|:---:|---|:---:|
| **Sprint 1~10** | 10종 파서 · Tesseract OCR · 청킹 · ko-sroberta 임베딩 · ES 하이브리드 · FastAPI · Ollama RAG · Streamlit UI · Docker Compose · 병렬 OCR | ✅ 완료 |
| **PR #1** | 4-Way 검색 정량 평가(`doxa/eval/`, `scripts/eval_retrieval.py`), FastAPI 인증(API Key/HS256 JWT) & ES `knn.filter` ACL/RBAC, SSE `/ask/stream` + 인용 번호 | ✅ 완료 |
| **PR #2** | Streamlit 인용 근거 인스펙터, 부서/ACL 배지·필터, 4-Way 벤치마크 탭 | ✅ 완료 |
| **PR #3** | 폴더 증분 색인 v2 MD5 manifest · `--prefix-root` · 레이아웃 보존 OCR(`DOXA_OCR_PRESERVE_LAYOUT`) | ✅ 완료 |
| **PR #4** | 오프라인 1,000+ 문서 스케일 벤치마크(`scripts/benchmark_scale.py`) · 외부 IdP OIDC/JWKS RS256 검증(`doxa/api/oidc.py`) | ✅ 완료 |
| **PR #5** | ACL 격리 LRU/TTL 쿼리 캐시(`doxa/core/cache.py`, `generation` 가드), 벤치마크 `--history-file` Δ 추적, UI 포맷/부서 필터 칩 & 클릭형 `[1]` 인용 점프 | ✅ 완료 |
| **PR #9** | 사내 지식 커넥터 프레임워크(`doxa/connectors/`, Notion/Slack/로컬 폴더 SHA-256 증분·삭제 동기화 · 루트 폴더 ACL 상속 · CP949 폴백 · 숨김 폴더 제외), 표 보존 청킹(`doxa/chunking.py`), 멀티턴 Query Rewriting & 저신뢰도 자동 재검색(`doxa/services/rag.py`), 인용 `[N]` 원문 `<mark>` 하이라이트 검증 패널(`ui/helpers.py`, `ui/streamlit_app.py`) | ✅ 완료 |
| **PR #10** | 오픈소스 라이선스 **AGPL-3.0** 전환 (`LICENSE` 및 배지/문서 동기화) | ✅ 완료 |
| **PR #11** | Fancy Enterprise Knowledge Search UI 업그레이드 (`DX` 코발트 모노그램 로그인 · 비겹침 사이드바 · 코발트 KPI/필 탭) | ✅ 완료 |

상세 백로그: [docs/backlog.md](docs/backlog.md)

---

## 🧰 기술 스택
Python 3.11 · FastAPI · Streamlit · Elasticsearch 8.x(nori 한글 형태소 · `knn.filter` ACL) · PyMuPDF ·
python-docx/pptx · openpyxl · olefile(HWP) · Tesseract(레이아웃 보존 OCR 옵션 포함) ·
SentenceTransformers(ko-sroberta 임베딩 + cross-encoder 재랭킹) · Ollama(qwen2.5, →OpenAI 선택) · Docker · GitHub Actions

선정 근거: [docs/adr-0001-tech-stack-selection.md](docs/adr-0001-tech-stack-selection.md) ·
아키텍처 상세: [docs/architecture.md](docs/architecture.md)

---

## 🚀 실행
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

pytest                              # 단위/기능 테스트 (138 passed, 10 skipped)
ruff check .                        # 린트 검사 (0 errors)
python scripts/generate_samples.py  # data/samples/ 에 포맷별 샘플 생성(파서 확인용)
uvicorn doxa.main:app --reload      # ① API (터미널1) → http://localhost:8000/docs
streamlit run ui/streamlit_app.py   # ② UI  (터미널2) → http://localhost:8501

docker compose up --build           # (선택) 전체 스택(ES+Ollama+API+UI) → UI http://localhost:8501
docker compose exec ollama ollama pull qwen2.5:7b   # 최초 1회 모델 받기(볼륨에 유지)
```

> 🐳 **전체 스택 통합:** `docker compose up` 하나로 Elasticsearch·Ollama·API·UI가 함께 뜹니다
> (색인 데이터·모델·임베딩 캐시는 볼륨에 유지). 모든 요청은 `request_id`와 함께 접근 로그(응답 `X-Request-ID` 헤더)로 남습니다.
> macOS는 Docker에서 GPU를 못 써 Ollama가 느리므로, 개발 중엔 네이티브 `ollama serve`(brew)를 권장합니다.

> ⚙️ **OCR 사전 요구(이미지·스캔 PDF):** 시스템에 Tesseract + 한글팩 필요 —
> `brew install tesseract` 후 `kor.traineddata` 설치(또는 `brew install tesseract-lang`).
> 없으면 자동으로 영어(eng)로 폴백하고 경고 로그를 남깁니다.
> 표·다단 스캔 문서의 컬럼 정렬을 탭(`\t`)으로 보존하려면 `DOXA_OCR_PRESERVE_LAYOUT=true` 를 설정하세요.

> 🔎 **검색(Elasticsearch) 사용:** `docker compose up -d elasticsearch` 로 ES를 띄운 뒤 색인/검색.
> 첫 임베딩 시 한글 모델(~440MB)이 자동 다운로드됩니다. ES 이미지는 한글 형태소 분석기(nori) 포함.
> 데모(BM25 vs 하이브리드 비교): `python -m scripts.demo_search`

> ⚡ **재랭킹 기본 ON:** 검색·RAG는 cross-encoder 재랭킹을 기본 사용합니다 —
> **첫 검색 시 재랭커(~470MB)가 추가로 다운로드**되고 매 검색마다 CPU 재채점이 붙습니다(정밀도↑·지연 소폭↑).
> 빠른 응답(`hybrid_rrf` P95 ~72.8ms)을 우선하려면 `DOXA_RERANK_ENABLED=false`.

> 🤖 **AI 답변(RAG, `/ask`, `/ask/stream`) 사용:** 로컬 LLM Ollama 필요 —
> `brew install ollama` → `ollama serve` → `ollama pull qwen2.5:7b`(권장, 답변 품질↑) 또는 `qwen2.5:3b`(가벼움).
> 모델은 `DOXA_LLM_MODEL` 로 지정. 없으면 `/ask`가 502를 반환합니다(검색·업로드는 정상).

---

### 🔌 API 예시
```bash
curl -F "file=@문서.pdf" -F "department=finance" -F "access_roles=finance,admin" \
  localhost:8000/upload                                          # 업로드 → ACL 메타데이터와 함께 자동 색인
curl "localhost:8000/search?q=매출&mode=hybrid"                  # 검색(bm25|dense|hybrid)
curl -G localhost:8000/ask --data-urlencode "q=매출 어때?"        # RAG: 인용([1]) 포함 AI 답변
curl -N -G localhost:8000/ask/stream --data-urlencode "q=매출 어때?"  # SSE 실시간 스트리밍(sources → token → done)
curl localhost:8000/document/문서.pdf                            # 문서 청크 조회
curl -X DELETE localhost:8000/document/문서.pdf                  # 문서 삭제 (복구: POST /restore)

# 사내 지식 커넥터 증분 동기화 (Notion / Slack / 로컬 폴더 SHA-256)
curl localhost:8000/connectors/status                            # 커넥터 동기화 상태 조회
curl -X POST localhost:8000/connectors/sync \
  -H "Content-Type: application/json" \
  -d '{"connector_type":"local_folder","path":"data/inbox","dry_run":true}'  # Dry-run / 증분 동기화

# FastAPI 인증 활성화 시 (DOXA_API_AUTH_ENABLED=true)
curl -X POST localhost:8000/auth/token \
  -H "Content-Type: application/json" \
  -d '{"username":"alice","password":"secret"}'                  # HS256 JWT 발급
curl -H "Authorization: Bearer <TOKEN>" localhost:8000/auth/me   # 현재 주체(roles/department) 확인
# 대화형 문서: http://localhost:8000/docs
```

---

### 🔒 인증 · OIDC/JWKS · ACL/RBAC · 쿼리 캐시 환경변수
FastAPI는 기본적으로 로컬 데모 호환을 위해 `DOXA_API_AUTH_ENABLED=false`이지만, 운영 환경에서는 **API Key · HS256 JWT · 외부 IdP OIDC/JWKS(RS256)** 인증과 **Elasticsearch 네이티브 `knn.filter` ACL/RBAC**을 활성화할 수 있습니다.

| 구분 | 주요 환경변수 | 설명 |
|---|---|---|
| **UI 로그인** | `DOXA_AUTH_ENABLED`, `DOXA_LOGIN_USER`, `DOXA_LOGIN_PW` | Streamlit 로그인(기본 `admin` / `doxa1234`, `/auth/token` 연동 우선) |
| **API 인증 / ACL** | `DOXA_API_AUTH_ENABLED`, `DOXA_API_KEYS_JSON`, `DOXA_AUTH_USERS_JSON`, `DOXA_JWT_SECRET`, `DOXA_JWT_EXPIRE_MINUTES`, `DOXA_DEFAULT_ACCESS_ROLES` | `X-API-Key` 및 HS256 JWT 발급/검증, 문서 기본 허용 역할(`["public"]`) |
| **OIDC / JWKS (선택)** | `DOXA_OIDC_ENABLED`, `DOXA_OIDC_JWKS_URL`, `DOXA_OIDC_ISSUER`, `DOXA_OIDC_AUDIENCE`, `DOXA_OIDC_JWKS_TTL_SECONDS`, `DOXA_OIDC_MIN_REFRESH_INTERVAL_SECONDS`, `DOXA_OIDC_ROLES_CLAIM`, `DOXA_OIDC_DEPARTMENT_CLAIM`, `DOXA_OIDC_USERNAME_CLAIM`, `DOXA_OIDC_DEFAULT_ROLES` | 외부 암호화 의존성 없이 표준 라이브러리로 RS256/HS256 JWKS 검증(`doxa/api/oidc.py`). 키 로테이션 강제 갱신 쿨다운(기본 30s) 및 독립 기본 역할(`DOXA_OIDC_DEFAULT_ROLES`) 지원 |
| **ACL 격리 쿼리 캐시** | `DOXA_QUERY_CACHE_ENABLED`, `DOXA_QUERY_CACHE_MAX_SIZE`, `DOXA_QUERY_CACHE_TTL_SECONDS` | `/search`·`/ask` 스레드 안전 LRU/TTL 캐시(`doxa/core/cache.py`). `(department, sorted(roles))` ACL 키 격리, 단조 `generation` 가드, 문서 변경 시 자동 무효화 |
| **OCR / 검색** | `DOXA_OCR_LANG`, `DOXA_OCR_WORKERS`, `DOXA_OCR_BATCH_PAGES`, `DOXA_OCR_PRESERVE_LAYOUT`, `DOXA_RERANK_ENABLED`, `DOXA_RERANK_CANDIDATES` | 스캔 PDF 병렬/배치 OCR, 레이아웃 탭 보존, Cross-Encoder 재랭킹 제어 |

---

### 📂 폴더 자동 색인 (v2 MD5 Manifest · 증분/삭제 동기화)
```bash
# 폴더의 문서를 스캔해 자동 색인 (v2 {mtime, size, md5} 증분 + 삭제 동기화)
python -m scripts.ingest_folder /path/to/문서폴더 --recursive
python -m scripts.ingest_folder /경로A /경로B --recursive          # 여러 폴더 동시(--prefix-root 자동 활성화)
python -m scripts.ingest_folder /path/to/문서폴더 -r --prefix-root  # 단일 폴더도 최상위 폴더명 접두어 부여
#  경로 생략 시 DOXA_DOCS_DIR(기본 data/inbox) 사용 · --force 로 전체 재색인

# 업로드 탭 켜기 (기본은 숨김 — 폴더 색인이 기본 방식이라)
DOXA_UPLOAD_ENABLED=true streamlit run ui/streamlit_app.py
```
- **v2 MD5 manifest:** `{mtime, size, md5}`를 기록(레거시 v1 manifest 자동 마이그레이션)하여 `mtime`만 바뀌고 내용이 동일한 파일은 재파싱·재임베딩을 건너뜁니다.
- **`--prefix-root`:** 다중 폴더 색인 시 `doc_id` 앞에 최상위 폴더명 접두어를 자동 부여해 서로 다른 폴더 간 동일 상대경로 충돌을 방지합니다.
- 폴더에서 사라진 파일은 색인에서 자동 제거되며, cron/스케줄러로 주기적 자동 동기화가 가능합니다.

---

### 🧪 검색 평가 & 스케일 벤치마크 CLI
```bash
# 1) 4-Way 검색 품질 정량 평가 (Elasticsearch 실행 필요)
python -m scripts.eval_retrieval --min-mrr 0.50 --json-out eval/report.json --markdown-out eval/report.md

# 2) 오프라인 1,000+ 문서 스케일 벤치마크 (ES/Ollama 불필요)
python -m scripts.benchmark_scale --docs 1000 --queries 50 --json-out eval/scale_report.json

# 3) JSONL 이력 누적 + 직전 실행 대비 P95 Δ / QPS Δ / Peak Memory Δ 비교
python -m scripts.benchmark_scale --docs 1000 --queries 50 --history-file eval/scale_history.jsonl
```

---

## 📁 구조
```
doxa/              # 애플리케이션 패키지
  api/             # FastAPI 앱 팩토리 · OIDC/JWKS 검증(oidc.py) · 의존성 · 라우트(auth/connectors/health/documents/search)
  connectors/      # 사내 지식 커넥터 프레임워크(Notion/Slack/로컬 폴더 SHA-256 증분·삭제 동기화 · 루트 폴더 ACL 상속 · CP949 폴백 · 숨김 폴더 제외)
  core/            # 설정(config.py) · 인증/ACL(auth.py) · ACL 격리 쿼리 캐시(cache.py) · 로깅 · 예외
  eval/            # 검색 품질 정량 지표(Recall@K · MRR@K · NDCG@K · Latency P50/P95)
  schemas/         # Pydantic 경계 계약 (커넥터 · 문서 · 검색 · RAG)
  models/          # 핵심 모델/엔티티 (ParsedDocument · Chunk)
  parsers/         # 포맷별 파서 10종(PDF/DOCX/PPTX/XLSX/CSV/MD/HWP/IPYNB/TXT/이미지) + 레지스트리
  ocr/             # OCR 엔진(Tesseract · 레이아웃 보존) + 후처리
  preprocess.py    # 텍스트 정리(특수문자·공백·머리글/바닥글·중복 제거)
  chunking.py      # 표(Table) 보존 청킹(마크다운 표 헤더 유지 · 슬라이딩 윈도우/overlap)
  embedding.py     # 임베딩(ko-sroberta, 로컬)
  rerank.py        # Cross-Encoder 재랭킹
  llm.py           # 로컬 LLM(Ollama) 호출 및 스트리밍
  search/          # Elasticsearch 색인 · BM25 · Dense · RRF 하이브리드 · knn.filter ACL
  services/        # 유스케이스(업로드 색인 파이프라인 · 멀티턴 Query Rewriting & 저신뢰도 자동 재검색 RAG rag.py)
ui/                # Fancy Enterprise Knowledge Search Streamlit UI (streamlit_app.py · helpers.py: DX 모노그램 로그인 · 코발트 KPI/필 탭 · 원문 <mark> 하이라이트 검증 패널 · 벤치마크 탭)
eval/              # 평가 코퍼스(12 문서) · 골든 QA(32 문항 JSONL)
scripts/           # 샘플 생성기 · 검색 데모 · 폴더 자동색인(ingest_folder) · 4-Way 평가(eval_retrieval) · 스케일 벤치마크(benchmark_scale)
docs/              # 아키텍처 · ADR · 백로그 · 스크린샷
tests/             # pytest (138 passed, 10 skipped)
```

---

## 📄 라이선스
이 프로젝트는 **[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE)** 라이선스 하에 배포됩니다.
