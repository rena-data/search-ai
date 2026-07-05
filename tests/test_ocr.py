"""OCR 계층 테스트 — 이미지/스캔 PDF에서 글자를 뽑는지 검증."""

from __future__ import annotations

import shutil

import pytest
from PIL import Image

from doxa.ocr import clean_ocr_text, get_ocr_engine
from doxa.parsers.registry import parse_document
from scripts.generate_samples import make_image, make_scanned_pdf

# Tesseract 바이너리가 없으면 OCR 실행 테스트는 스킵(ES/Ollama/ST와 동일한 선택적 시스템 의존성 패턴).
requires_tesseract = pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="Tesseract 미설치"
)


def test_clean_ocr_text_collapses_whitespace():
    assert clean_ocr_text("  hello   world \n\n\n  foo  \n") == "hello world\nfoo"


def test_clean_ocr_text_collapses_spaced_hangul():
    # OCR이 음절마다 넣은 공백('다 운 로 드')을 붙인다(낱글자 3연속↑ 런만)
    assert clean_ocr_text("다 운 로 드 및 실 행") == "다운로드및실행"
    assert clean_ocr_text("AICE 플 랫 폼 에 서") == "AICE 플랫폼에서"
    # 정상 단어(2글자 이상)는 그대로 유지
    assert clean_ocr_text("실습 안내 가이드") == "실습 안내 가이드"


@requires_tesseract
def test_engine_reads_image_text(tmp_path):
    path = make_image(tmp_path / "s.png", "OCR TEST 2024")
    text = get_ocr_engine().image_to_text(Image.open(path))
    assert "OCR" in text.upper()


@requires_tesseract
def test_image_parser_via_registry(tmp_path):
    doc = parse_document(make_image(tmp_path / "s.png", "HELLO OCR"))
    assert doc.filetype == "image"
    assert doc.page_count == 1
    assert "OCR" in doc.text.upper()


@requires_tesseract
def test_scanned_pdf_falls_back_to_ocr(tmp_path):
    # 텍스트 레이어 없는 PDF → PdfParser 가 자동으로 OCR 폴백
    doc = parse_document(make_scanned_pdf(tmp_path / "scan.pdf", "SCANNED OCR 2024"))
    assert doc.filetype == "pdf"
    assert "OCR" in doc.text.upper()
