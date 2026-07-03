"""HWP(한글) 파서 — HWP5(OLE) 본문 텍스트 추출 (best-effort).

HWP5는 OLE 복합 파일. BodyText/SectionN 스트림(대개 zlib 압축)의 문단텍스트(PARA_TEXT)
레코드에서 UTF-16LE 글자를 뽑고 제어문자는 걸러낸다. 표·글상자 등 복잡한 구조는 일부
손실될 수 있다. 신형 .hwpx(zip+xml)는 별도 파서가 필요하다(현재 미지원).
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import olefile

from doxa.core.exceptions import ParserError
from doxa.models.document import ParsedDocument
from doxa.parsers.base import Parser, fs_created_at

_PARA_TEXT = 0x43  # HWPTAG_PARA_TEXT
_EXT_CTRL = {1, 2, 3, 4, 5, 11, 12, 14, 15, 16, 17, 18, 21, 22, 23}  # 8-단위 확장 제어문자


def _para_text(data: bytes) -> str:
    out: list[str] = []
    i, end = 0, len(data) - 1
    while i < end:
        code = data[i] | (data[i + 1] << 8)
        i += 2
        if code in (10, 13):
            out.append("\n")
        elif code < 32:
            if code in _EXT_CTRL:
                i += 14  # 제어문자 데이터 7단위(14바이트) 건너뜀
        else:
            out.append(chr(code))
    return "".join(out)


def _section_text(raw: bytes) -> str:
    texts, i, n = [], 0, len(raw)
    while i + 4 <= n:
        header = struct.unpack_from("<I", raw, i)[0]
        i += 4
        tag = header & 0x3FF
        size = (header >> 20) & 0xFFF
        if size == 0xFFF:
            size = struct.unpack_from("<I", raw, i)[0]
            i += 4
        record = raw[i : i + size]
        i += size
        if tag == _PARA_TEXT:
            texts.append(_para_text(record))
    return "\n".join(t for t in texts if t.strip())


class HwpParser(Parser):
    suffixes = (".hwp",)

    def parse(self, path: Path) -> ParsedDocument:
        try:
            ole = olefile.OleFileIO(str(path))
        except Exception as exc:
            raise ParserError(f"HWP 열기 실패: {path.name}") from exc
        try:
            compressed = self._compressed(ole)
            sections = sorted(
                (e for e in ole.listdir() if len(e) == 2 and e[0] == "BodyText"
                 and e[1].startswith("Section")),
                key=lambda e: int(e[1][7:]),
            )
            pages = []
            for entry in sections:
                data = ole.openstream(entry).read()
                if compressed:
                    data = zlib.decompress(data, -15)  # raw deflate
                pages.append(_section_text(data))
        except Exception as exc:
            raise ParserError(f"HWP 파싱 실패: {path.name}") from exc
        finally:
            ole.close()

        text = "\n".join(p for p in pages if p.strip())
        return ParsedDocument(
            filename=path.name,
            filetype="hwp",
            created_at=fs_created_at(path),
            page_count=len(pages) or 1,
            pages=pages or [""],
            text=text,
        )

    @staticmethod
    def _compressed(ole: olefile.OleFileIO) -> bool:
        try:
            return bool(ole.openstream("FileHeader").read()[36] & 0x01)
        except Exception:
            return True
