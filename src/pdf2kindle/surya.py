"""Optional high-accuracy reading of scanned pages with Surya (ADR 0003).

Surya returns a page's text without positions, which headings, paragraphs and chapter numbers rely
on. So Tesseract still finds the lines, and `fit` puts Surya's words into them.
"""

import atexit
import base64
import hashlib
import html
import io
import json
import logging
import os
import platform
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
import zipfile
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from pathlib import Path

from PIL import Image

from pdf2kindle import bengali
from pdf2kindle.model import Line

log = logging.getLogger(__name__)

PROMPT = "OCR this block image to HTML."  # the wording Surya was trained with
PAGE_SIZE = (1820, 2576)  # pixels; the size the accuracy was measured at
CONTEXT, MAX_TOKENS = 12288, 6000
PAGE_TIMEOUT = 900  # seconds; a page takes minutes without a graphics card
# Below this share of words in common, the two readings are not of the same text.
MIN_AGREEMENT = 0.6

_MODEL_URL = (
    "https://huggingface.co/datalab-to/surya-ocr-2.5-gguf/resolve/"
    "bb8e8dc4ee1dd3609bf31b3f738d70589ffb7ec2/"
)
MODEL, VISION = "surya-2.5.gguf", "surya-2.5-mmproj.gguf"
MODEL_FILES = {
    MODEL: "45fa3e587cf5a475f06e949fbe40e67b759dbcee1830e7effbcb172445d4b6bf",
    VISION: "f245dbf784cf73683a273a37fefae0d0d7983b083a5d2fecf9309476f861f659",
}
# llama.cpp runs the model. This is the version Surya is tested with.
_WINDOWS_SERVER_URL = (
    "https://github.com/ggml-org/llama.cpp/releases/download/b9037/"
    "llama-b9037-bin-win-vulkan-x64.zip"
)
_WINDOWS_SERVER_SHA = "e56a4a4443f2c7d9cd2bc4675744264d9114def4bb7e8ca87cf961b79d99f435"


def folder() -> Path:
    return Path(os.environ.get("PDF2KINDLE_SURYA_DIR", Path.home() / ".pdf2kindle" / "surya"))


def server_path() -> str | None:
    """The llama.cpp server: our own download, else one the user installed."""
    return next(map(str, folder().glob("llama/**/llama-server.exe")), None) or shutil.which(
        "llama-server"
    )


def available() -> bool:
    return bool(server_path()) and all((folder() / name).exists() for name in MODEL_FILES)


# --- installing -----------------------------------------------------------------------


def _download(url: str, path: Path, sha256: str) -> None:
    """Fetch `url` to `path`, which appears only once complete and verified."""
    if path.exists():
        return
    part, digest, done = path.with_name(path.name + ".part"), hashlib.sha256(), 0
    with urllib.request.urlopen(url, timeout=60) as response, part.open("wb") as f:
        total = int(response.headers.get("Content-Length") or 0)
        while chunk := response.read(1 << 20):
            f.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if total:
                print(f"\r  {path.name}: {done * 100 // total}%", end="", flush=True)
    print()
    if digest.hexdigest() != sha256:
        part.unlink()
        raise RuntimeError(f"{path.name} did not download correctly. Please try again.")
    os.replace(part, path)


def install() -> None:
    """Download what is missing; raises RuntimeError with advice if that can't be enough."""
    folder().mkdir(parents=True, exist_ok=True)
    if not server_path():
        if os.name != "nt" or platform.machine().upper() != "AMD64":
            raise RuntimeError(
                "Install llama.cpp first (on a Mac: brew install llama.cpp), "
                "then run this again. See https://github.com/ggml-org/llama.cpp"
            )
        archive = folder() / "llama.zip"
        _download(_WINDOWS_SERVER_URL, archive, _WINDOWS_SERVER_SHA)
        with zipfile.ZipFile(archive) as z:
            z.extractall(folder() / "llama")
        archive.unlink()
    for name, sha256 in MODEL_FILES.items():
        _download(_MODEL_URL + name, folder() / name, sha256)


# --- reading --------------------------------------------------------------------------


def pick_device(listing: str) -> str | None:
    """The graphics card to use from `llama-server --list-devices`, preferring a separate one."""
    devices = re.findall(r"^\s+(\w+): (.+) \(\d+ MiB", listing, re.MULTILINE)
    separate = [d for d in devices if "intel" not in d[1].lower()]
    return (separate or devices or [(None, "")])[0][0]


def plain_text(answer: str) -> str:
    text = re.sub(r"<\|[^>]*\|>", " ", answer)
    return html.unescape(re.sub(r"<[^>]+>", " ", text))


