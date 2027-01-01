"""Reading a Source PDF: pypdfium2 for rendering/bookmarks/metadata, pdfminer for text."""

import re
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pypdfium2 as pdfium
from pdfminer.converter import PDFPageAggregator
from pdfminer.layout import (
    LAParams,
    LTAnno,
    LTChar,
    LTCurve,
    LTFigure,
    LTImage,
    LTPage,
    LTTextContainer,
    LTTextLine,
)
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.pdfpage import PDFPage
from PIL import Image

from pdf2kindle.legacy import bijoy
from pdf2kindle.model import Figure, Line, TocEntry

_SPACES = re.compile(r"[ \t ]+")
_CELL = 6.0  # points; grid used to group line art into drawings
_MIN_SHAPES = 3
_BOLD = re.compile(r"bold|black|heavy|semibold|,b$", re.IGNORECASE)


@dataclass
class RawPage:
    """pdfminer's view of one page before classification."""

    index: int
    width: float
    height: float
    lines: list[Line] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)
    chars: int = 0
    legacy_chars: int = 0

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


# PDFium is not thread-safe even across separate documents, so every call in the process
# (open, render, close, …) goes through this one lock.
_PDFIUM = threading.RLock()


class SourcePdf:
    """Thread-safe wrapper over pypdfium2."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = _PDFIUM
        with self._lock:
            self._doc = pdfium.PdfDocument(path)

    def close(self) -> None:
        with self._lock:
            self._doc.close()

    def __len__(self) -> int:
        with self._lock:
            return len(self._doc)

    def render(self, index: int, dpi: float = 300, max_width: int | None = None) -> Image.Image:
        with self._lock:
            page = self._doc[index]
            scale = dpi / 72
            if max_width:
                scale = min(scale, max_width / page.get_width())
            image = page.render(scale=scale).to_pil().convert("RGB")
            page.close()
        return image

    def bookmarks(self) -> list[TocEntry]:
        entries = []
        with self._lock:
            for item in self._doc.get_toc():
                dest = item.get_dest()
                index = dest.get_index() if dest else None
                title = _SPACES.sub(" ", item.get_title() or "").strip()
                if index is None or not title:
                    continue
                entries.append(TocEntry(title=title, page=index, level=min(item.level + 1, 2)))
        return entries

    def metadata(self) -> dict[str, str]:
        with self._lock:
            meta = self._doc.get_metadata_dict(skip_empty=True)
        return {"title": meta.get("Title", "").strip(), "author": meta.get("Author", "").strip()}


def _line(obj: LTTextLine, height: float) -> tuple[Line | None, int, int]:
    """Build a Line, converting runs set in a Bijoy font; returns (line, chars, legacy)."""
    runs: list[tuple[bool, list[str]]] = []
    sizes: list[float] = []
    bold = 0
    chars = legacy = 0
    for ch in obj:
        if isinstance(ch, LTChar):
            is_legacy = bijoy.is_bijoy_font(ch.fontname)
            chars += 1
            legacy += is_legacy
            sizes.append(ch.size)
            bold += bool(_BOLD.search(ch.fontname))
        elif isinstance(ch, LTAnno):
            is_legacy = runs[-1][0] if runs else False
        else:
            continue
        text = ch.get_text()
        if text == "\n":
            continue
        if runs and runs[-1][0] == is_legacy:
            runs[-1][1].append(text)
        else:
            runs.append((is_legacy, [text]))
    text = "".join(bijoy.to_unicode("".join(t)) if lg else "".join(t) for lg, t in runs)
    text = _SPACES.sub(" ", text).strip()
    if not text:
        return None, chars, legacy
    sizes.sort()
    line = Line(
        text=text,
        x0=obj.x0,
        x1=obj.x1,
        top=height - obj.y1,
        bottom=height - obj.y0,
        size=round(sizes[len(sizes) // 2], 2) if sizes else 0.0,
        bold=bold > chars / 2,
    )
    return line, chars, legacy


def inside(line: Line, fig: Figure) -> bool:
    """Is the middle of `line` within `fig`?"""
    x, y = (line.x0 + line.x1) / 2, (line.top + line.bottom) / 2
    return fig.x0 <= x <= fig.x1 and fig.top <= y <= fig.bottom


def _visible(shape: LTCurve) -> bool:
    if shape.stroke:
        return True
    color = shape.non_stroking_color
    values = color if isinstance(color, list | tuple) else [color]
    return bool(shape.fill) and not (len(values) in (1, 3) and all(v == 1 for v in values))


def _drawings(shapes: list[LTCurve], raw: RawPage) -> list[Figure]:
    """Charts and diagrams: clusters of nearby line art that aren't just decoration on text."""
    cols, rows = int(raw.width / _CELL) + 1, int(raw.height / _CELL) + 1
    boxes = []
    for s in shapes:
        x0, x1 = max(s.x0, 0.0), min(s.x1, raw.width)
        top, bottom = max(raw.height - s.y1, 0.0), min(raw.height - s.y0, raw.height)
        frame = x1 - x0 > 0.8 * raw.width and bottom - top > 0.8 * raw.height
        if x1 >= x0 and bottom >= top and not frame and _visible(s):
            boxes.append(Figure(x0, x1, top, bottom, vector=True))

    grid = [bytearray(cols) for _ in range(rows)]  # 1 = inked, 0 = empty or already grouped
    for b in boxes:
        c0, c1 = max(int(b.x0 / _CELL) - 1, 0), min(int(b.x1 / _CELL) + 2, cols)
        for r in range(max(int(b.top / _CELL) - 1, 0), min(int(b.bottom / _CELL) + 2, rows)):
            grid[r][c0:c1] = b"\x01" * (c1 - c0)
    group_of: dict[tuple[int, int], int] = {}
    groups = 0
    for r0 in range(rows):
        for c0 in range(cols):
            if not grid[r0][c0]:
                continue
            grid[r0][c0] = 0
            stack = [(r0, c0)]
            while stack:
                r, c = stack.pop()
                group_of[r, c] = groups
                for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                    if 0 <= nr < rows and 0 <= nc < cols and grid[nr][nc]:
                        grid[nr][nc] = 0
                        stack.append((nr, nc))
            groups += 1

    clusters: list[list[Figure]] = [[] for _ in range(groups)]
    for b in boxes:
        clusters[group_of[int(b.top / _CELL), int(b.x0 / _CELL)]].append(b)
    found = []
    for members in clusters:
        if len(members) < _MIN_SHAPES:
            continue
        fig = Figure(
            min(b.x0 for b in members),
            max(b.x1 for b in members),
            min(b.top for b in members),
            max(b.bottom for b in members),
            vector=True,
        )
        height = fig.bottom - fig.top
        size = (fig.x1 - fig.x0) * height
        text = sum((ln.x1 - ln.x0) * (ln.bottom - ln.top) for ln in raw.lines if inside(ln, fig))
        # Boxes, underlines and shading around running text stay text.
        if height > 20 and size > 0.02 * raw.width * raw.height and text < 0.3 * size:
            found.append(fig)
    return found


