# microgallery

A photo gallery that fits into a box.

## Genesis

microgallery provides a small set of command-line tools for turning camera
archives into a static photo gallery:

- A Python project backbone with a `microgallery` CLI entrypoint powered by
  `click`.
- An `ingest` subcommand that extracts JPG and CR3 images from ZIP archives,
  converts them to WebP, and collects them in a single folder.
- An `index` subcommand that runs `gallery-maker` to generate an `index.html`
  gallery from the WebP folder.
- A fork of `gallery-maker` that adds WebP support, proposed upstream as well.

## Instructions

### Ingest camera archives

Sync the project environment and ingest one or more ZIP archives:

```sh
uv sync
uv run microgallery ingest --output webp/ \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

Quoted wildcard patterns are expanded by the `ingest` command, so they work
the same way on Linux, macOS, and Windows.

The `ingest` command reads common image formats (JPEG, PNG, TIFF, WebP, BMP,
GIF), PDF files, camera RAW formats (CR2, CR3, NEF, ARW, DNG, RAF, ORF, RW2,
and others), and HEIC/HEIF images from the archives, converts them to WebP, and
writes them to the output folder. Existing file names get a numeric suffix when
multiple archives contain the same stem. Standard formats are decoded with
Pillow. RAW and HEIC/HEIF images use `rawpy` when installed, otherwise macOS
`sips` or ImageMagick. PDF files are converted with `pdf2image` and poppler;
their first-page handling follows `gallery-maker`'s `fix_images()`
implementation in `vedranaa/gallery_maker`.

### WebP compression

WebP output is lossy by default. `--quality` (1-100, default 85) controls lossy
image quality and compression effort in lossless mode. Lossless WebP files
preserve full image fidelity but are usually larger.

Balanced lossy output for a general photo gallery:

```sh
uv run microgallery ingest --output webp/ --lossy --quality 85 \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

Smaller lossy files for faster sharing or limited storage; quality 60 trades
some fine detail for a noticeably smaller gallery:

```sh
uv run microgallery ingest --output webp/ --lossy --quality 60 \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

Lossless output for archival copies where every pixel must be preserved. Here
`--quality 90` sets compression effort, not image quality: the image stays
lossless, while a higher value spends more CPU time looking for smaller files:

```sh
uv run microgallery ingest --output webp/ --lossless --quality 90 \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

## License

microgallery is licensed under the GNU Affero General Public License v3.0 or
later. The license matches the GPL license of `gallery-maker`.
