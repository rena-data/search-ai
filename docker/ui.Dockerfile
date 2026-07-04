# DoXA Streamlit UI 컨테이너.
# UI는 백엔드 API를 HTTP로만 호출한다(doxa 패키지 import 없음) → 무거운 의존성
# (torch·es 등) 없이 streamlit 계열만 설치해 이미지를 가볍게 유지.
FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir "streamlit>=1.35.0" "altair>=5.0.0" "pandas>=2.0.0"

COPY ui ./ui

EXPOSE 8501
# 컨테이너 안에서는 0.0.0.0 바인딩(호스트에서 127.0.0.1:8501로만 노출).
CMD ["streamlit", "run", "ui/streamlit_app.py", \
     "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
