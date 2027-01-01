"""OCR Engines. Every Engine is free and runs locally (ADR 0002)."""

import os
import re
import shutil
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from PIL import Image, ImageFilter, ImageOps

from pdf2kindle import bengali
from pdf2kindle.model import Line

OCR_DPI = 300
# Bengali misread as English scores up to ~82; real English scores 85-96 (338-page test scan).
ENGLISH_CONFIDENCE = 85.0
# ben.traineddata loads eng by itself, so "ben" alone means ben+eng; "~eng" blocks that.
BENGALI_ONLY = "ben+~eng"
# Read as Bengali, English turns into ASCII digits ("Life," → "01116,"); Bengali has its own digits.
# Only pages showing that need the slower mixed reading.
_ENGLISH_HINT = re.compile(r"[A-Za-z0-9].*[A-Za-z0-9]")


class Engine(Protocol):
    name: str

    def available(self) -> bool: ...

    def recognize(self, image: Image.Image, langs: str) -> tuple[list[Line], float]:
        """Lines in pixel coordinates of `image`, plus mean confidence 0-100."""
        ...


def _row_profile_score(image: Image.Image) -> float:
    rows = image.resize((1, image.height), Image.Resampling.BOX).tobytes()
    mean = sum(rows) / len(rows)
    return sum((r - mean) ** 2 for r in rows)


