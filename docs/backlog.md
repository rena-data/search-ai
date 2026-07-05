# DoXA 백로그 (모의 Jira: DOXA-x)

15개 Phase를 Sprint 단위로 진행한다. 사용자가 **"다음"**이라고 하면 다음 Sprint로 넘어간다.

## Sprint → Phase 매핑
| Sprint | Phase | 산출물 |
|---|---|---|
| **1 ✅** | 1 | 기획·아키텍처·스택·폴더구조·Git·러너블 스캐폴드(/health) |
| **2 ✅** | 2,3 | 샘플 생성기 + Parser(PDF/DOCX/PPTX/XLSX) + 메타데이터 |
| **3 ✅** | 4 | OCR(Tesseract 추상화·이미지/스캔PDF 폴백·후처리) |
| **4 ✅** | 5,6 | 전처리(특수문자/공백/헤더푸터/중복/문단) + Chunking(슬라이딩 윈도우, 문자 기준) |
| **5 ✅** | 7,8 | Embedding(ko-sroberta) + Elasticsearch(매핑·bulk·BM25·하이브리드) |
| **6 ✅** | 9 | FastAPI 통합(POST /upload, GET /search, GET/DELETE /document) |
| **7 ✅** | 10 | RAG(retrieve → prompt → Ollama → answer) |
| **8 ✅** | 11 | Streamlit UI(업로드·검색·AI답변·미리보기) |
| **9 ✅** | 12,13 | Docker Compose 전체(ES+Ollama+API+UI) + 요청 로깅/모니터링 |
| **10 ✅** | 14,15 | 성능개선(병렬 OCR·상태 캐시; bulk·배치임베딩은 기존 적용) + README 마감 |

## Sprint 1 티켓
- **DOXA-1** feat(api): 앱 팩토리 + `/health` 엔드포인트
- **DOXA-2** feat(core): pydantic-settings 설정 · 로깅 · 예외 계층
- **DOXA-3** chore: 저장소 스캐폴드(requirements, .gitignore, .env.example, docker)
- **DOXA-4** docs: 아키텍처 · ADR-0001 · 백로그
- **DOXA-5** test: `/health` pytest

## Sprint 2 티켓
- **DOXA-6** feat(domain): 파싱 표준 모델 `ParsedDocument`
- **DOXA-7** feat(parsers): Parser 포트(ABC) + 레지스트리(확장자 라우팅)
- **DOXA-8** feat(parsers): PDF/DOCX/PPTX/XLSX 파서 + 메타데이터(파일명·생성일·페이지·본문)
- **DOXA-9** chore(scripts): 포맷별 샘플 문서 생성기
- **DOXA-10** test: 파서 4종 + 미지원 포맷 예외

## Sprint 3 티켓
- **DOXA-11** feat(ocr): OCREngine 포트(ABC) + Tesseract 구현(언어팩 자동 폴백)
- **DOXA-12** feat(ocr): OCR 후처리(공백/빈 줄 정리)
- **DOXA-13** feat(parsers): 이미지 파서 + 스캔 PDF의 OCR 폴백
- **DOXA-14** test: 이미지 OCR·스캔 PDF 폴백·후처리

## Sprint 4 티켓
- **DOXA-15** feat(preprocess): 특수문자·공백·연속중복 정리, 문단 분리
- **DOXA-16** feat(preprocess): 반복 머리글/바닥글 제거(페이지 빈도 기반)
- **DOXA-17** feat(chunking): 슬라이딩 윈도우(overlap, 문자 기준)
- **DOXA-18** test: 전처리·청킹

## Sprint 5 티켓
- **DOXA-19** feat(models): Chunk 모델 + build_chunks
- **DOXA-20** feat(embedding): 로컬 임베더(ko-sroberta, lazy 로딩, 모델 교체)
- **DOXA-21** feat(search): ES 클라이언트·인덱스 매핑(text + dense_vector)·생성/삭제
- **DOXA-22** feat(search): bulk 색인, BM25 검색, RRF 하이브리드, 문서 삭제
- **DOXA-23** chore: docker-compose에 Elasticsearch 추가
- **DOXA-24** test: 매핑·RRF·청크 유닛 + 임베딩(스킵가능) + ES 통합(스킵가능)

## Sprint 6 티켓
- **DOXA-25** feat(services): 업로드 색인 파이프라인(파싱→전처리→청킹→임베딩→색인) 오케스트레이션
- **DOXA-26** feat(api): POST /upload (재업로드 시 기존 청크 교체)
- **DOXA-27** feat(api): GET /search(bm25/hybrid), GET /document, DELETE /document
- **DOXA-28** test: upload→search→document→delete 통합 + 미지원 포맷 422

## Sprint 7 티켓
- **DOXA-29** feat(llm): Ollama LLM 호출(stdlib urllib, 설정형 모델)
- **DOXA-30** feat(services): RAG(검색→프롬프트→LLM→답변) + 환각 방지 프롬프트
- **DOXA-31** feat(api): GET /ask (질문→근거 기반 답변+출처)
- **DOXA-32** test: 프롬프트 조립 유닛 + LLM 생성(스킵가능)

## Sprint 8 티켓
- **DOXA-33** feat(ui): Streamlit 앱 — 업로드/검색/AI답변/문서 4개 탭
- **DOXA-34** feat(ui): 백엔드 API(HTTP)만 호출(관심사 분리), API URL 환경변수화
- **DOXA-35** docs: 실행법(uvicorn + streamlit) 안내