def _walk(page: LTPage, raw: RawPage) -> None:
    area = raw.width * raw.height
    shapes: list[LTCurve] = []

    def visit(obj) -> None:
        if isinstance(obj, LTTextLine):
            line, chars, legacy = _line(obj, raw.height)
            if line and not (0 <= line.x1 and line.x0 <= raw.width):
                return  # outside the visible page, e.g. printer's marks
            if line and not (0 <= line.bottom and line.top <= raw.height):
                return
            raw.chars += chars
            raw.legacy_chars += legacy
            if line:
                raw.lines.append(line)
        elif isinstance(obj, LTTextContainer):
            for child in obj:
                visit(child)
        elif isinstance(obj, LTFigure | LTImage):
            x0, x1 = max(obj.x0, 0.0), min(obj.x1, raw.width)
            top, bottom = max(raw.height - obj.y1, 0.0), min(raw.height - obj.y0, raw.height)
            if x1 <= x0 or bottom <= top:
                return
            if (x1 - x0) * (bottom - top) > 0.02 * area:
                raw.figures.append(Figure(x0, x1, top, bottom))
            elif isinstance(obj, LTFigure):
                for child in obj:
                    visit(child)
        elif isinstance(obj, LTCurve):  # also LTLine and LTRect
            shapes.append(obj)

    for obj in page:
        visit(obj)
    raw.figures.extend(_drawings(shapes, raw))
    raw.lines.sort(key=lambda ln: (round(ln.top), ln.x0))


def iter_raw_pages(path: Path, pages: set[int] | None = None) -> Iterator[RawPage]:
    """Yield every page's text lines and figure boxes, in one pass over the file."""
    params = LAParams(line_margin=0.3, char_margin=2.0, word_margin=0.1)
    resources = PDFResourceManager()
    device = PDFPageAggregator(resources, laparams=params)
    interpreter = PDFPageInterpreter(resources, device)
    with open(path, "rb") as f:
        for index, source in enumerate(PDFPage.get_pages(f)):
            if pages is not None and index not in pages:
                continue
            # PDFium renders the crop box, so measure from it too or figures are cut out wrong.
            source.mediabox = _visible_box(source)
            interpreter.process_page(source)
            page = device.get_result()
            raw = RawPage(index=index, width=page.width, height=page.height)
            _walk(page, raw)
            yield raw


def _visible_box(page: PDFPage) -> tuple[float, float, float, float]:
    media, crop = page.mediabox, page.cropbox
    x0, y0 = max(media[0], crop[0]), max(media[1], crop[1])
    x1, y1 = min(media[2], crop[2]), min(media[3], crop[3])
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else media
