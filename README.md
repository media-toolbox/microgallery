# microgallery

A photo gallery that fits into a box.

Turn camera archives into a compact, self-contained WebP photo gallery with a
single static `index.html`.

## Features

- Ingest JPG, PNG, TIFF, WebP, RAW, HEIC/HEIF, and PDF files from ZIP archives.
- Resize proportionally and choose lossy or lossless WebP compression.
- Generate a responsive HTML gallery with `gallery-maker`.
- Runs on Linux, macOS, and Windows.

## Quick start

```sh
uv sync
uv run microgallery ingest --output webp/ "Beautiful pics-*-*.zip"
uv run microgallery index webp/
```

Open `webp/index.html` in a browser.

## Documentation

- [Ingest camera archives](https://github.com/media-toolbox/microgallery/blob/main/docs/ingest.md) — formats, path handling, naming,
  resizing, and WebP compression.
- [Generate the gallery](https://github.com/media-toolbox/microgallery/blob/main/docs/gallery.md) — titles, timestamps, and gallery
  options.
- [Releasing](https://github.com/media-toolbox/microgallery/blob/main/docs/releasing.md) — versioning and PyPI publication.

## License

microgallery is licensed under the GNU Affero General Public License v3.0 or
later.
