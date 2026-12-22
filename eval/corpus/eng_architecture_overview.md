# DoXA 서비스 아키텍처 개요

## 전체 시스템 구성
DoXA 사내 검색 플랫폼은 **FastAPI 백엔드**, **Elasticsearch 8.x 검색 엔진**, **Ollama 로컬 LLM**, **Redis 캐시**로 구성된 마이크로서비스 아키텍처를 채택한다.

## 하이브리드 검색 파이프라인
1. **문서 색인**: PDF·DOCX·HWP·이미지에서 텍스트를 추출(스캔본은 Tesseract OCR)한 뒤 800자 슬라이딩 윈도우(오버랩 100자)로 청킹한다.
2. **임베딩 및 저장**: `jhgan/ko-sroberta-multitask`(768차원) 모델로 벡터화하여 Elasticsearch의 `nori` 형태소 텍스트 필드와 `dense_vector` 필드에 동시 색인한다.
3. **검색 및 재랭킹**: BM25와 kNN 벡터 검색 결과를 RRF(Reciprocal Rank Fusion, k=60)로 결합하고, Cross-Encoder 모델로 상위 20개 후보를 재정렬해 정밀도를 높인다.
4. **답변 생성**: 검색된 상위 청크를 근거로 로컬 LLM이 한국어 요약 답변과 출처 인용 번호를 생성한다.
