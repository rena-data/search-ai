"""테스트/데모용 샘플 문서 생성기.

- 실행:  ``python scripts/generate_samples.py``  → ``data/samples/`` 에 포맷별 샘플 생성.
- 테스트:  이 함수들을 import 해 tmp 디렉터리에 샘플을 만들어 파싱을 검증한다.

한 곳에서 생성 로직을 관리해 데모용·테스트용 중복을 막는다.
"""

from __future__ import annotations

from pathlib import Path

# DOCX/PPTX/XLSX 는 텍스트를 XML로 저장 → 한글 그대로 검증 가능.
SAMPLE_TEXT = "한글 매출 보고서\n2024년 4분기 매출은 전년 대비 12% 증가했다."
# PDF 는 PyMuPDF 기본 폰트가 한글 미지원 → 합성 샘플만 영문 사용(실제 한글 PDF 추출은 정상).
PDF_SAMPLE_TEXT = "Quarterly Sales Report: Q4 revenue up 12 percent."


def make_docx(path: Path, text: str = SAMPLE_TEXT) -> Path:
    from docx import Document

    doc = Document()
    for line in text.split("\n"):
        doc.add_paragraph(line)
    doc.save(str(path))
    return path


def make_pptx(
    path: Path,
    slides: tuple[str, ...] = ("표지: 매출 보고서", "본문: 4분기 매출 12% 증가"),
) -> Path:
    from pptx import Presentation

    prs = Presentation()
    blank = prs.slide_layouts[6]  # 빈 레이아웃
    for content in slides:
        slide = prs.slides.add_slide(blank)
        box = slide.shapes.add_textbox(0, 0, prs.slide_width, prs.slide_height)
        box.text_frame.text = content
    prs.save(str(path))
    return path


def make_xlsx(path: Path) -> Path:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "매출"
    ws.append(["분기", "매출"])
    ws.append(["4Q", 1200])
    wb.save(str(path))
    return path


def make_pdf(path: Path, text: str = PDF_SAMPLE_TEXT) -> Path:
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    doc.save(str(path))
    doc.close()
    return path


def _load_font(size: int):
    from PIL import ImageFont

    for candidate in (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ):
        try:
            return ImageFont.truetype(candidate, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _text_image(text: str, size: tuple[int, int] = (700, 220)):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", size, "white")
    ImageDraw.Draw(img).text((20, 70), text, fill="black", font=_load_font(48))
    return img


def make_image(path: Path, text: str = "OCR TEST 2024") -> Path:
    _text_image(text).save(str(path))
    return path


def make_scanned_pdf(path: Path, text: str = "SCANNED OCR 2024") -> Path:
    """텍스트 레이어 없이 이미지만 있는 PDF(=스캔본 흉내)를 생성한다."""
    import io

    import fitz

    buf = io.BytesIO()
    _text_image(text).save(buf, format="PNG")
    doc = fitz.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(str(path))
    doc.close()
    return path


def make_csv(path: Path) -> Path:
    import csv

    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["분기", "매출", "메모"])
        writer.writerow(["4Q", 1200, "전년 대비 12% 증가"])
    return path


def make_md(path: Path, text: str = "# 매출 보고서\n\n2024년 4분기 매출은 전년 대비 12% 증가했다.") -> Path:
    path.write_text(text, encoding="utf-8")
    return path


if __name__ == "__main__":
    out = Path("data/samples")
    out.mkdir(parents=True, exist_ok=True)
    make_pdf(out / "sample.pdf")
    make_docx(out / "sample.docx")
    make_pptx(out / "sample.pptx")
    make_xlsx(out / "sample.xlsx")
    make_csv(out / "sample.csv")
    make_md(out / "sample.md")
    make_image(out / "sample.png")
    make_scanned_pdf(out / "scanned.pdf")
    print(f"샘플 생성 완료 → {out}/  (pdf, docx, pptx, xlsx, csv, md, png, scanned-pdf)")
