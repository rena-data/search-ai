"""Tesseract OCR 엔진.

설정된 언어(기본 kor+eng) 중 **실제 설치된 언어팩만** 사용하고, 없는 언어는
경고 로그와 함께 제외한다(예: kor 미설치 시 eng로 폴백). 그래서 언어팩이 빠져도
앱이 죽지 않는다.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from statistics import median

import pytesseract
from PIL import Image, ImageOps
from pytesseract import Output

from doxa.core.config import get_settings
from doxa.core.exceptions import OCRError

logger = logging.getLogger(__name__)

# oem 1(LSTM) · psm 3(자동 페이지 분할) · 낱글자 사이 공백 보존
_TESS_CONFIG = "--oem 1 --psm 3 -c preserve_interword_spaces=1"


_MAX_OCR_PX = 40_000_000  # 업스케일 결과 총 픽셀 상한 — 길쭉한 이미지 폭탄이 수 GB로 부풀어 OOM 나는 것 방지


@dataclass(frozen=True)
class _WordBox:
    text: str
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def center_y(self) -> float:
        return self.top + self.height / 2.0


def reconstruct_layout_from_data(data: dict, column_gap_ratio: float = 2.0) -> str:
    """pytesseract.image_to_data(Output.DICT) 결과에서 행/열 구조를 복원한다.

    단어의 수직 중심(y)으로 같은 행을 묶고, 행 내 인접 단어 간 수평 간격이
    기준(중위 글자 높이 * column_gap_ratio) 이상이면 탭(\\t)을 삽입해
    스캔 표의 컬럼 정렬을 보존한다.
    """
    texts = data.get("text") or []
    lefts = data.get("left") or []
    tops = data.get("top") or []
    widths = data.get("width") or []
    heights = data.get("height") or []
    confs = data.get("conf")

    words: list[_WordBox] = []
    n = min(len(texts), len(lefts), len(tops), len(widths), len(heights))
    for i in range(n):
        word = str(texts[i]).strip()
        if not word:
            continue
        if confs is not None and i < len(confs):
            try:
                if float(confs[i]) < 0:
                    continue
            except (TypeError, ValueError):
                pass
        words.append(
            _WordBox(
                text=word,
                left=int(lefts[i]),
                top=int(tops[i]),
                width=int(widths[i]),
                height=int(heights[i]),
            )
        )

    if not words:
        return ""

    positive_heights = [w.height for w in words if w.height > 0]
    median_h = float(median(positive_heights)) if positive_heights else 20.0
    y_tolerance = max(1.0, median_h * 0.6)
    col_gap_px = max(1.0, median_h * column_gap_ratio)

    # 수직 중심(y) → 좌측(x) 순으로 정렬 후 같은 행 클러스터링
    words.sort(key=lambda w: (w.center_y, w.left))
    lines: list[tuple[float, list[_WordBox]]] = []
    for box in words:
        if lines and abs(box.center_y - lines[-1][0]) <= y_tolerance:
            avg_y, row = lines[-1]
            row.append(box)
            new_avg = (avg_y * (len(row) - 1) + box.center_y) / len(row)
            lines[-1] = (new_avg, row)
        else:
            lines.append((box.center_y, [box]))

    rendered_lines: list[str] = []
    for _, row in lines:
        row.sort(key=lambda w: w.left)
        parts = [row[0].text]
        for prev, curr in zip(row, row[1:], strict=False):
            gap = curr.left - prev.right
            sep = "\t" if gap >= col_gap_px else " "
            parts.append(f"{sep}{curr.text}")
        rendered_lines.append("".join(parts))

    return "\n".join(rendered_lines)


def extract_text_with_layout(
    image: Image.Image,
    lang: str = "eng",
    config: str = _TESS_CONFIG,
    column_gap_ratio: float = 2.0,
) -> str:
    """추가 의존성 없이 image_to_data(Output.DICT)로 행·컬럼 레이아웃을 보존해 OCR한다."""
    data = pytesseract.image_to_data(
        image,
        lang=lang,
        config=config,
        output_type=Output.DICT,
    )
    return reconstruct_layout_from_data(data, column_gap_ratio=column_gap_ratio)


def _preprocess(image: Image.Image) -> Image.Image:
    """OCR 인식률 향상: 흑백 + 대비 스트레치 + 작은 이미지 업스케일(≈300dpi 효과)."""
    img = ImageOps.autocontrast(image.convert("L"))
    if img.width < 1600:  # 글자가 작으면 인식률이 급락 → 키운다
        # 폭을 2000까지 키우되, 총 픽셀이 상한을 넘지 않게 스케일을 제한
        scale = min(2000 / img.width, (_MAX_OCR_PX / (img.width * img.height)) ** 0.5)
        if scale > 1:
            img = img.resize((round(img.width * scale), round(img.height * scale)))
    return img


class TesseractEngine:
    def __init__(self, lang: str | None = None, preserve_layout: bool | None = None) -> None:
        settings = get_settings()
        requested = (lang or settings.ocr_lang).split("+")
        try:
            available = set(pytesseract.get_languages(config=""))
        except Exception:  # tesseract 미설치/오류 → eng 로 시도
            available = set()

        usable = [x for x in requested if x in available] or ["eng"]
        missing = [x for x in requested if x not in available]
        if missing:
            logger.warning(
                "Tesseract 언어팩 없음: %s → 사용 언어: %s "
                "(한글은 `brew install tesseract-lang` 또는 kor.traineddata 설치 필요)",
                missing,
                usable,
            )
        self.lang = "+".join(usable)
        self.preserve_layout = (
            settings.ocr_preserve_layout if preserve_layout is None else preserve_layout
        )

    def image_to_text(self, image: Image.Image) -> str:
        try:
            preprocessed = _preprocess(image)
            if self.preserve_layout:
                return extract_text_with_layout(
                    preprocessed, lang=self.lang, config=_TESS_CONFIG
                )
            return pytesseract.image_to_string(
                preprocessed, lang=self.lang, config=_TESS_CONFIG
            )
        except Exception as exc:
            raise OCRError(f"OCR 실패: {exc}") from exc
