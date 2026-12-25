"""Lightweight, conservative page text ordering using existing PyMuPDF geometry.

The optional heuristic is intended for horizontal LTR two-column documents, not
a full page segmentation or OCR engine. Native extraction remains the fallback.
"""
from dataclasses import dataclass
from statistics import median

import pymupdf as fitz


@dataclass
class _Line:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def mid_y(self) -> float:
        return (self.y0 + self.y1) / 2


def read_page_text(page: fitz.Page, order: str) -> tuple[str, str]:
    """Return text and the ordering actually used."""
    native = page.get_text()
    if order == "native" or not native.strip():
        return native, "native"

    # Ignore image bytes in text dictionaries; preserving them can be costly.
    geometry = page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
    lines = []
    for block in geometry.get("blocks", []):
        for row in block.get("lines", []):
            text = "".join(span["text"] for span in row["spans"])
            if not text.strip():
                continue
            # Directional scripts and rotated text are outside this heuristic.
            if row.get("wmode", 0) != 0 or row.get("dir") != (1.0, 0.0):
                return native, "native"
            if any("\u0590" <= c <= "\u08ff" for c in text):
                return native, "native"
            lines.append(_Line(*row["bbox"], text))

    if len(lines) < 6:
        return native, "native"

    middle = page.cropbox.width / 2
    tolerance = page.cropbox.width * 0.012
    typical_height = median(line.y1 - line.y0 for line in lines)
    if typical_height <= 0:
        return native, "native"

    def side(line: _Line) -> int:
        if line.x1 <= middle - tolerance:
            return -1
        if line.x0 >= middle + tolerance:
            return 1
        return 0

    # A wide paragraph/heading splits column groups. Large vertical gaps
    # likewise separate headings/footnotes from the two-column body.
    ordered = []
    band = []
    used_columns = False

    def flush():
        nonlocal used_columns
        if not band:
            return
        left = [line for line in band if side(line) == -1]
        right = [line for line in band if side(line) == 1]
        paired = min(len(left), len(right)) >= 3 and (
            min(max(x.y1 for x in left), max(x.y1 for x in right))
            - max(min(x.y0 for x in left), min(x.y0 for x in right))
        ) >= typical_height * 1.5
        if paired:
            ordered.extend(left)
            ordered.extend(right)
            used_columns = True
        else:
            ordered.extend(band)
        band.clear()

    last_y = None
    for line in sorted(lines, key=lambda x: (round(x.mid_y, 1), x.x0)):
        if last_y is not None and line.mid_y - last_y > typical_height * 3:
            flush()
        if side(line) == 0:
            flush()
            ordered.append(line)
        else:
            band.append(line)
        last_y = line.mid_y
    flush()

    if not used_columns:
        return native, "native"
    return "\n".join(line.text for line in ordered) + "\n", "two_column_heuristic"
