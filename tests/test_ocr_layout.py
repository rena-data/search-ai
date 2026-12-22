"""레이아웃/컬럼 보존 OCR(extract_text_with_layout) 단위 테스트 — Tesseract 바이너리 불필요."""

from __future__ import annotations

import pytesseract
from PIL import Image
from pytesseract import Output

from doxa.core.config import Settings
from doxa.ocr.postprocess import clean_ocr_text
from doxa.ocr.tesseract import (
    TesseractEngine,
    extract_text_with_layout,
    reconstruct_layout_from_data,
)


def _table_ocr_dict() -> dict:
    """2행 3열 스캔 표를 모사한 pytesseract Output.DICT 목 데이터.

    - 같은 행 내 약간의 y 흔들림(±2px) 포함
    - 셀 내부 다중 단어는 좁은 간격(8px) → 공백(" ")
    - 컬럼 간 넓은 간격(120px+) → 탭("\\t")
    - 빈 문자열 / conf=-1 비단어 엔트리 및 블록 순서 섞임 포함
    """
    rows = [
        # (text, left, top, width, height, conf)
        ("", 0, 0, 500, 200, -1),  # 페이지/블록 더미 박스
        ("Item", 20, 40, 40, 20, 96),
        ("Name", 68, 41, 45, 20, 95),  # gap = 8 -> space
        ("Qty", 240, 39, 30, 20, 94),  # gap = 127 -> tab
        ("Price", 380, 40, 50, 20, 97),  # gap = 110 -> tab
        ("  ", 10, 80, 10, 10, 90),  # 공백 전용 엔트리(무시)
        ("Widget", 20, 90, 55, 20, 93),
        ("Pro", 83, 92, 30, 20, 92),  # gap = 8 -> space
        ("10", 242, 89, 24, 20, 98),  # gap = 129 -> tab
        ("1,200", 378, 91, 52, 20, 96),  # gap = 112 -> tab
        ("ignored", 50, 140, 40, 20, -1),  # 음수 신뢰도(무시)
    ]
    return {
        "text": [r[0] for r in rows],
        "left": [r[1] for r in rows],
        "top": [r[2] for r in rows],
        "width": [r[3] for r in rows],
        "height": [r[4] for r in rows],
        "conf": [r[5] for r in rows],
    }


def test_reconstruct_layout_preserves_table_rows_and_columns():
    text = reconstruct_layout_from_data(_table_ocr_dict())
    assert text == "Item Name\tQty\tPrice\nWidget Pro\t10\t1,200"


def test_reconstruct_layout_handles_out_of_order_columns_and_empty_data():
    # Tesseract가 컬럼별로 블록을 나누어 2열을 1열 뒤에 배치해도 y좌표로 같은 행 복원
    shuffled = {
        "text": ["항목", "사과", "가격", "3000원"],
        "left": [20, 20, 260, 260],
        "top": [30, 80, 32, 79],
        "width": [40, 40, 40, 60],
        "height": [20, 20, 20, 20],
        "conf": [95, 94, 96, 97],
    }
    assert reconstruct_layout_from_data(shuffled) == "항목\t가격\n사과\t3000원"
    assert reconstruct_layout_from_data({"text": [], "left": [], "top": [], "width": [], "height": []}) == ""


def test_extract_text_with_layout_calls_image_to_data_dict(monkeypatch):
    captured: dict = {}

    def fake_image_to_data(image, lang, config, output_type):
        captured["lang"] = lang
        captured["config"] = config
        captured["output_type"] = output_type
        return _table_ocr_dict()

    monkeypatch.setattr(pytesseract, "image_to_data", fake_image_to_data)
    img = Image.new("RGB", (200, 100), color="white")

    out = extract_text_with_layout(img, lang="kor+eng")
    assert captured["lang"] == "kor+eng"
    assert captured["output_type"] == Output.DICT
    assert out == "Item Name\tQty\tPrice\nWidget Pro\t10\t1,200"


def test_tesseract_engine_switches_on_preserve_layout_setting(monkeypatch):
    monkeypatch.setattr(pytesseract, "get_languages", lambda config="": ["eng"])
    called: list[str] = []

    def fake_to_data(image, lang, config, output_type):
        called.append("data")
        return _table_ocr_dict()

    def fake_to_string(image, lang, config):
        called.append("string")
        return "plain text"

    monkeypatch.setattr(pytesseract, "image_to_data", fake_to_data)
    monkeypatch.setattr(pytesseract, "image_to_string", fake_to_string)

    img = Image.new("RGB", (100, 50), color="white")

    engine_layout = TesseractEngine(lang="eng", preserve_layout=True)
    assert engine_layout.image_to_text(img) == "Item Name\tQty\tPrice\nWidget Pro\t10\t1,200"

    engine_plain = TesseractEngine(lang="eng", preserve_layout=False)
    assert engine_plain.image_to_text(img) == "plain text"
    assert called == ["data", "string"]


def test_settings_ocr_preserve_layout_env_and_clean_ocr_text_tabs(monkeypatch):
    assert Settings().ocr_preserve_layout is False
    monkeypatch.setenv("DOXA_OCR_PRESERVE_LAYOUT", "true")
    assert Settings().ocr_preserve_layout is True

    raw = "  항목   이름 \t 수량 \t 다 운 로 드  \n\n  사과 \t 10 \t 1,000 "
    assert clean_ocr_text(raw, preserve_tabs=True) == "항목 이름\t수량\t다운로드\n사과\t10\t1,000"
    assert clean_ocr_text(raw, preserve_tabs=False) == "항목 이름 수량다운로드\n사과 10 1,000"
