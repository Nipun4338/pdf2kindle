"""Turn per-page lines into a flat sequence of reflowable blocks for the whole book."""

import re
from collections import Counter
from dataclasses import dataclass, field

from pdf2kindle import bengali
from pdf2kindle.model import Figure, Line, PageMode, PageResult, TocEntry
from pdf2kindle.ocr_cleanup import UNREAD_NUMBER, clean_pages

NOISE_ZONE = 0.1  # top/bottom share of the page where running headers/footers live
_DIGITS = re.compile(r"[0-9০-৯]+")
_PAGE_NUMBER = re.compile(r"^[\s\-–—(\[]*([0-9০-৯]+|[ivxlcdm]+)[\s\-–—)\]]*$", re.IGNORECASE)
_NOTE_MARK = re.compile(r"^([0-9০-৯]+|[*†‡§])")
HEADING = 1.3  # a line this much bigger than the body text is a heading
_TERMINAL = tuple(".!?।॥:;\"'”’)»…")


@dataclass
class Block:
    kind: str  # "p" | "h" | "figure" | "page"
    page: int
    text: str = ""
    level: int = 0  # headings: 1 or 2
    lang: str = "en"
    numbered: bool = False  # a heading that is only a chapter number
    figure: Figure | None = None
    notes: list[str] = field(default_factory=list)  # footnotes found on this block's page


def body_size(pages: list[PageResult]) -> float:
    sizes: Counter[float] = Counter()
    for page in pages:
        if page.mode == PageMode.TEXT:
            for line in page.lines:
                sizes[round(line.size)] += len(line.text)
    return float(sizes.most_common(1)[0][0]) if sizes else 12.0


def _page_relative(text: str, page: int) -> str:
    """`text` with numbers rewritten relative to the page: equal for "Title 12" on page 12 and
    "Title 13" on page 13, different for "Chapter 1" and "Chapter 2" a few pages apart."""
    return _DIGITS.sub(lambda m: f"#{int(m[0]) - page}", text)


def _runs_on(places: set[int]) -> bool:
    """Seen on 3+ nearby pages (every page, or every other one for left/right headers)."""
    run, last = 0, None
    for place in sorted(places):
        run = run + 1 if last is not None and place - last <= 2 else 1
        if run >= 3:
            return True
        last = place
    return False


def find_noise(pages: list[PageResult]) -> set[tuple[int, int]]:
    """(page index, line index) of running headers, footers and bare page numbers."""
    text_pages = [p for p in pages if p.mode == PageMode.TEXT and p.lines]
    big = HEADING * body_size(pages)
    zone: list[tuple[int, int, str, bool]] = []
    places: dict[tuple[str, bool], set[int]] = {}  # where each text appears, per heading-size
    numbered: Counter[tuple[str, str]] = Counter()  # texts that count along with the pages
    headings: set[str] = set()
    for n, page in enumerate(text_pages):
        for i, line in enumerate(page.lines):
            if line.boxed:
                continue
            text, heading = line.text.strip().lower(), line.size >= big
            if heading:
                headings.add(text)
            if line.bottom < page.height * NOISE_ZONE or line.top > page.height * (1 - NOISE_ZONE):
                zone.append((page.index, i, text, heading))
                places.setdefault((text, heading), set()).add(n)
                if not heading and _DIGITS.search(text):
                    numbered[_DIGITS.sub("#", text), _page_relative(text, page.index)] += 1
    repeat = max(3, int(0.3 * len(text_pages)))
    # Digits an OCR engine misread break the count, so match those headers by their words.
    counting = {words for (words, _), count in numbered.items() if count >= 3}

    def is_noise(text: str, heading: bool) -> bool:
        at = places[text, heading]
        return bool(
            _PAGE_NUMBER.match(text)
            or len(at) >= repeat
            or _runs_on(at)
            or (not heading and (text in headings or _DIGITS.sub("#", text) in counting))
        )

    return {(p, i) for p, i, text, heading in zone if is_noise(text, heading)}


