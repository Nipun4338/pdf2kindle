"""Repair common OCR misreadings of Bengali, using the rest of the book as the dictionary.

Worn print makes some signs look alike: the vowel sign 'া' is a plain upright stroke, so it comes
out as '।', '!', ']' or '1'. A repair is made only when the book's own words support it.
"""

import re
from collections import Counter
from dataclasses import replace

from pdf2kindle import bengali
from pdf2kindle.model import Line, PageMode, PageResult

UNREAD_NUMBER = "◆"  # a boxed chapter number that could not be read
MIN_SPEECH_WORDS = 5
MAX_MISSED = 3  # chapter headings in a row that OCR may have missed

_LETTER = "[\u0980-\u09e3\u200c]"  # letters and signs, not digits or dandas
_WORD = re.compile(f"{_LETTER}+")
_STROKE = re.compile(f"({_LETTER}+)(।৷|[।!\\]}}|1])({_LETTER}*)")
_CLEAN_WORD = re.compile(f"(?<!{_LETTER})({_LETTER}+)(?![।!\\]}}|1]|{_LETTER})")
_CANNOT_START = re.compile("[\u0981-\u0983\u09bc-\u09cd\u09d7]")
_COLON = re.compile(f"({_LETTER}+)( ?)(?:[?:;$০-৯0-9]{{1,2}}) (?={_LETTER})")
_VISARGA = re.compile(f"({_LETTER}+?) ?ঃ")
_BARE_ONE = re.compile(f"(?<={_LETTER}) 1$")


def _with_aa(word: str) -> str:
    return bengali.compose_split_vowels(word + "া")


def _repair_strokes(text: str, clean: Counter[str], seen: Counter[str]) -> str:
    def fix(m: re.Match) -> str:
        word, mark, rest = m.groups()
        longer = _with_aa(word)
        if rest:  # inside a word: "ত।ঞ্জোর"
            if seen[longer + rest] or _CANNOT_START.match(rest):
                return longer + rest
            return m[0]
        if mark in "]}":  # never ends a Bengali word unless it closes a bracket
            if "[" in text or "{" in text:
                return m[0]
            return longer if clean[longer] else word
        # '।' and '!' are real punctuation too, so the longer word must be far more usual.
        if clean[longer] >= 3 and clean[longer] >= 5 * clean[word]:
            return longer
        return m[0]

    return _STROKE.sub(fix, text)


def clean_pages(pages: list[PageResult]) -> list[PageResult]:
    """`pages` with the text of OCR'd Bengali pages repaired."""
    ocr = [
        p
        for p in pages
        if p.mode == PageMode.TEXT
        and p.confidence is not None
        and bengali.detect_lang("\n".join(ln.text for ln in p.lines)) == "bn"
    ]
    text = "\n".join(ln.text for p in ocr for ln in p.lines)
    seen = Counter(_WORD.findall(text))
    clean = Counter(_CLEAN_WORD.findall(text))
    speech = Counter(_VISARGA.findall(text))
    other = Counter(m[1] for m in _COLON.finditer(text))
    # Words such as 'বললেন' that this book usually follows with 'ঃ' to introduce speech.
    speech_words = {w for w, n in speech.items() if n >= MIN_SPEECH_WORDS and n > other[w]}
    # A book that numbers in Bengali digits has no real '1' after a word: it is a worn '?'.
    bengali_digits = len(re.findall("[০-৯]", text)) > 2 * len(re.findall("[0-9]", text))

    def repair(line: Line) -> Line:
        fixed = _repair_strokes(line.text, clean, seen)
        fixed = _COLON.sub(lambda m: f"{m[1]}{m[2]}ঃ " if m[1] in speech_words else m[0], fixed)
        if bengali_digits:
            fixed = _BARE_ONE.sub(" ?", fixed)
        return replace(line, text=fixed)

    numbers = iter(chapter_numbers([ln.text for p in pages for ln in p.lines if ln.boxed]))
    done = {id(p) for p in ocr}
    out = []
    for page in pages:
        lines = [replace(ln, text=next(numbers)) if ln.boxed else ln for ln in page.lines]
        if id(page) in done:
            lines = [ln if ln.boxed else repair(ln) for ln in lines]
        out.append(replace(page, lines=lines))
    return out


def chapter_numbers(read: list[str]) -> list[str]:
    """Boxed chapter numbers in book order, with misread ones worked out from their neighbours."""
    values = [int(t) if t.isdecimal() else None for t in read]
    # The longest run of numbers that rises at least as fast as the headings come, give or take
    # a few headings that were missed. Misread numbers don't fit in it.
    chains: list[list[int]] = []
    for i, value in enumerate(values):
        best: list[int] = []
        for chain in chains:
            j = chain[-1]
            fits = value is not None and 0 <= value - values[j] - (i - j) <= MAX_MISSED
            if fits and len(chain) > len(best):
                best = chain
        if value is not None:
            chains.append([*best, i])
    longest = max(chains, key=len, default=[])
    trusted = {i: values[i] for i in longest} if len(longest) > 1 else {}
    out = []
    for i, text in enumerate(read):
        before = max((j for j in trusted if j <= i), default=None)
        after = min((j for j in trusted if j >= i), default=None)
        near = [j for j in (before, after) if j is not None]
        offsets = {trusted[j] - j for j in near}
        # Beyond the first or last sure number a missed chapter would go unnoticed: stay close.
        sure = len(near) == 2 or (near and abs(near[0] - i) <= 2)
        if sure and len(offsets) == 1 and (number := offsets.pop() + i) > 0:
            text = str(number).translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯"))
        elif i not in trusted:
            text = UNREAD_NUMBER
        out.append(text)
    return out
