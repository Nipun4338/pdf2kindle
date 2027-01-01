"""OCR of scanned and broken-text-layer Bengali pages. Needs Tesseract with ben+eng."""

import pytest
from PIL import Image, ImageDraw

from pdf2kindle import bengali
from pdf2kindle.conversion import Settings, Store, analyse, export
from pdf2kindle.model import Line, PageMode
from pdf2kindle.ocr import (
    TesseractEngine,
    Word,
    deskew,
    find_boxed_number,
    merge_english,
    otsu_threshold,
)
from tests.conftest import epub_text


def test_otsu_splits_ink_from_paper():
    image = Image.new("L", (100, 100), 230)
    ImageDraw.Draw(image).rectangle((10, 10, 40, 40), fill=20)
    assert 20 <= otsu_threshold(image) < 230


def test_deskew_straightens_rotated_lines():
    image = Image.new("L", (800, 600), 255)
    draw = ImageDraw.Draw(image)
    for y in range(60, 560, 40):
        draw.rectangle((60, y, 740, y + 12), fill=0)
    tilted = image.rotate(2, expand=False, fillcolor=255)
    assert deskew(tilted).size != tilted.size  # a correction was applied


def _line(*words, line=(1, 1, 1)):
    return [Word(t, c, i * 100, 0, i * 100 + 90, 40, line) for i, (t, c) in enumerate(words)]


def test_bengali_misread_as_english_uses_the_bengali_reading():
    mixed = _line(("হত।", 90), ("FIAT", 39), ("ANZ", 82), ("একটি", 95))
    only = _line(("হত।", 90), ("দ্রাবিড়", 40), ("আছে।", 90), ("একটি", 95))
    assert [w.text for w in merge_english(mixed, only)] == ["হত।", "দ্রাবিড়", "আছে।", "একটি"]


def test_real_english_phrase_survives_in_bengali_text():
    mixed = _line(("বলেছেন,", 90), ("Theosophy", 55), ("is", 96), ("Life", 95), ("এই", 95))
    only = _line(("বলেছেন,", 90), ("117০০", 18), ("78", 90), ("01116", 55), ("এই", 95))
    merged = [w.text for w in merge_english(mixed, only)]
    assert merged == ["বলেছেন,", "Theosophy", "is", "Life", "এই"]


def test_english_line_missing_from_the_bengali_reading_is_kept():
    words = merge_english(_line(("Who", 96), ("knows", 88)), [])
    assert [w.text for w in words] == ["Who", "knows"]
    assert len({w.line for w in words}) == 1


@pytest.mark.parametrize(
    ("only", "mixed", "passes", "expected"),
    [
        ("এই গোপুরম", None, ["ben+~eng"], "এই গোপুরম"),
        ("এই 01116,", "এই Life,", ["ben+~eng", "ben+eng"], "এই Life,"),
        ("০1 00001 78", "the Order is", ["ben+~eng", "ben+eng"], "the Order is"),
    ],
)
def test_mixed_reading_only_runs_when_english_is_likely(only, mixed, passes, expected):
    class Engine(TesseractEngine):
        def _words(self, image, langs):
            calls.append(langs)
            text = only if langs == "ben+~eng" else mixed
            return _line(*[(word, 95) for word in text.split()])

    calls = []
    lines, _ = Engine().recognize(None, "ben+eng")
    assert calls == passes
    assert [line.text for line in lines] == [expected]


@pytest.mark.parametrize(
    ("raw", "fixed"),
    [
        ("বলল £ এই দেখুন", "বলল ঃ এই দেখুন"),
        ("বললেন £ঃ না", "বললেন ঃ না"),
        ("বলল ©", "বলল ঃ"),
        ("দাম £ 5 মাত্র", "দাম £ 5 মাত্র"),
        ("Price £ only", "Price £ only"),
    ],
)
def test_visarga_misread_as_pound_sign(raw, fixed):
    assert bengali.normalize_ocr(raw) == fixed


@pytest.mark.parametrize("rule", [0, 30])
def test_boxed_chapter_number_is_found(rule):
    page = Image.new("L", (2400, 3000), 255)
    draw = ImageDraw.Draw(page)
    if rule:
        draw.rectangle((300, 560 - rule // 2, 2100, 560 + rule // 2), fill=0)
    draw.rectangle((1100, 500, 1300, 620), fill=0)
    draw.rectangle((1180, 530, 1200, 590), fill=255)  # the "digit"
    number = find_boxed_number(page, Line("সস", 300, 2100, 500, 620, 120))
    assert number is not None and number.getpixel((0, 0)) == 255
    assert number.width < 400


def test_ordinary_heading_is_not_a_boxed_number():
    page = Image.new("L", (2400, 3000), 255)
    draw = ImageDraw.Draw(page)
    for x in range(600, 1800, 60):  # strokes of large letters
        draw.rectangle((x, 500, x + 18, 620), fill=0)
    assert find_boxed_number(page, Line("কালো বিড়াল", 600, 1800, 500, 620, 120)) is None


@pytest.mark.ocr
@pytest.mark.parametrize("fixture", ["scanned_bn", "bengali"])
def test_bengali_ocr(tmp_path, pdfs, tesseract, epubcheck, fixture):
    store = Store(tmp_path)
    cid = store.create("b.pdf", pdfs[fixture].read_bytes(), Settings())
    analyse(store, cid, tesseract)
    body = [p for p in store.pages(cid) if p.index > 0]
    assert all(p.confidence is not None for p in body)
    assert any(p.mode == PageMode.TEXT for p in body)
    out = export(store, cid)
    epubcheck(out)
    text = epub_text(out)
    for word in ("নদীর", "গ্রাম", "মাঝি", "গল্প"):
        assert word in text
    assert bengali.invalid_sequence_ratio(text) < 0.05