def _split_notes(lines: list[Line], body: float) -> tuple[list[Line], list[str]]:
    """Footnotes: the page's trailing run of small lines, starting with a marker."""
    cut = len(lines)
    while cut > 0 and lines[cut - 1].size < 0.85 * body:
        cut -= 1
    for start in range(cut, len(lines)):
        if _NOTE_MARK.match(lines[start].text):
            notes: list[str] = []
            for line in lines[start:]:
                if _NOTE_MARK.match(line.text) or not notes:
                    notes.append(line.text)
                else:
                    notes[-1] = _join(notes[-1], line.text)
            return lines[:start], notes
    return lines, []


def _join(left: str, right: str) -> str:
    """Join two wrapped lines, undoing end-of-line hyphenation."""
    if left.endswith("-") and len(left) > 1 and left[-2].isalpha() and right[:1].islower():
        return left[:-1] + right
    if left.endswith("-") and right[:1] and bengali.is_bengali_char(right[0]):
        return left[:-1] + right
    return f"{left} {right}"


def _heading_level(line: Line, body: float) -> int:
    if len(line.text) > 120 or line.size < HEADING * body:
        return 0
    return 1 if line.size >= 1.6 * body else 2


def _pitch(line: Line) -> float:
    return (line.x1 - line.x0) / max(1, len(line.text))