def deskew(gray: Image.Image, max_angle: float = 3.0, step: float = 0.5) -> Image.Image:
    """Straighten small rotations: the right angle makes text rows sharpest."""
    thumb = ImageOps.invert(gray.resize((gray.width // 4, gray.height // 4)))
    angles = [i * step for i in range(int(-max_angle / step), int(max_angle / step) + 1)]
    best = max(angles, key=lambda a: _row_profile_score(thumb.rotate(a, fillcolor=0)))
    if best == 0:
        return gray
    return gray.rotate(best, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)


def otsu_threshold(gray: Image.Image) -> int:
    hist = gray.histogram()
    total = sum(hist)
    sum_all = sum(i * h for i, h in enumerate(hist))
    sum_b = weight_b = 0
    best, threshold = 0.0, 128
    for i, h in enumerate(hist):
        weight_b += h
        if weight_b == 0:
            continue
        weight_f = total - weight_b
        if weight_f == 0:
            break
        sum_b += i * h
        mean_b, mean_f = sum_b / weight_b, (sum_all - sum_b) / weight_f
        between = weight_b * weight_f * (mean_b - mean_f) ** 2
        if between > best:
            best, threshold = between, i
    return threshold


def preprocess(image: Image.Image, dpi: float) -> Image.Image:
    gray = ImageOps.grayscale(image)
    if dpi < OCR_DPI:  # upscale low-resolution scans; Tesseract wants ~300 dpi
        factor = OCR_DPI / dpi
        gray = gray.resize(
            (int(gray.width * factor), int(gray.height * factor)), Image.Resampling.LANCZOS
        )
    gray = deskew(gray.filter(ImageFilter.MedianFilter(3)))
    t = otsu_threshold(gray)
    return gray.point(lambda p: 255 if p > t else 0, mode="1").convert("L")


@dataclass
class Word:
    text: str
    conf: float
    left: int
    top: int
    right: int
    bottom: int
    line: tuple[int, ...]  # block, paragraph, line


def _english_runs(words: list[Word]) -> list[list[Word]]:
    """Neighbouring non-Bengali words on a line, where at least one is surely English."""
    runs: list[list[Word]] = []
    previous = None
    for w in words:
        latin = re.search(r"[A-Za-z0-9]", w.text) and not bengali.bengali_ratio(w.text)
        if latin and previous is not None and previous.line == w.line:
            runs[-1].append(w)
        elif latin:
            runs.append([w])
        previous = w if latin else None
    return [
        run
        for run in runs
        if any(w.conf >= ENGLISH_CONFIDENCE and re.search(r"[A-Za-z]", w.text) for w in run)
    ]


def merge_english(mixed: list[Word], bengali_only: list[Word]) -> list[Word]:
    """The Bengali-only reading, with real English phrases taken from the mixed reading.

    Given both languages, Tesseract reads many worn Bengali words as English ("দ্রাবিড়" → "FIAT").
    """
    words = list(bengali_only)
    for run in _english_runs(mixed):
        left, right = min(w.left for w in run), max(w.right for w in run)
        top, bottom = min(w.top for w in run), max(w.bottom for w in run)
        row = [w for w in words if top < (w.top + w.bottom) / 2 < bottom]
        covered = [w for w in row if left < (w.left + w.right) / 2 < right]
        # Without a Bengali line to join, use a key that cannot clash with that pass's own.
        line = (covered or row)[0].line if row else (-1, *run[0].line)
        words = [w for w in words if not any(w is c for c in covered)]
        words += [Word(**{**w.__dict__, "line": line}) for w in run]
    return sorted(words, key=lambda w: (w.line, w.left))


def find_boxed_number(image: Image.Image, line: Line) -> Image.Image | None:
    """The number of a chapter heading printed white on a black box, as black on white.

    OCR reads the box, and the rule often drawn through it, as a line of large nonsense.
    """
    height = line.bottom - line.top
    top, bottom = max(0, int(line.top - height * 0.6)), int(line.bottom + height * 0.6)
    strip = image.crop((0, top, image.width, min(image.height, bottom)))
    cell = max(1, image.width // 600)
    small = strip.resize(
        (max(1, strip.width // cell), max(1, strip.height // cell)), Image.Resampling.BOX
    )
    dark = small.point(lambda p: 255 if p < 128 else 0)
    # Only a solid area survives thinning; letters don't, and a thick rule needs more of it.
    for thinning in (5, 7, 9):
        found = dark.filter(ImageFilter.MinFilter(thinning)).getbbox()
        if not found:
            return None
        edge = thinning // 2
        left, upper, right, lower = (
            (v + grow) * cell for v, grow in zip(found, (-edge, -edge, edge, edge), strict=True)
        )
        width, tall = right - left, lower - upper
        if width <= 0.15 * image.width and 0.5 < width / tall < 4:
            break
    else:
        return None
    inset_x, inset_y = width * 0.08, tall * 0.1
    inside = strip.crop(
        (int(left + inset_x), int(upper + inset_y), int(right - inset_x), int(lower - inset_y))
    )
    number = ImageOps.invert(inside)
    return ImageOps.expand(number, max(1, number.height // 3), 255)


class TesseractEngine:
    name = "tesseract"

    def __init__(self, cmd: str | None = None):
        import pytesseract

        self._tess = pytesseract
        cmd = cmd or os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")
        if not cmd and os.name == "nt":
            default = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
            cmd = default if os.path.exists(default) else None
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd
        self._cmd = cmd
        # Models in ~/.pdf2kindle/tessdata (e.g. tessdata_best) win unless TESSDATA_PREFIX is set.
        own = Path.home() / ".pdf2kindle" / "tessdata"
        if not os.environ.get("TESSDATA_PREFIX") and own.is_dir():
            os.environ["TESSDATA_PREFIX"] = str(own)  # inherited by the tesseract subprocess

    def available(self) -> bool:
        return bool(self._cmd)

    def languages(self) -> set[str]:
        try:
            return set(self._tess.get_languages(config=""))
        except Exception:
            return set()

    def _words(self, image: Image.Image, langs: str) -> list[Word]:
        data = self._tess.image_to_data(
            image, lang=langs, config="--psm 3", output_type=self._tess.Output.DICT
        )
        return [
            Word(
                text=text,
                conf=float(data["conf"][i]),
                left=data["left"][i],
                top=data["top"][i],
                right=data["left"][i] + data["width"][i],
                bottom=data["top"][i] + data["height"][i],
                line=(data["block_num"][i], data["par_num"][i], data["line_num"][i]),
            )
            for i, text in enumerate(data["text"])
            if text.strip()
        ]

    def read_number(self, image: Image.Image) -> str:
        """The Bengali number in `image`, or "" if it can't be read."""
        ink = ImageOps.invert(image.filter(ImageFilter.MedianFilter(5))).getbbox()
        if not ink:
            return ""
        votes: Counter[str] = Counter()
        for version in (image, image.crop(ink)):
            version = version.resize((max(1, version.width * 40 // version.height), 40))
            version = ImageOps.expand(version, 20, 255)
            for mode in (7, 13):
                text = self._tess.image_to_string(
                    version, lang=BENGALI_ONLY, config=f"--psm {mode}"
                )
                text = text.strip(" .।-\n\f").replace("8", "৪")  # the same shape
                if re.fullmatch("[০-৯]{1,3}", text):
                    votes[text] += 1
        return votes.most_common(1)[0][0] if votes else ""

    def recognize(self, image: Image.Image, langs: str) -> tuple[list[Line], float]:
        found = self._words(image, BENGALI_ONLY if "ben" in langs else langs)
        if langs == "ben+eng" and (not found or any(_ENGLISH_HINT.search(w.text) for w in found)):
            mixed = self._words(image, langs)
            in_bengali = bengali.detect_lang(" ".join(w.text for w in mixed)) == "bn"
            found = merge_english(mixed, found) if in_bengali else mixed

        lines: dict[tuple[int, ...], list[Word]] = {}
        for w in found:
            lines.setdefault(w.line, []).append(w)

        result: list[Line] = []
        weighted = chars = 0.0
        par_ids: dict[tuple[int, ...], int] = {}
        for key, words in sorted(lines.items(), key=lambda kv: kv[1][0].top):
            for w in words:
                if w.conf >= 0:
                    weighted += w.conf * len(w.text)
                    chars += len(w.text)
            heights = sorted(w.bottom - w.top for w in words)
            result.append(
                Line(
                    text=bengali.normalize_ocr(" ".join(w.text for w in words)),
                    x0=min(w.left for w in words),
                    x1=max(w.right for w in words),
                    top=min(w.top for w in words),
                    bottom=max(w.bottom for w in words),
                    size=heights[len(heights) // 2],
                    group=par_ids.setdefault(key[:-1], len(par_ids) + 1),
                )
            )
        return result, (weighted / chars if chars else 0.0)


def default_engine() -> Engine:
    return TesseractEngine()
