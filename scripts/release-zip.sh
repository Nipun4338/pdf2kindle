#!/usr/bin/env sh
# Builds the ZIP that people download: the committed app and its launchers, without tests or CI.
set -eu
cd "$(dirname "$0")/.."
git archive --format=zip --prefix=pdf2kindle/ -o "${1:-pdf2kindle.zip}" HEAD \
  run.bat run.sh high-accuracy.bat README.md LICENSE CONTEXT.md pyproject.toml uv.lock docs src
