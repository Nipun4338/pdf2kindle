# Changelog

Notable changes in each release. Versions follow [Semantic Versioning](https://semver.org).

## [Unreleased]

- Optional high accuracy for scanned books, using Surya. It makes fewer mistakes on worn print but
  is much slower. It is a separate download with its own licence; see the README.

## [0.1.0] - 2027-01-01

First release.

- Converts Bengali, English and mixed PDFs to reflowable EPUBs for Kindle, entirely on your own
  computer.
- Reads scanned books with Tesseract, and keeps pages it can't read reliably as pictures.
- Converts old Bijoy / SutonnyMJ text to Unicode.
- Lets you check and edit the title, cover, table of contents and individual pages before building.
- Shows roughly how long a conversion has left.
- Runs from a one-click launcher, Docker or the command line.
