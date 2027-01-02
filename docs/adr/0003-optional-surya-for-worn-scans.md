# Optional Surya for worn scans

On six transcribed passages (568 words) of a worn Bengali book, Tesseract read 90% of words correctly. Other scan sizes, clean-up, word lists and Tesseract's other Bengali model made no clear difference; Surya 2.5 read 96%. So a Conversion can opt in to Surya, run locally with llama.cpp. Tesseract stays the default: it is far faster, works on any computer and is open source.

Surya returns text without positions, which headings, paragraphs and chapter numbers need. Tesseract therefore still reads every page, and Surya's words replace Tesseract's in the lines it found. A page where the two readings don't agree keeps Tesseract's, which also guards against text the model makes up.

## Consequences

Surya's model licence is not open source: it limits commercial use. [ADR 0001](0001-permissive-pdf-stack-instead-of-pymupdf.md) still applies to everything we ship, so Surya is never bundled, a dependency or downloaded unasked; users fetch it from its makers and accept its terms.

## Considered Options

- PaddleOCR-VL 1.5 (Apache 2.0): 84% of words on the same passages, worse than Tesseract.
- Replacing Tesseract with Surya: loses line positions, and needs a graphics card to be usable.
