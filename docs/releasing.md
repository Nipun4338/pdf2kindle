# Releasing

Releases are built by [release.yml](../.github/workflows/release.yml) when a version tag is pushed.

## Choosing the version

Versions are `MAJOR.MINOR.PATCH`. Before 1.0:

- **Patch** (0.1.0 → 0.1.1): bug fixes only.
- **Minor** (0.1.1 → 0.2.0): new features, or changes that affect how people use the app.

## Steps

1. On a branch, set the version in `pyproject.toml` and `uv.lock`:

   ```bash
   uv version --bump patch   # or: minor
   ```

   Skip this for the first release; the version is already 0.1.0.
2. In `CHANGELOG.md`, move the notes under **Unreleased** into a new `## [X.Y.Z] - YYYY-MM-DD`
   section. This text becomes the release notes, so write it for users.
3. Open a PR titled `chore: release vX.Y.Z` and merge it once CI passes.
4. Tag the merged commit:

   ```bash
   git switch main && git pull
   git tag -a vX.Y.Z -m "vX.Y.Z"
   git push origin vX.Y.Z
   ```

## What happens next

The workflow stops at the first step that fails:

1. Checks that the tag, `pyproject.toml` and `CHANGELOG.md` agree.
2. Runs the full CI checks.
3. Publishes the Docker image as `ghcr.io/nipun4338/pdf2kindle:X.Y.Z` and `:latest`.
4. Publishes a GitHub release with the notes and `pdf2kindle.zip`, the file the README's download
   link points to.

If a release is broken, fix it and release a new patch version. Don't move or reuse a tag.
