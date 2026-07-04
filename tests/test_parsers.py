"""파서 4종 테스트 — 생성한 샘플을 파싱해 본문/메타데이터를 검증한다."""

from __future__ import annotations

import pytest

from doxa.core.exceptions import ParserError
from doxa.parsers.registry import get_parser, parse_document
from scripts.generate_samples import (
    make_csv,
    make_docx,
    make_md,
    make_pdf,
    make_pptx,
    make_xlsx,
)


def test_docx(tmp_path):
    doc = parse_document(make_docx(tmp_path / "s.docx"))
    assert doc.filetype == "docx"
    assert "매출" in doc.text
    assert doc.page_count == 1


def test_pptx(tmp_path):
    doc = parse_document(make_pptx(tmp_path / "s.pptx"))
    assert doc.filetype == "pptx"
    assert doc.page_count == 2
    assert "매출" in doc.text


def test_xlsx(tmp_path):
    doc = parse_document(make_xlsx(tmp_path / "s.xlsx"))
    assert doc.filetype == "xlsx"
    assert "매출" in doc.text
    assert "1200" in doc.text


def test_pdf(tmp_path):
    doc = parse_document(make_pdf(tmp_path / "s.pdf", "Quarterly Sales Report Q4"))
    assert doc.filetype == "pdf"
    assert "Quarterly" in doc.text
    assert doc.page_count == 1


def test_csv(tmp_path):
    doc = parse_document(make_csv(tmp_path / "s.csv"))
    assert doc.filetype == "csv"
    assert "매출" in doc.text
    assert "1200" in doc.text


def test_md(tmp_path):
    doc = parse_document(make_md(tmp_path / "s.md"))
    assert doc.filetype == "md"  # 확장자 기반(md/markdown/txt 각각)
    assert "매출" in doc.text


def test_hwp_bad_file_raises(tmp_path):
    f = tmp_path / "x.hwp"
    f.write_bytes(b"not a real hwp file")
    with pytest.raises(ParserError):
        parse_document(f)


def test_registry_picks_by_extension(tmp_path):
    assert get_parser(make_docx(tmp_path / "s.docx")).__class__.__name__ == "DocxParser"


def test_unsupported_format_raises(tmp_path):
    f = tmp_path / "note.xyz"  # 실제 미지원 확장자(.txt는 이제 지원)
    f.write_text("hi")
    with pytest.raises(ParserError):
        get_parser(f)


def test_parallel_ocr_preserves_page_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """병렬 OCR이 페이지 인덱스와 텍스트를 정확히 매핑한다(순서 뒤섞여도 유지)."""
    from doxa.parsers import pdf

    monkeypatch.setattr(pdf, "_ocr_png", lambda png: png.decode())  # PNG 바이트를 그대로 텍스트로
    jobs = [(0, b"first"), (2, b"third"), (1, b"second")]  # 인덱스가 섞여 들어와도
    assert dict(pdf._ocr_pages_parallel(jobs)) == {0: "first", 1: "second", 2: "third"}
    assert pdf._ocr_pages_parallel([]) == []  # 빈 경우


def test_docx_page_count_reads_app_xml(tmp_path):
    """Word가 저장한 docProps/app.xml의 <Pages>를 읽고, 없으면 1로 폴백한다."""
    import zipfile

    from doxa.parsers.docx import _docx_page_count

    p = tmp_path / "x.docx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr(
            "docProps/app.xml",
            '<?xml version="1.0"?><Properties '
            'xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
            "<Pages>7</Pages></Properties>",
        )
    assert _docx_page_count(p) == 7
    plain = tmp_path / "y.docx"
    with zipfile.ZipFile(plain, "w") as z:
        z.writestr("dummy.txt", "x")
    assert _docx_page_count(plain) == 1


def test_docx_extracts_table_cells(tmp_path):
    """네이티브 DOCX 표의 셀 텍스트가 본문에 함께 추출된다."""
    from docx import Document

    p = tmp_path / "t.docx"
    d = Document()
    d.add_paragraph("문단 내용")
    tbl = d.add_table(rows=1, cols=2)
    tbl.rows[0].cells[0].text = "매출"
    tbl.rows[0].cells[1].text = "1000만원"
    d.save(str(p))
    doc = parse_document(p)
    assert "문단 내용" in doc.text
    assert "매출" in doc.text and "1000만원" in doc.text
