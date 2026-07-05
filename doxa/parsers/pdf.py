"""PDF 파서 — PyMuPDF(fitz).

빠르고 텍스트 레이어 추출에 강하다. **텍스트 레이어가 없는 스캔 페이지**는 이미지로
렌더링해 OCR로 폴백한다. 표 추출이 필요해지면 pdfplumber를 여기서 보강한다(지금은 YAGNI).

성능(Sprint 10): OCR은 페이지당 수백 ms~수 초로 느리고 스캔책은 페이지가 많다.
fitz 렌더링은 스레드 안전하지 않으므로 **렌더는 순차로 이미지만 만들고, 느린 OCR은
스레드풀로 병렬 처리**한다(Tesseract는 subprocess라 GIL을 놓아 스레드 효과가 있다).
"""

from __future__ import annotations

import logging
from collections import Counter
from pathlib import Path

import fitz  # PyMuPDF

from doxa.core.config import get_settings
from doxa.core.exceptions import ParserError
from doxa.models.document import ParsedDocument
from doxa.parsers.base import Parser

logger = logging.getLogger(__name__)


def _looks_garbage(text: str) -> bool:
    """깨진 폰트(ToUnicode 누락)로 같은 한글 글자가 비정상 반복되는지 판단.

    예: '플플플플…'처럼 한 글자가 한글의 20% 넘게 차지하면 추출 실패로 보고 OCR로 폴백.
    정상 한글은 음절이 다양해 한 글자가 이 비율을 넘지 않는다.
    """
    korean = [c for c in text if "가" <= c <= "힣"]
    if len(korean) < 30:  # 판단 근거 부족
        return False
    return Counter(korean).most_common(1)[0][1] / len(korean) > 0.2


class PdfParser(Parser):
    suffixes = (".pdf",)

    def parse(self, path: Path) -> ParsedDocument:
        try:
            doc = fitz.open(str(path))
        except Exception as exc:  # 손상/암호화 파일 등
            raise ParserError(f"PDF 열기 실패: {path.name}") from exc

        settings = get_settings()
        batch = max(1, settings.ocr_batch_pages)  # 렌더된 PNG 누적 상한(초대형 스캔본 메모리 보호)
        try:
            page_count = doc.page_count
            pages: list[str] = [""] * page_count
            pending: list[tuple[int, bytes]] = []  # (페이지 인덱스, 렌더된 PNG)
            for i, page in enumerate(doc):
                try:
                    text = page.get_text()
                    if not text.strip() or _looks_garbage(text):  # 스캔/깨진 폰트 → OCR 폴백
                        # 렌더링(fitz)은 순차로, 느린 OCR은 배치 단위 병렬 처리(메모리 상한 유지).
                        pending.append((i, page.get_pixmap(dpi=300).tobytes("png")))
                        if len(pending) >= batch:
                            for j, t in _ocr_pages_parallel(pending):
                                pages[j] = t
                            pending = []
                    else:
                        # get_text()는 표 셀 텍스트도 이미 포함하므로 find_tables 마크다운을 덧붙이면
                        # 같은 내용이 이중 색인돼 BM25 가중을 왜곡한다 → 네이티브 텍스트만 사용.
                        pages[i] = text
                except Exception:  # 한 페이지 렌더/추출 실패가 전체 색인을 막지 않도록 격리
                    logger.warning("PDF 페이지 %d 처리 실패 → 건너뜀", i, exc_info=True)
        finally:
            doc.close()

        for j, t in _ocr_pages_parallel(pending):  # 남은 배치(문서 닫은 뒤 OK)
            pages[j] = t

        return ParsedDocument(
            filename=path.name,
            filetype="pdf",
            page_count=page_count,
            pages=pages,
        )


def _ocr_pages_parallel(jobs: list[tuple[int, bytes]]) -> list[tuple[int, str]]:
    """렌더된 페이지 이미지들을 병렬 OCR 한다. 반환은 (페이지 인덱스, 텍스트) 목록.

    각 작업은 fitz 문서와 무관한 순수 PNG 바이트라 스레드 안전하다. ``ThreadPoolExecutor.map``
    은 입력 순서를 보존하므로 결과 인덱스도 그대로 유지된다.
    ponytail: 렌더된 PNG를 메모리에 모아두는 상한이 있다(초대형 스캔본이면 배치 렌더로 분할).
    """
    if not jobs:
        return []
    from concurrent.futures import ThreadPoolExecutor

    def _one(job: tuple[int, bytes]) -> tuple[int, str]:
        try:
            return (job[0], _ocr_png(job[1]))
        except Exception:  # 한 페이지 OCR 실패 → 빈 텍스트(전체 중단 방지)
            logger.warning("페이지 OCR 실패 → 건너뜀", exc_info=True)
            return (job[0], "")

    workers = min(len(jobs), max(1, get_settings().ocr_workers))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_one, jobs))


def _ocr_png(png: bytes) -> str:
    """렌더된 페이지 PNG → OCR 텍스트(필요할 때만 OCR 엔진 로드)."""
    import io

    from PIL import Image

    from doxa.ocr import clean_ocr_text, get_ocr_engine

    image = Image.open(io.BytesIO(png))
    return clean_ocr_text(get_ocr_engine().image_to_text(image))
