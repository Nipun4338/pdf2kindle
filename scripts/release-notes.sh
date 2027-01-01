#!/usr/bin/env sh
# Prints the CHANGELOG.md section for a tag such as v0.1.0. Fails if the tag doesn't match the
# version in pyproject.toml or the section is missing or empty.
set -eu
cd "$(dirname "$0")/.."
version="${1#v}"
declared="$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)"
if [ "$version" != "$declared" ]; then
  echo "Tag $1 does not match version $declared in pyproject.toml" >&2
  exit 1
fi
notes="$(awk -v heading="## [$version]" '
  index($0, "## [") == 1 { found = index($0, heading) == 1; next }
  found' CHANGELOG.md)"
if [ -z "$notes" ]; then
  echo "CHANGELOG.md has no notes for $version" >&2
  exit 1
fi
printf '%s\n' "$notes"
