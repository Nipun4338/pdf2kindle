# Changelog

Notable changes in each release. Versions follow [Semantic Versioning](https://semver.org).

## [Unreleased]

## [0.2.1] - 2027-01-02

- Clearer instructions in the README: adding and using high accuracy step by step, updating to a new
  version, and fixes for more common problems. The app itself works the same as 0.2.0.

## [0.2.0] - 2027-01-02

- New optional **high accuracy** for scanned books, using Surya. In a test on a worn Bengali book it
  got 96% of words right, against 90% before. It is much slower, about two hours for a 300-page book
  on a laptop with a graphics card, so it is off unless you choose it.
- To add it on Windows, run `high-accuracy.bat` once. It is a separate 1.4 GB download with its own
  licence, which limits commercial use. See the
  [README](https://github.com/Nipun4338/pdf2kindle#high-accuracy-optional).

## [0.1.0] - 2027-01-01

First release.

- Converts Bengali, English and mixed PDFs to reflowable EPUBs for Kindle, entirely on your own
  computer.
- Reads scanned books with Tesseract, and keeps pages it can't read reliably as pictures.
- Converts old Bijoy / SutonnyMJ text to Unicode.
- Lets you check and edit the title, cover, table of contents and individual pages before building.
- Shows roughly how long a conversion has left.
- Runs from a one-click launcher, Docker or the command line.
