# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Unreleased

### Added

- **Index:** Added an About dialog with project information and resource links.
- **Index:** Added an information dialog that renders ingest statistics from metadata.
- **Index:** Added keyboard navigation with arrow keys that opens, closes, and steps through the zoom modal.
- **Ingest:** Added a humanized summary and input/output detail table with processed-item timing statistics to `ingest` output.
- **Ingest:** Added a pyvips/libvips backend as the preferred resize and WebP conversion path.
- **Ingest:** Added recursive folder ingestion for images and archives, including folder glob patterns and rejecting an input folder as the output folder.
- **Ingest:** Processed image conversions in parallel batches sized from available processor cores, capped at four workers.
- **Ingest:** Recorded operation history and per-output-file provenance manifests under a hidden `.mgingest/` directory inside the output folder.

### Changed

- **CLI:** Configured standard logging with timestamps, logger names, and log levels.
- **Ingest:** Logged the selected worker count and batch size for parallel ingest.
- **Docs:** Updated the prior-art survey with current tool status, additional applications, and mobile-app coverage.
- **Ingest:** Included the selected conversion backend in conversion log messages.

## 2027/01/02 v0.1.0

### Added

- **CLI:** Added `microgallery init` to create a blueprint `mgproject.toml` in the working directory.
- **CLI:** Added `microgallery process` to run ingest and index from `mgproject.toml`.
- **Configuration:** Added `mgproject.toml` support for all `ingest` and `index` parameters, with CLI overrides.
- **Docs:** Added a prior-art survey of self-hosted photo libraries and static gallery generators in `docs/prior-art.md`.
- **Ingest:** Added `--dry-run` to emulate ingest after sweeping input sources.
- **Ingest:** Added a `tqdm` progress bar to ingest operations with log-compatible output.
- **Ingest:** Added support for tar, compressed tar, gzip, bzip2, and xz archives, including recursively nested archives.
- **Ingest:** Added a single-step ImageMagick resize and WebP conversion path for RAW and HEIF images.

## 2027/01/02 v0.0.1

### Added

- **CLI:** Added the `microgallery` project backbone with a `click` command group and console entrypoint.
- **Index:** Added the `index` subcommand for generating an `index.html` gallery with `gallery-maker`.
- **Index:** Linked the default gallery footer to the `gallery-maker` and `microgallery` repositories.
- **Index:** Derived default gallery titles from the photo folder name.
- **Index:** Added humanized timestamps to default gallery titles.
- **Ingest:** Added lossless WebP encoding via `--lossless` and compression tuning via `--compression`.
- **Ingest:** Added proportional image resizing with `--resize`.
- **Ingest:** Added the `ingest` subcommand for extracting supported image formats from ZIP archives and converting them to WebP.
- **Ingest:** Prefixed output names with archive stems to avoid cross-archive collisions.
- **Ingest:** Skipped existing output images by default and added `--overwrite`.
- **Packaging:** Added automatic versioning via `versioningit` and PyPI trusted publishing.

### Changed

- **License:** Switched the project license from MIT to AGPL-3.0-or-later.

### Fixed

- **Ingest:** Corrected image orientation for EXIF-rotated and externally decoded images.