def ocr_pitch(pages: list[PageResult]) -> dict[str, float]:
    """Typical width per character of OCR'd body text, for each script."""
    found: dict[str, list[float]] = {}
    for page in pages:
        if page.mode == PageMode.TEXT and page.confidence is not None:
            for line in page.lines:
                if len(line.text) > 20:
                    found.setdefault(bengali.detect_lang(line.text), []).append(_pitch(line))
    return {lang: sorted(values)[len(values) // 2] for lang, values in found.items()}


def _ocr_heading(line: Line, lines: list[Line], body: float, pitch: dict[str, float]) -> bool:
    """OCR sizes are word-box heights, so a body line of tall letters looks big. Real headings
    stand apart and are also wider per character, or else much bigger and not a sentence."""
    if sum(ln.group == line.group for ln in lines) > 3:
        return False
    typical = pitch.get(bengali.detect_lang(line.text))
    if typical and _pitch(line) >= 1.15 * typical:
        return True
    return line.size >= 1.6 * body and not line.text.endswith((*_TERMINAL, ",", "-"))


def _quotes(lines: list[Line], left: float) -> dict[int, int]:
    """Lines of indented prose (block quotes) → the number of their quote.

    A run of equally indented lines is prose if its lines wrap: each one that doesn't end a
    sentence is full, so the next word wouldn't have fitted. Verse and dialogue don't wrap.
    """
    runs: list[list[int]] = []
    for i, line in enumerate(lines):
        if line.x0 - left <= line.size * 0.8:
            continue
        prev = lines[i - 1]
        if (
            runs
            and runs[-1][-1] == i - 1
            and abs(line.x0 - prev.x0) < line.size * 0.5
            and line.group == prev.group
        ):
            runs[-1].append(i)
        else:
            runs.append([i])

    quotes: dict[int, int] = {}
    for n, run in enumerate(runs):
        right = max(lines[i].x1 for i in run)
        open_lines = [i for i in run[:-1] if not lines[i].text.endswith(_TERMINAL)]
        if open_lines and not any(
            lines[i].x1 + (len(lines[i + 1].text.split()[0]) + 2) * _pitch(lines[i + 1]) < right
            for i in open_lines
        ):
            quotes.update(dict.fromkeys(run, n))
    return quotes


def _page_blocks(
    page: PageResult, lines: list[Line], body: float, pitch: dict[str, float]
) -> list[Block]:
    blocks: list[Block] = []
    left = min((ln.x0 for ln in lines), default=0)
    right = max((ln.x1 for ln in lines), default=page.width)
    gaps = sorted(b.top - a.bottom for a, b in zip(lines, lines[1:], strict=False))
    normal_gap = gaps[len(gaps) // 2] if gaps else 0
    figures = sorted(page.figures, key=lambda f: f.top)
    quotes = _quotes(lines, left)
    joined = 0  # lines in the current paragraph
    prev: Line | None = None
    for i, line in enumerate(lines):
        while figures and figures[0].top < line.top:
            blocks.append(Block("figure", page.index, figure=figures.pop(0)))
            prev = None
        if line.boxed:
            numbered = line.text != UNREAD_NUMBER
            blocks.append(Block("h", page.index, line.text, level=1, numbered=numbered))
            prev = None
            continue
        level = _heading_level(line, body)
        if level and page.confidence is not None and not _ocr_heading(line, lines, body, pitch):
            level = 0
        quote = quotes.get(i)
        if quote is not None:
            shifted = quote != quotes.get(i - 1)
        else:  # a first-line indent, or back to the margin after a quote
            shifted = line.x0 - left > line.size * 0.8 or (i - 1 in quotes and joined > 1)
        last = blocks[-1] if blocks else None
        if level:
            if last and last.kind == "h" and prev and prev.size == line.size:
                last.text = f"{last.text} {line.text}"
            else:
                blocks.append(Block("h", page.index, line.text, level=level))
        elif (
            last is None
            or last.kind != "p"
            or prev is None
            or line.group != prev.group
            or line.top - prev.bottom > max(normal_gap * 1.8, prev.size * 0.5)
            or shifted
            or (prev.x1 < right - 4 * prev.size and prev.text.endswith(_TERMINAL))
        ):
            blocks.append(Block("p", page.index, line.text))
            joined = 1
        else:
            last.text = _join(last.text, line.text)
            joined += 1
        prev = line
    blocks.extend(Block("figure", page.index, figure=f) for f in figures)
    return blocks


def build_blocks(
    pages: list[PageResult], strip_noise: bool = True, lang: str | None = None
) -> list[Block]:
    pages = clean_pages(pages)
    body = body_size(pages)
    pitch = ocr_pitch(pages)
    noise = find_noise(pages) if strip_noise else set()
    out: list[Block] = []
    for page in sorted(pages, key=lambda p: p.index):
        if page.mode == PageMode.IMAGE:
            out.append(Block("page", page.index))
            continue
        lines = [ln for i, ln in enumerate(page.lines) if (page.index, i) not in noise]
        lines, notes = _split_notes(lines, body)
        blocks = _page_blocks(page, lines, body, pitch)
        if blocks and out and _continues(out[-1], blocks[0]):
            out[-1].text = _join(out[-1].text, blocks.pop(0).text)
        if notes:
            (blocks or out or [Block("p", page.index)])[-1].notes.extend(notes)
        out.extend(blocks)
    for block in out:
        if block.text:
            block.lang = lang or bengali.detect_lang(block.text)
    return out


def _continues(prev: Block, nxt: Block) -> bool:
    """A paragraph running over a page break."""
    return (
        prev.kind == "p"
        and nxt.kind == "p"
        and nxt.page == prev.page + 1
        and not prev.text.endswith(_TERMINAL)
    )


_NOT_TITLE_END = tuple("।!?,;:-'’”\"")


def _title_like(text: str) -> bool:
    """Could this heading be a chapter title? Not a number, an ISBN, or a line of dialogue."""
    spelled = text.replace(bengali.HASANTA, "")  # joins letters, and is common in OCR noise
    letters = sum(c.isalpha() or bengali.is_bengali_char(c) for c in spelled)
    return (
        letters >= 2
        and len(text) <= 60
        and len(text.split()) <= 8
        and not text.rstrip(". ").endswith(_NOT_TITLE_END)
    )


def headings_toc(blocks: list[Block]) -> list[TocEntry]:
    toc: list[TocEntry] = []
    for b in blocks:
        if (
            b.kind == "h"
            and (b.numbered or _title_like(b.text))
            and not (toc and toc[-1].title == b.text)
        ):
            toc.append(TocEntry(b.text, b.page, b.level))
    return toc
