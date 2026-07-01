# DoXA API 컨테이너 (Sprint 1: 최소 구성).
# 전체 멀티서비스 구성(ES/Streamlit)은 Phase 12(Sprint 9)에서 확장.
FROM python:3.11-slim

WORKDIR /app

# 의존성을 먼저 복사·설치 → 소스 변경 시에도 레이어 캐시 재사용.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY doxa ./doxa

EXPOSE 8000
CMD ["uvicorn", "doxa.main:app", "--host", "0.0.0.0", "--port", "8000"]
