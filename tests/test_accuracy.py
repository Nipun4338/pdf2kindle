"""Regressions: layouts that once lost, garbled or duplicated a book's text. No OCR needed."""

import io
import re
import textwrap
import threading
import zipfile

import pytest
from PIL import Image

from pdf2kindle.classify import classify
from pdf2kindle.conversion import Settings, Store, analyse, export
from pdf2kindle.epub import Chapter, EpubBook, write_epub
from pdf2kindle.layout import build_blocks
from pdf2kindle.model import Line, PageKind, PageMode, PageResult
from pdf2kindle.pdf import iter_raw_pages
from tests.conftest import NoOcr, epub_text
from tests.fixtures import EN_PARAGRAPHS, WRAPPED, drawn_pdf, prose


@pytest.fixture
def convert(tmp_path):
    """Convert a drawn PDF; returns (conversion meta, epub path)."""

    def run(pages, **drawing):
        pdf = drawn_pdf(tmp_path / "book.pdf", pages, **drawing)
        store = Store(tmp_path / "conversions")
        cid = store.create(pdf.name, pdf.read_bytes(), Settings())
        analyse(store, cid, NoOcr(), workers=1)
        return store.load(cid), export(store, cid)

    return run


def body_text(epub):
    """Chapter text without each file's <title>."""
    return re.sub(r"<title>.*?</title>", "", epub_text(epub))


def paragraphs(epub):
    return re.findall(r"<p[^>]*>(.*?)</p>", body_text(epub))


@pytest.mark.parametrize("size", [24, 12])
def test_numbered_chapter_headings_at_the_page_top_are_kept(convert, size):
    pages = [prose(120, 12) for _ in range(12)]
    for n in range(4):
        pages[n * 3].insert(0, (70, 70, size, f"Chapter {n + 1}"))
    meta, out = convert(pages)
    assert re.findall(r"Chapter \d", body_text(out)) == [f"Chapter {n}" for n in (1, 2, 3, 4)]
    if size == 24:
        assert [e["title"] for e in meta["toc"]] == [f"Chapter {n}" for n in (1, 2, 3, 4)]


def test_running_headers_that_change_with_the_chapter_are_removed(convert):
    names = ["Harbour", "Gulls", "Lanterns", "Ropes", "Winter", "Return", "Anchors", "Tides"]
    pages = []
    for name in names:
        pages.append([(70, 120, 24, name), *prose(160, 10)])
        pages.extend([(250, 50, 10, name), *prose(120, 10)] for _ in range(4))
    _, out = convert(pages)
    text = body_text(out)
    assert [text.count(name) for name in names] == [1] * len(names)  # just the headings


def test_headers_containing_the_page_number_are_removed(convert):
    pages = [[(250, 50, 10, f"The Light {n + 7}"), *prose(120, 10)] for n in range(6)]
    _, out = convert(pages)
    assert "The Light" not in body_text(out)


@pytest.mark.parametrize("offset", [0, 6])
def test_two_columns_are_complex_whatever_their_baselines(tmp_path, offset):
    narrow = textwrap.wrap(" ".join(EN_PARAGRAPHS * 3), 38)
    page = prose(100, 30, 60, narrow) + prose(100 + offset, 30, 320, narrow)
    verdict = classify(next(iter_raw_pages(drawn_pdf(tmp_path / "c.pdf", [page]))))
    assert (verdict.kind, verdict.reason) == (PageKind.COMPLEX, "multi-column layout")


def test_control_characters_do_not_break_the_epub(convert, epubcheck, tmp_path):
    _, out = convert([prose(100, 8)], title=b"My\\001 Book")
    epubcheck(out)

    out = tmp_path / "direct.epub"
    chapter = Chapter("One\x0b", "<p>A line with \x02a control\x0b byte\ud800</p>", "en")
    write_epub(EpubBook("My\x01 Book", "A\x00", "en", [chapter], []), out)
    epubcheck(out)
    assert "A line with a control byte" in body_text(out)


FULL_PAGE = b"q 595 0 0 842 0 0 cm /Im Do Q"


def test_searchable_scan_does_not_repeat_pages_as_images(convert):
    _, out = convert([prose(100, 20)] * 2, ops=FULL_PAGE, image=Image.new("RGB", (595, 842)))
    text = body_text(out)
    assert WRAPPED[0] in text
    assert "<img" not in text


