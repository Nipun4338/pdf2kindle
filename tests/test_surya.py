"""Optional high-accuracy reading. The model itself is never needed here."""

import hashlib

import pytest
from fastapi.testclient import TestClient

from pdf2kindle import surya
from pdf2kindle.conversion import Settings, Status, Store, analyse
from pdf2kindle.model import Line, PageMode
from pdf2kindle.web import create_app
from tests.conftest import NoOcr


def _lines(*texts, **extra):
    return [Line(t, 0, 100, i * 20, i * 20 + 15, 12, **extra) for i, t in enumerate(texts)]


def _fit(texts, reading):
    fitted = surya.fit(_lines(*texts), reading)
    return fitted and [line.text for line in fitted]


def test_words_are_corrected_and_stay_on_their_lines():
    old = ["ছুলালদার হাত ঘুরতে লাগল", "আগের মতো, কোন উত্তর", "দিলেন না ৷"]
    new = "দুলালদার হাত ঘুরতে লাগল আগের মতো, কোন উত্তর দিলেন না ।"
    assert _fit(old, new) == ["দুলালদার হাত ঘুরতে লাগল", "আগের মতো, কোন উত্তর", "দিলেন না ।"]


def test_split_and_merged_words_do_not_shift_the_rest():
    old = ["লেখাপড় ও জানতেন না", "বলে শুনেছি আমি তার", "কাধে হাত রাখলুম"]
    new = "লেখাপড়াও জানতেন না বলে শুনেছি আমি তাঁর কাঁধে হাত রাখলুম"
    assert _fit(old, new) == ["লেখাপড়াও জানতেন না", "বলে শুনেছি আমি তাঁর", "কাঁধে হাত রাখলুম"]


def test_word_broken_across_lines_stays_broken_for_rejoining_later():
    old = ["মামা তাকে জিজ্ঞাসা-", "বাদ শুরু করেছিলেন ভারত-ভ্রমণ"]
    new = "মামা তাকে জিজ্ঞাসা-বাদ শুরু করেছিলেন ভারত-ভ্রমণ"
    assert _fit(old, new) == ["মামা তাকে জিজ্ঞাসা-", "বাদ শুরু করেছিলেন ভারত-ভ্রমণ"]


def test_described_pictures_and_lone_numbers_are_left_out():
    old = ["তামিল পর্ব রম্যাণি বীক্ষ্য", "উপন্যাস রসসিক্ত ভ্রমণ কাহিনী"]
    new = "৮ তামিল পর্ব রম্যাণি বীক্ষ্য উপন্যাস রসসিক্ত ভ্রমণ কাহিনী A black emblem"
    assert _fit(old, new) == old


@pytest.mark.parametrize("reading", ["", "Something else entirely was written on this page"])
def test_a_reading_of_other_text_is_refused(reading):
    assert _fit(["স্বাতি তার ব্যাগ খুলে আমাকে একটা টফি দিল"], reading) is None


def test_boxed_chapter_number_is_kept():
    number, text = _lines("২৩", "মামার গাড়ির সামনে")
    number.boxed = True
    fitted = surya.fit([number, text], "২৩ মামার গাড়ির সামনে")
    assert [line.text for line in fitted] == ["২৩", "মামার গাড়ির সামনে"]


def test_markup_is_removed():
    answer = "<p>A &amp; B</p><p>C<br/>D</p><|im_end|>"
    assert surya.plain_text(answer).split() == ["A", "&", "B", "C", "D"]


@pytest.mark.parametrize(
    ("devices", "chosen"),
    [
        (["Vulkan0: Intel(R) Iris(R) Xe (8044 MiB, 1 MiB free)"], "Vulkan0"),
        (
            [
                "Vulkan0: Intel(R) Iris(R) Xe (8044 MiB, 1 MiB free)",
                "Vulkan1: NVIDIA GeForce RTX 3050 (3962 MiB, 1 MiB free)",
            ],
            "Vulkan1",
        ),
        ([], None),
    ],
)
def test_separate_graphics_card_is_preferred(devices, chosen):
    assert surya.pick_device("Available devices:\n  " + "\n  ".join(devices)) == chosen