## Sprint 9 티켓
- **DOXA-49** feat(infra): docker-compose 전체 스택 통합 — Ollama·Streamlit UI 서비스 + 볼륨(색인 데이터·모델·임베딩 캐시 유지), `docker compose up`으로 올인원 기동
- **DOXA-50** feat(api): 요청 로깅 미들웨어 — request_id 부여·`X-Request-ID` 헤더·method/path/status/소요시간(ms) 접근 로그(stdlib만)

## Sprint 10 티켓
- **DOXA-51** perf(parsers): 스캔 PDF 페이지 **병렬 OCR** — fitz 렌더는 순차(스레드 비안전), 느린 OCR만 스레드풀(`ocr_workers`). bulk 색인·배치 임베딩은 이미 적용됨
- **DOXA-52** perf(api): `/status` 결과 **TTL(5s) 캐시** — 대시보드 폴링 시 ES·Ollama ping 부하 감소
- **DOXA-53** docs: README 최종 마감(전체 스택 실행·성능·10 스프린트 완료 반영)

## 로드맵 외 추가 작업 (사용자 요청, ✅ 완료)
- **DOXA-36** feat(parsers): CSV·Markdown·HWP 파서 추가(총 8종), `~$`/숨김 파일 제외
- **DOXA-37** feat(scripts): 폴더 자동 색인(ingest_folder) — 증분·삭제 동기화·다중 폴더(콤마/다중 인자)
- **DOXA-38** feat(api/services): GET /documents 목록, 키워드→파일 집계, 색인 시각(indexed_at)
- **DOXA-39** feat(ui): 대시보드(지표 카드·형식 분포·최근 저장 Top5·시스템 상태·일별 색인 추이)
- **DOXA-40** feat(ui): 로그인(hmac)·로그아웃, 검색 방식 버튼·키워드 하이라이트, 카카오톡식 챗봇(시각·날짜·미저장 안내)
- **DOXA-41** feat(search): 한글 형태소(nori)로 BM25·키워드 추출 정확도 개선, 채팅 형식 LLM(유출 방지)
- **DOXA-42** fix: 시니어 리뷰 13건(인덱스 가드·404 봉투·chunk_count 통일·slash 경로·OCR concrete·API 노출 등)
- **DOXA-43** feat(parsers): Jupyter(.ipynb)·TXT 파서 추가(총 10종), `.ipynb_checkpoints` 등 숨김 폴더 경로 제외
- **DOXA-44** feat(rag): 파일 개수/목록 메타질의(확장자·파일명 키워드, 부정어 '말고'·'X에~' 내용질의 구분, 대화 필러 제거)
- **DOXA-45** feat(ocr): 이미지 전처리(흑백·대비·업스케일)+PDF 300dpi+psm/공백보존, 낱글자 붙이기 → 스캔·이미지 인식률 개선
- **DOXA-46** feat(ui): 대시보드 도넛(형식 그룹핑)·누적추이(이산 x축), 검색 발췌(라인기반)+문서 미리보기 연결, 문서 삭제/복구(팝업)
- **DOXA-47** feat(search): 내용(md5) 기반 중복 문서 방지(content_hash·find_duplicate), 기존 중복 정리 — 이름 같아도 내용 다르면 유지
- **DOXA-48** chore: 기본 LLM qwen2.5:7b 전환(3b는 DOXA_LLM_MODEL로), 문서 목록 한글(NFC) 오름차순 정렬

## 선택 확장 2차 (사용자 요청, ✅ 완료)
- **DOXA-54** feat(search): **cross-encoder 재랭킹** — 후보를 넉넉히(rerank_candidates) 뽑아 (질문, 청크)를 재채점해 상위 정밀도↑. sentence-transformers 재사용(신규 의존성 0), 최초 사용 시 lazy 로드. `/search`·`/ask` 공통 적용
- **DOXA-55** feat(parsers): **DOCX 표 셀 색인** — python-docx `tables`로 표 셀을 본문에 함께 색인(문단은 셀을 제외하므로 새 내용). PDF는 `get_text`가 이미 표 셀 텍스트를 인라인으로 포함해 별도 추출 불필요. 스캔 문서 표 구조 인식은 PaddleOCR(PP-Structure) 선택 확장
- **DOXA-56** perf(parsers): 스캔 PDF **배치 렌더 OCR** — `ocr_batch_pages` 단위로 렌더→OCR→비움(초대형 스캔본 PNG 누적 메모리 상한)
- **DOXA-57** feat(parsers): **DOCX 페이지 수 정확화** — `docProps/app.xml`의 `<Pages>` 사용(Word 저장 문서), 없으면 1 폴백

## 견고화·품질 (사용자 요청, ✅ 완료)
- **DOXA-58** ci/docs: GitHub Actions CI(ruff + pytest, Tesseract·한글팩 설치, HF 모델 캐시) + `ruff.toml`(E/F/W/I·120) + MIT LICENSE + README 배지·마스킹 화면 3장
- **DOXA-59** feat(robustness): 재랭커 실패 시 원래 상위 결과로 폴백(검색이 죽지 않게) + 업로드 크기 상한(413, 무거운 처리 전 거절)
- **DOXA-60** fix(security): 디컴프레션/픽셀 폭탄 방어 — OCR 업스케일 총 픽셀 상한, HWP zlib 상한, PDF 페이지별 OCR 격리(한 페이지 실패가 전체 색인을 막지 않게)
- **DOXA-61** fix: 코드리뷰 후속 — 재랭킹 점수 갱신·표 이중색인 제거·NFC 파일명·업로드 소실 방지 등(멀티에이전트 리뷰 3회 반영)

## Definition of Done (매 Sprint 공통)
- [ ] 타입 힌트 + Pydantic 경계 계약
- [ ] 로깅 · 예외 처리
- [ ] pytest 통과
- [ ] 문서/README 갱신
- [ ] Conventional Commit + PR(리뷰 코멘트)
