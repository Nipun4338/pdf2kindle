"""Repairs to OCR'd Bengali text, backed by the book's own words."""

import pytest

from pdf2kindle import layout
from pdf2kindle.model import Line, PageKind, PageMode, PageResult
from pdf2kindle.ocr_cleanup import UNREAD_NUMBER, chapter_numbers, clean_pages

BOOK = ["আমরা মামা কথা না রাজা তাঞ্জোরের যাত্রীরা"] * 20 + ["মামা বললেন ঃ চল ১২"] * 10


def page(index, texts, confidence=90.0, boxed=None):
    lines = [Line(t, 50, 400, 40 + 20 * i, 52 + 20 * i, 12) for i, t in enumerate(texts)]
    if boxed is not None:
        lines.insert(0, Line(boxed, 50, 400, 5, 30, 25, boxed=True))
    return PageResult(
        index, PageKind.SCANNED, PageMode.TEXT, 450, 900, "bn", confidence, lines=lines
    )


def cleaned(text, **kwargs):
    return clean_pages([page(0, BOOK), page(1, [text], **kwargs)])[1].lines[0].text


@pytest.mark.parametrize(
    ("raw", "fixed"),
    [
        ("মাম। বললেন", "মামা বললেন"),
        ("আমর! যাব", "আমরা যাব"),
        ("কথ] শোন", "কথা শোন"),
        ("ন1 এসব", "না এসব"),
        ("ত।ঞ্জোরের কথা", "তাঞ্জোরের কথা"),
        ("যাত্রীর।৷ সব", "যাত্রীরা সব"),
        ("আমরা] যাব", "আমরা যাব"),
        ("বললেন ? চল", "বললেন ঃ চল"),
        ("বললেন 3 চল", "বললেন ঃ চল"),
        ("মনে থাকবে তো 1", "মনে থাকবে তো ?"),
    ],
)
def test_misread_marks_are_repaired(raw, fixed):
    assert cleaned(raw) == fixed


@pytest.mark.parametrize("text", ["আমরা যাব। মামা", "চল! মামা", "কে যাবে ? মামা", "১৬৮০ সালে", "[মামা] কথা"])
def test_real_punctuation_is_kept(text):
    assert cleaned(text) == text


def test_text_that_was_not_ocred_is_untouched():
    assert cleaned("মাম। বললেন ? চল", confidence=None) == "মাম। বললেন ? চল"


@pytest.mark.parametrize(
    ("read", "numbers"),
    [
        (["১", "২", "◆", "৪"], ["১", "২", "৩", "৪"]),
        (["১", "২", "৮", "৪", "৫"], ["১", "২", "৩", "৪", "৫"]),
        # Two misreadings that agree with each other, and a heading missed before them.
        (["১৬", "১৭", "৯", "২০", "১১", "২২"], ["১৬", "১৭", "◆", "২০", "২১", "২২"]),
        (["১", "২", "◆", "◆", "◆"], ["১", "২", "৩", "৪", "◆"]),
        (["◆", "৭"], ["◆", "◆"]),
        ([], []),
    ],
)
def test_chapter_numbers_follow_the_sequence(read, numbers):
    assert chapter_numbers(read) == numbers


def test_boxed_numbers_become_chapters():
    pages = [page(i, ["মামা বললেন"] * 5, boxed=n) for i, n in enumerate(["১", UNREAD_NUMBER, "৩"])]
    toc = layout.headings_toc(layout.build_blocks(pages))
    assert [(e.title, e.page, e.level) for e in toc] == [("১", 0, 1), ("২", 1, 1), ("৩", 2, 1)]