def test_damaged_download_is_not_kept(tmp_path):
    source, target = tmp_path / "source", tmp_path / "model"
    source.write_bytes(b"model")
    with pytest.raises(RuntimeError):
        surya._download(source.as_uri(), target, "0" * 64)
    assert [p.name for p in tmp_path.iterdir()] == ["source"]
    surya._download(source.as_uri(), target, hashlib.sha256(b"model").hexdigest())
    assert target.read_bytes() == b"model"


class FakeEngine:
    name = "fake"

    def available(self):
        return True

    def recognize(self, image, langs):
        return _lines("ছুলালদার হাত ঘুরতে লাগল"), 90.0


class FakeReader:
    answer: str | Exception = "দুলালদার হাত ঘুরতে লাগল"
    events: list[str]

    def start(self):
        self.events.append("start")

    def read(self, image):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def close(self):
        self.events.append("close")


def _convert(tmp_path, pdf, accurate, reader):
    store = Store(tmp_path)
    cid = store.create("book.pdf", pdf.read_bytes(), Settings(accurate=accurate))
    reader.events = []
    analyse(store, cid, FakeEngine(), workers=1, reader_factory=lambda: reader)
    return store, cid


def test_scanned_pages_use_the_high_accuracy_reading(tmp_path, pdfs):
    reader = FakeReader()
    store, cid = _convert(tmp_path, pdfs["scanned_bn"], True, reader)
    page = store.pages(cid)[0]
    assert page.mode == PageMode.TEXT and page.lines[0].text == "দুলালদার হাত ঘুরতে লাগল"
    assert page.reason.endswith("; high accuracy")
    assert reader.events[0] == "start" and reader.events[-1] == "close"


def test_failed_high_accuracy_reading_keeps_the_standard_one(tmp_path, pdfs):
    reader = FakeReader()
    reader.answer = OSError("model stopped")
    store, cid = _convert(tmp_path, pdfs["scanned_bn"], True, reader)
    page = store.pages(cid)[0]
    assert page.mode == PageMode.TEXT and page.lines[0].text == "ছুলালদার হাত ঘুরতে লাগল"
    assert "standard reading used" in page.reason


def test_high_accuracy_is_off_by_default_and_unused_without_scans(tmp_path, pdfs):
    reader = FakeReader()
    store, cid = _convert(tmp_path / "off", pdfs["scanned_bn"], False, reader)
    assert reader.events == [] and "high accuracy" not in store.pages(cid)[0].reason
    _convert(tmp_path / "digital", pdfs["english"], True, reader)
    assert "start" not in reader.events


@pytest.mark.parametrize("installed", [True, False])
def test_option_is_offered_only_when_installed(tmp_path, pdfs, monkeypatch, installed):
    monkeypatch.setattr(surya, "available", lambda: installed)
    app = create_app(tmp_path, engine_factory=FakeEngine)
    with TestClient(app) as client:
        assert ('name="accurate"' in client.get("/").text) == installed
        with pdfs["english"].open("rb") as f:
            files = {"file": ("book.pdf", f, "application/pdf")}
            client.post("/conversions", files=files, data={"accurate": "true"})
    assert app.state.store.all()[0]["settings"]["accurate"] == installed


def test_missing_install_fails_the_conversion_with_advice(tmp_path, pdfs, monkeypatch):
    monkeypatch.setenv("PDF2KINDLE_SURYA_DIR", str(tmp_path / "nothing"))
    store = Store(tmp_path / "data")
    cid = store.create("book.pdf", pdfs["scanned_bn"].read_bytes(), Settings(accurate=True))
    with pytest.raises(RuntimeError, match="not installed"):
        analyse(store, cid, FakeEngine(), workers=1)
    assert store.load(cid)["status"] != Status.READY


def test_high_accuracy_needs_tesseract(tmp_path, monkeypatch):
    monkeypatch.setattr(surya, "available", lambda: True)
    with TestClient(create_app(tmp_path, engine_factory=NoOcr)) as client:
        assert 'name="accurate"' not in client.get("/").text
