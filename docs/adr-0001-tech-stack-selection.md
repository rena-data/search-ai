# ADR-0001: 기술 스택 선정

- 상태: 채택(Accepted)
- 일자: 2026-07-01
- 맥락: 개인 포트폴리오 성격의 엔터프라이즈 문서 검색(RAG) 시스템. **비용 0**, 입문자
  진입장벽, 한국어 문서 품질, 온프레미스(데이터 외부 유출 0) 스토리를 동시에 만족해야 함.

## 결정

| 영역 | 선택 | 대안 | 근거 |
|---|---|---|---|
| LLM(RAG) | **Ollama(로컬)** 기본, 설정으로 모델 교체(OpenAI는 필요 시 추가) | OpenAI 단독 | 비용 0·데이터 외부유출 0. GPU 없어도 Mac Metal/CPU로 데모 가능. 리뷰어가 API 키 없이 실행. |
| 임베딩 | **jhgan/ko-sroberta-multitask(로컬, 768-dim, ~440MB)** | BGE-M3(2.2GB)·multilingual-e5·OpenAI | 한글 의미 분리력 우수(데모에서 무관 문서 0.03), prefix 불필요, 노트북에서 가벼움. 무거운 다국어는 e5/bge-m3로 교체. |
| OCR | **Tesseract(kor)** 기본, `OCREngine` 뒤 PaddleOCR 선택 | PaddleOCR 단독 | 이미 설치·무료·입문 난이도 낮음. 표 인식이 필요해지는 Phase 4에서 PaddleOCR로 교체. |
| 검색엔진 | **Elasticsearch 8.x**(단일노드·security off, 로컬 docker) | OpenSearch | BM25+kNN 하이브리드, 자료 풍부, 무료 로컬 실행. |
| 패키징 | **requirements.txt**(런타임/개발 분리) | poetry/uv | 기존 프로젝트 관례 일치, lock/editable install 불필요. |
| 아키텍처 | 실용적 레이어드(포트-어댑터는 교체점 2개↑에만) | 정통 Clean Arch 전 계층 | 학습 가치는 살리되 투기적 추상화(YAGNI) 배제. |

## 결과
- 장점: 전 구간 무료·로컬 실행, 한국어 품질, 온프레미스 서사, 낮은 진입장벽.
- 트레이드오프: 로컬 LLM/임베딩은 대형 상용 대비 품질·속도 열위 → 인터페이스로 교체 여지 확보.
- 되돌리기: **파서**는 인터페이스(ABC, 다수 구현) 뒤라 새 포맷은 클래스 1개 추가로 가능.
  **OCR·LLM·임베딩**은 지금 단일 백엔드라 concrete 클래스이며, 두 번째 백엔드(PaddleOCR·OpenAI)가
  실제로 필요해지면 그때 포트(ABC)를 추출한다(YAGNI, 코드의 docstring과 일치).