class SuryaReader:
    """Runs the model in a local llama.cpp server for as long as a book needs it."""

    def __init__(self):
        self._process: subprocess.Popen | None = None
        self._port = 0
        self._lock = threading.Lock()  # one page at a time: the model fills a small graphics card

    def start(self) -> None:
        with self._lock:
            self._ensure_running()

    def _ensure_running(self) -> None:
        if self._process and self._process.poll() is None:
            return
        server = server_path()
        if not server or not available():
            raise RuntimeError("High accuracy is not installed. See the README to add it.")
        listing = subprocess.run([server, "--list-devices"], capture_output=True, text=True)
        device = pick_device(listing.stdout)
        on_card = ["-ngl", "99", "--device", device] if device else None
        on_processor = ["-ngl", "0", "--device", "none", "--no-mmproj-offload"]
        if on_card and self._launch(server, on_card):
            return
        log.warning("running Surya without a graphics card; this is slow")
        if not self._launch(server, on_processor):
            raise RuntimeError(f"Surya did not start. Details: {folder() / 'server.log'}")

    def _launch(self, server: str, options: list[str]) -> bool:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self._port = s.getsockname()[1]
        command = [server, "-m", str(folder() / MODEL), "--mmproj", str(folder() / VISION)]
        command += ["--host", "127.0.0.1", "--port", str(self._port), "--parallel", "1"]
        command += ["--ctx-size", str(CONTEXT), "--jinja", "--special", *options]
        with (folder() / "server.log").open("wb") as output:
            self._process = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT)
        atexit.register(self.close)
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline and self._process.poll() is None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self._port}/health", timeout=5):
                    return True
            except OSError:  # not listening yet, or still loading the model
                time.sleep(0.5)
        self.close()
        return False

    def read(self, image: Image.Image) -> str | None:
        """The page's text, or None if the model didn't get to the end of it."""
        image = image.convert("L")
        image.thumbnail(PAGE_SIZE, Image.Resampling.LANCZOS)
        png = io.BytesIO()
        image.save(png, "PNG")
        url = "data:image/png;base64," + base64.b64encode(png.getvalue()).decode()
        content = [
            {"type": "image_url", "image_url": {"url": url}},
            {"type": "text", "text": PROMPT},
        ]
        body = {
            "messages": [{"role": "user", "content": content}],
            "temperature": 0,
            "max_tokens": MAX_TOKENS,
        }
        with self._lock:
            self._ensure_running()
            request = urllib.request.Request(
                f"http://127.0.0.1:{self._port}/v1/chat/completions",
                json.dumps(body).encode(),
                {"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=PAGE_TIMEOUT) as response:
                choice = json.load(response)["choices"][0]
        if choice["finish_reason"] != "stop":
            return None
        return plain_text(choice["message"]["content"])

    def close(self) -> None:
        process, self._process = self._process, None
        if process:
            process.kill()
            process.wait()
        atexit.unregister(self.close)


# --- putting Surya's words into Tesseract's lines -------------------------------------


@dataclass
class _Word:
    text: str
    key: str  # letters and digits only, for comparing
    joined: bool = False  # printed without a space before the next word
    line: int | None = None


def _words(text: str) -> list[_Word]:
    words: list[_Word] = []
    for token in text.split():
        # A word may be hyphenated only because its line ended, so its halves are placed apart.
        parts = re.findall(r"[^-]+-(?=[^-])|.+", token)
        for i, part in enumerate(parts):
            key = re.sub(r"[^\w\u0980-\u09ff]", "", part).strip("ঃ")
            if key:
                words.append(_Word(part, key, joined=i < len(parts) - 1))
            elif words:  # a mark standing alone belongs to the word before it
                words[-1].text += f" {part}"
    return words


def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def _pair(old: list[_Word], new: list[_Word]) -> list[tuple[_Word, _Word]]:
    """Which misread word is which, in order, where the readings differ."""
    if len(old) == len(new):
        return list(zip(old, new, strict=True))
    if len(old) * len(new) > 2500:
        return []
    score = [[0.0] * (len(new) + 1) for _ in range(len(old) + 1)]
    for i, a in enumerate(old, 1):
        for j, b in enumerate(new, 1):
            paired = score[i - 1][j - 1] + _similar(a.key, b.key)
            score[i][j] = max(paired, score[i - 1][j], score[i][j - 1])
    pairs, i, j = [], len(old), len(new)
    while i and j:
        if score[i][j] == score[i - 1][j]:
            i -= 1
        elif score[i][j] == score[i][j - 1]:
            j -= 1
        else:
            i, j = i - 1, j - 1
            pairs.append((old[i], new[j]))
    return pairs[::-1]


def fit(lines: list[Line], reading: str) -> list[Line] | None:
    """`lines` with their words taken from `reading`, or None if it isn't the same text."""
    old = []
    for i, line in enumerate(lines):
        if not line.boxed:  # its number was read separately
            old += [replace(w, line=i) for w in _words(line.text)]
    new = _words(reading)
    agreed = 0
    matcher = SequenceMatcher(None, [w.key for w in old], [w.key for w in new], autojunk=False)
    for _, a1, a2, b1, b2 in matcher.get_opcodes():
        for a, b in _pair(old[a1:a2], new[b1:b2]):
            b.line = a.line
            agreed += _similar(a.key, b.key) >= 0.5
    if not old or agreed < MIN_AGREEMENT * max(len(old), len(new)):
        return None

    # Words only Surya saw join the line before them, unless they look like something else:
    # a page or chapter number, or Surya describing a picture in English.
    in_bengali = bengali.detect_lang(" ".join(w.text for w in old)) == "bn"
    current = next(w.line for w in new if w.line is not None)
    texts: dict[int, str] = {}
    for w in new:
        if w.line is None and (w.key.isdigit() or in_bengali and w.key.isascii()):
            continue
        current = current if w.line is None else w.line
        texts[current] = texts.get(current, "") + w.text + ("" if w.joined else " ")
    return [
        replace(line, text=bengali.normalize_ocr(texts[i].strip())) if i in texts else line
        for i, line in enumerate(lines)
    ]