def test_full_page_picture_with_a_caption_is_kept(convert):
    caption = [(70, 800, 12, "The lighthouse in winter")]
    _, out = convert([caption], ops=FULL_PAGE, image=Image.new("RGB", (595, 842)))
    assert body_text(out).count("<img") == 1


BARS = b"".join(
    b"0.2 0.4 0.8 rg %d 200 40 %d re f\n" % (100 + 60 * i, 50 + 40 * i) for i in range(6)
)


def test_vector_chart_becomes_a_figure(convert):
    _, out = convert([[*prose(100, 12), (110, 630, 10, "Axis label")]], ops=BARS)
    text = body_text(out)
    assert WRAPPED[0] in text
    assert text.count("<img") == 1
    assert "Axis label" not in text  # it is in the picture


def test_boxes_and_rules_around_text_are_not_figures(convert):
    box = b"60 500 m 540 500 l S 60 760 m 540 760 l S 60 500 m 60 760 l S 540 500 m 540 760 l S"
    _, out = convert([prose(100, 14)], ops=box)
    text = body_text(out)
    assert "<img" not in text
    assert WRAPPED[0] in text


def test_figures_are_cut_out_correctly_from_cropped_pages(convert):
    _, out = convert(
        [prose(130, 8, 130)],
        ops=b"q 200 0 0 200 200 300 cm /Im Do Q",
        image=Image.new("RGB", (200, 200), "red"),
        crop=(100, 100, 495, 742),
    )
    with zipfile.ZipFile(out) as z:
        figure = Image.open(io.BytesIO(z.read("OEBPS/images/fig0000.jpg"))).convert("RGB")
    for corner in ((0.05, 0.05), (0.95, 0.05), (0.05, 0.95), (0.95, 0.95)):
        r, g, b = figure.getpixel((int(corner[0] * figure.width), int(corner[1] * figure.height)))
        assert r > 200 and g < 60 and b < 60


def test_block_quote_is_one_paragraph(convert):
    quote = textwrap.wrap(EN_PARAGRAPHS[1], 60)
    _, out = convert([prose(100, 3) + prose(160, len(quote), 100, quote) + prose(260, 3)])
    assert EN_PARAGRAPHS[1] in paragraphs(out)
    assert len(paragraphs(out)) == 3


def test_indented_verse_keeps_its_lines(convert):
    verse = ["The gulls come in", "over the long grey water", "and the lamp", "burns until morning"]
    _, out = convert([prose(100, 3) + prose(160, 4, 100, verse) + prose(240, 3)])
    assert set(verse) <= set(paragraphs(out))


def test_first_line_indents_start_paragraphs(convert):
    page = prose(100, 9)
    for i in (0, 3, 6):
        page[i] = (90, *page[i][1:3], page[i][3][:75])
    _, out = convert([page])
    assert len(paragraphs(out)) == 3


def ocr_line(text, top, size, pitch=5.0, group=1):
    return Line(text, 70, 70 + pitch * len(text), top, top + size, size, group=group)


def test_tall_ocr_body_lines_are_not_headings():
    body = [ocr_line(t, 200 + i * 16, 10, group=3) for i, t in enumerate(WRAPPED[:12])]
    lines = [
        ocr_line("The Storm", 100, 18, pitch=9),
        ocr_line("passed.", 150, 17, group=2),
        *body,
        ocr_line("bending the grass flat and", 400, 14, group=3),
    ]
    page = PageResult(0, PageKind.SCANNED, PageMode.TEXT, 595, 842, confidence=90.0, lines=lines)
    assert [b.text for b in build_blocks([page]) if b.kind == "h"] == ["The Storm"]


def test_status_can_be_read_while_progress_is_saved(tmp_path):
    store = Store(tmp_path)
    cid = store.create("a.pdf", b"%PDF", Settings())
    done, errors = threading.Event(), []

    def poll():
        while not done.is_set():
            try:
                store.load(cid)
            except OSError as exc:
                errors.append(exc)

    reader = threading.Thread(target=poll)
    reader.start()
    try:
        for n in range(200):
            store.update(cid, progress={"done": n, "total": 200})
    finally:
        done.set()
        reader.join()
    assert errors == []
