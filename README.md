# pdf2kindle

[![CI](https://github.com/Nipun4338/pdf2kindle/actions/workflows/ci.yml/badge.svg)](https://github.com/Nipun4338/pdf2kindle/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Turn a PDF (Bengali, English or mixed) into a **reflowable EPUB** that reads well on a Kindle.
Everything runs on your own machine: no accounts, no API keys, and your books never leave it.

- **Digital PDFs**: text is extracted, paragraphs are rebuilt, end-of-line hyphens are joined,
  and running headers, footers and page numbers are removed.
- **Bijoy / SutonnyMJ PDFs**: old pre-Unicode Bengali text is remapped to Unicode.
- **Scanned PDFs, and Bengali PDFs whose text layer is broken**: OCR'd with Tesseract
  (`ben+eng`).
- **Pages that can't be reflowed reliably** (tables, multi-column layouts, maths, low-confidence
  OCR) are kept as page images (an *Image Fallback*), so you never get garbled text.
- **Navigation**: the table of contents comes from the PDF's bookmarks, or from heading sizes if
  there are none. You can edit it before building.
- **Kindle compatibility**: EPUB 3 plus an NCX, Noto Serif Bengali embedded whenever there is
  Bengali text, footnotes collected at the end of each chapter, and images compressed so the book
  stays under Send-to-Kindle's 50 MB email limit.

![Reviewing a conversion: book details, table of contents and the per-page conversion report](docs/screenshot.png)

Vocabulary is defined in [CONTEXT.md](CONTEXT.md); key decisions are in [docs/adr](docs/adr).

## Getting started

You don't need any technical knowledge, an account or a payment. You need an internet connection
the first time only.

### Windows

1. **Download** [pdf2kindle.zip](https://github.com/Nipun4338/pdf2kindle/releases/latest/download/pdf2kindle.zip).
2. **Extract it**: right-click the ZIP file, choose **Extract All**, then **Extract**. Put the
   folder somewhere you'll find it again, such as Documents.
3. **Open the extracted folder** and double-click **`run.bat`** (it may show as just `run`).
   - If Windows says "Windows protected your PC", click **More info**, then **Run anyway**.
     Windows shows this for files downloaded from the internet that it doesn't recognise.
4. **Wait for the first-time setup**, which takes a few minutes. When it asks to install
   Tesseract, press **Y**: it is the free tool that reads scanned books. If Windows then asks
   for permission, click **Yes**.
5. **Your browser opens** the app. Keep the black window open while you use it, and close it when
   you're done.

Next time, just double-click `run.bat` again. It starts in a few seconds.

**Optional: fewer mistakes in scanned books.** Double-click **`high-accuracy.bat`** once, after the
first-time setup. See [High accuracy](#high-accuracy-optional).

### Mac and Linux

These need a few commands in the Terminal app.

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), which also takes care of
   Python.
2. Install Tesseract, which reads scanned books. On a Mac with [Homebrew](https://brew.sh):
   `brew install tesseract`. On Ubuntu or Debian: `sudo apt install tesseract-ocr`.
3. Download and extract
   [pdf2kindle.zip](https://github.com/Nipun4338/pdf2kindle/releases/latest/download/pdf2kindle.zip).
4. In Terminal, type `sh ` (with a space), drag `run.sh` from the extracted folder into the window,
   and press Enter. Use the same step to start it next time.

### Convert your first book

1. Choose your PDF and click **Start conversion**.
2. Wait for it to finish. Ordinary PDFs are quick; a scanned book of a few hundred pages can take
   15 minutes or more.
3. Check the title and the table of contents, then click **Build EPUB** and download the book.
4. Upload it to [Send to Kindle](https://www.amazon.com/sendtokindle). It appears on your Kindle
   after a few minutes.

### High accuracy (optional)

Worn scans can be read with [Surya](https://github.com/datalab-to/surya) as well as Tesseract. On
six passages of a worn Bengali book it got 96% of words right, against 90% for Tesseract alone.

- **Setup**: on Windows, double-click `high-accuracy.bat`. Elsewhere, install
  [llama.cpp](https://github.com/ggml-org/llama.cpp) (on a Mac: `brew install llama.cpp`) and run
  `uv run pdf2kindle get-high-accuracy`. It downloads about 1.4 GB.
- **Use**: tick **High accuracy for scanned books** before you start a conversion.
- **Speed**: about 23 seconds a page on a laptop with a 4 GB graphics card, so a 300-page book
  takes about two hours. Without a graphics card it takes minutes a page.
- **Check it**: it can replace an unclear word with a different real word, which is harder to spot
  than a misspelling.
- **Licence**: Surya's model is not open source. It is free for research, personal use and
  companies under $5M in funding or revenue, with
  [conditions](https://github.com/datalab-to/surya/blob/master/MODEL_LICENSE), and asks
  you to credit Surya if you share what it produced. pdf2kindle doesn't include it; you download it
  from its makers.

To remove it, delete the `.pdf2kindle/surya` folder in your home folder.

### If something goes wrong

| Problem | What to do |
|---|---|
| "Some files are missing" | You opened `run.bat` inside the ZIP. Extract the ZIP first (step 2). |
| "Setup failed" | Check your internet connection and run `run.bat` again. |
| The browser didn't open | Open <http://127.0.0.1:8000> yourself while the black window is open. |
| It says the address or port is already in use | The app is already running. Use the window you already have open. |
| Pages of a scanned book come out as pictures | Tesseract is missing. Run `run.bat` again and press **Y**. Very faint pages stay as pictures on purpose. |
| Some words are wrong | The book is a scan and the print is worn. Try [high accuracy](#high-accuracy-optional), or click **Use image** on a page to keep it as a picture. |
| A conversion disappeared | Conversions are deleted after 30 days. Download the books you want to keep. |

Still stuck? [Open an issue](https://github.com/Nipun4338/pdf2kindle/issues) and describe what you
see.

## Other ways to run it

These are for people comfortable with a command line.

### Docker (Tesseract and the Bengali models included)

```bash
docker build -t pdf2kindle .
```
```bash
docker run --rm -p 8000:8000 -v pdf2kindle-data:/data pdf2kindle
```

Tagged releases also publish `ghcr.io/nipun4338/pdf2kindle`.

Then open <http://localhost:8000>.

### Manual setup (Windows, macOS, Linux)

1. Install [uv](https://docs.astral.sh/uv/) and Python 3.12+.
2. Install Tesseract with Bengali support:
   - **Windows**: `winget install UB-Mannheim.TesseractOCR`. During setup, tick *Bengali* under
     additional languages. Alternatively, put `ben.traineddata` from
     [tessdata_best](https://github.com/tesseract-ocr/tessdata_best) in the `tessdata` folder.
   - **macOS**: `brew install tesseract tesseract-lang`
   - **Debian/Ubuntu**: `sudo apt install tesseract-ocr tesseract-ocr-ben`

   For the best Bengali accuracy, put the `tessdata_best` models (`ben`, `eng`, `osd`) in
   `~/.pdf2kindle/tessdata`. The app uses that folder automatically unless `TESSDATA_PREFIX` is
   set.
3. Start it:

```bash
uv run pdf2kindle serve
```

Without Tesseract the app still works, but pages that need OCR become page images.

### Command line

```bash
uv run pdf2kindle convert book.pdf book.epub --lang auto
```

Add `--accurate` for [high accuracy](#high-accuracy-optional).

## Using it

1. Upload a PDF. Optionally choose its language and whether to strip headers and footers.
2. Wait for analysis. Progress is shown per page, and you can leave the page while it runs.
3. Review:
   - **Book details**: title, author and cover (page 1 or an uploaded image).
   - **Table of contents**: rename, remove, add, or switch entries between *chapter* and
     *sub-section*.
   - **Conversion report**: each page's kind (text, legacy, scanned or complex), whether it became
     a page image, and its OCR confidence. Click **Use text** or **Use image** to override a page.
4. Click **Build EPUB**, download it, and send it with
   [Send to Kindle](https://www.amazon.com/sendtokindle).

Conversions are stored in `~/.pdf2kindle` (or `$PDF2KINDLE_DATA_DIR`) and deleted after 30 days
(`$PDF2KINDLE_RETENTION_DAYS`).

| Setting | Default | Meaning |
|---|---|---|
| `PDF2KINDLE_DATA_DIR` | `~/.pdf2kindle` | where uploads, cached pages and EPUBs live |
| `PDF2KINDLE_RETENTION_DAYS` | `30` | conversions older than this are removed |
| `PDF2KINDLE_SURYA_DIR` | `~/.pdf2kindle/surya` | where the optional high-accuracy model lives |
| `TESSERACT_CMD` | on `PATH` | path to the `tesseract` executable |
| `TESSDATA_PREFIX` | `~/.pdf2kindle/tessdata` if present | folder with `ben`/`eng` `.traineddata` |

## Development

```bash
uv sync
uv run playwright install chromium   # fixture PDFs and end-to-end tests
sh scripts/get-epubcheck.sh          # EPUB validator (needs Java)
uv run ruff check src tests && uv run ruff format --check src tests
uv run pytest
```

Test PDFs are generated in code ([tests/fixtures.py](tests/fixtures.py)), so no copyrighted books
are committed. Tests that need Tesseract or epubcheck skip when those aren't installed; CI installs
both.

### How it works

```
PDF ─► pdf.py        pdfminer.six lines + fonts, pypdfium2 rendering and bookmarks
    ─► classify.py   Text / Legacy-Encoded / Scanned / Complex per page
    ─► legacy/       Bijoy → Unicode          ocr.py  Tesseract (+ deskew, binarise)
                                              surya.py  optional high-accuracy wording
    ─► layout.py     page noise, footnotes, headings, paragraphs, de-hyphenation
    ─► assemble.py   chapters from the TOC, figures, Image Fallback pages
    ─► epub.py       EPUB 3 + NCX, embedded Bengali font
```

Releases are described in [docs/releasing.md](docs/releasing.md) and listed in the
[changelog](CHANGELOG.md).

## Licence

MIT. Noto Serif Bengali is under the SIL Open Font License. The dependencies were chosen to be
MIT/Apache/BSD-compatible; see [ADR 0001](docs/adr/0001-permissive-pdf-stack-instead-of-pymupdf.md).

---

Made by [Nipun Paul](https://nipun4338.github.io).
