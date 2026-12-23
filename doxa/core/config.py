"""애플리케이션 설정 — pydantic-settings 기반 12-factor 설정 로딩.

환경변수(`DOXA_` 접두사) 또는 `.env` 파일에서 값을 읽어 **타입 검증**한다.
`get_settings()`는 ``@lru_cache``로 캐시되어 앱 전역에서 단일 인스턴스를 공유한다(싱글턴).
왜 pydantic-settings인가: 오타/타입 오류를 부팅 시점에 잡고, 설정을 코드가 아닌
환경으로 밀어내(12-factor) 로컬/도커/운영을 같은 이미지로 돌릴 수 있기 때문.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """환경 기반 애플리케이션 설정."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="DOXA_",
        extra="ignore",
    )

    # --- 앱 기본 ---
    app_name: str = "DoXA Enterprise AI Search"
    app_env: Literal["local", "dev", "prod"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # --- CORS (개발용 기본 allowlist: Streamlit 기본 포트) ---
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:8501"])

    # --- 외부 의존성 ---
    es_url: str = "http://localhost:9200"
    es_index: str = "doxa-chunks"
    ollama_host: str = "http://localhost:11434"
    llm_model: str = "qwen2.5:7b"  # 로컬 LLM(Ollama). 지시준수·요약 양호. 가벼운 3b는 DOXA_LLM_MODEL로
    # 한글 특화 SBERT(768-dim, ~440MB, prefix 불필요). 다국어/고품질은
    # intfloat/multilingual-e5-* 또는 BAAI/bge-m3 로 교체 가능.
    embedding_model: str = "jhgan/ko-sroberta-multitask"
    ocr_lang: str = "kor+eng"  # Tesseract 언어(설치된 것만 사용, 없으면 자동 폴백)
    ocr_workers: int = 4  # 스캔 PDF 페이지 병렬 OCR 워커 수. 하드웨어에 맞춰 DOXA_OCR_WORKERS로 조정
    ocr_batch_pages: int = 16  # 스캔 PDF 렌더 배치 크기(메모리 상한 — 초대형 스캔본에서 PNG 누적 방지)
    ocr_preserve_layout: bool = False  # OCR 시 표/다단 컬럼 간격을 탭(\t)으로 보존(DOXA_OCR_PRESERVE_LAYOUT)
    extract_tables: bool = True  # DOCX 표 셀을 본문에 함께 색인(PDF는 get_text가 이미 표 텍스트 포함)
    # 재랭킹(cross-encoder): 후보를 넉넉히 뽑아 (질문, 청크) 쌍을 재채점 → 상위 정밀도↑.
    # sentence-transformers를 재사용하므로 신규 의존성 없음. 모델은 최초 사용 시 lazy 로드(~470MB).
    rerank_enabled: bool = True
    rerank_model: str = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"  # 다국어(한글 포함) MiniLM 재랭커
    rerank_candidates: int = 20  # 재랭킹 전 뽑을 후보 수(이 중 size개로 재정렬)
    max_upload_mb: int = 50  # /upload 파일 크기 상한(MB). 초과 시 413 — OCR 등 무거운 처리 전에 거절
    docs_dir: str = "data/inbox"  # 폴더 자동 색인 기본 경로(scripts.ingest_folder). 절대경로 지정 가능

    # --- 인증 & 문서 ACL/RBAC (기본 비활성화 → 기존 테스트·로컬 데모 100% 하위호환) ---
    api_auth_enabled: bool = False
    api_keys_json: str = ""  # {"<key>": {"username": "...", "roles": ["..."], "department": "..."}}
    auth_users_json: str = ""  # {"<user>": {"password": "...", "roles": ["..."], "department": "..."}}
    jwt_secret: str = ""  # HS256 서명 키(운영 시 충분히 긴 무작위 문자열 필수)
    jwt_expire_minutes: int = 480  # JWT 만료 시간(분, 기본 8시간)
    default_access_roles: list[str] = Field(default_factory=lambda: ["public"])

    # --- OIDC / JWKS 외부 IdP 연동 (선택, 기본 비활성화) ---
    oidc_enabled: bool = False
    oidc_issuer: str = ""
    oidc_audience: str = ""
    oidc_jwks_url: str = ""
    oidc_jwks_ttl_seconds: int = 300
    oidc_min_refresh_interval_seconds: float = 30.0
    oidc_roles_claim: str = "roles"
    oidc_department_claim: str = "department"
    oidc_username_claim: str = "preferred_username"
    oidc_default_roles: list[str] = Field(default_factory=lambda: ["public"])

    # --- 쿼리 결과 LRU/TTL 캐시 (ACL 격리 키 기반, 문서 변경 시 자동 무효화) ---
    query_cache_enabled: bool = True
    query_cache_max_size: int = 256
    query_cache_ttl_seconds: float = 60.0


@lru_cache
def get_settings() -> Settings:
    """캐시된 설정 싱글턴을 반환한다."""
    return Settings()
