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
the same way on Linux, macOS, and Windows. A leading `~` also expands to the
user's home directory, using `HOME` on Unix and `USERPROFILE` on Windows.
On POSIX systems, backslash-escaped spaces in patterns are also accepted.

The `ingest` command reads common image formats (JPEG, PNG, TIFF, WebP, BMP,
GIF), PDF files, camera RAW formats (CR2, CR3, NEF, ARW, DNG, RAF, ORF, RW2,
and others), and HEIC/HEIF images from the archives, converts them to WebP, and
writes them to the output folder. Output files are named
`<archive-stem>-<member-stem>.webp`, for example
`Beautiful pics-20270101T181829Z-1-001-A02A4044.webp`. If two members within the
same archive yield the same name, a numeric suffix is added. Standard formats
are decoded with Pillow. RAW and HEIC/HEIF images use `rawpy` when installed,
otherwise macOS `sips` or ImageMagick. PDF files are converted with `pdf2image`
and poppler;
their first-page handling follows `gallery-maker`'s `fix_images()`
implementation in `vedranaa/gallery_maker`. EXIF orientation is applied before
resizing and conversion.

### Re-running ingest

Existing target images are skipped by default, so additional archives can be
ingested incrementally into the same output folder. Pass `--overwrite` to
regenerate existing files, for example after changing `--resize`,
`--quality`, `--lossless`, or `--compression`:

```sh
uv run microgallery ingest --output webp/ --overwrite \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

### Resize images

Use `--resize` to reduce image dimensions while preserving the original aspect
ratio:

- `25%` scales width and height to 25% of the original dimensions.
- `240x` limits the width to 240 pixels.
- `x480` limits the height to 480 pixels.
- `240x480` fits the image inside a 240x480 pixel box.

Pixel limits never upscale smaller images, and percentages above 100 upscale.
For example, resize a batch to 25% of its dimensions:

```sh
uv run microgallery ingest --output webp/ --resize 25% \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

Or combine resizing with lossy compression to keep gallery size small:

```sh
uv run microgallery ingest --output webp/ --resize 240x \
  --lossy --quality 60 --compression 6 \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

### WebP compression

WebP output is lossy by default. `--lossy` selects lossy compression (VP8) and
`--lossless` selects lossless compression (VP8L), which preserves every pixel
but usually produces larger files.

- `--quality` (1-100, default 85) sets lossy image quality. With `--lossless`
  the image remains pixel-exact and this value tunes encoding effort.
- `--compression` (0-6, default 4) sets WebP encoder effort for both lossy and
  lossless output; higher values trade encoding time for smaller files.

Balanced lossy output for a general photo gallery:

```sh
uv run microgallery ingest --output webp/ --lossy --quality 85 --compression 4 \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

Smaller lossy files for faster sharing or limited storage. Lower image quality
and stronger compression effort reduce size, though fine detail is reduced and
encoding takes slightly longer:

```sh
uv run microgallery ingest --output webp/ --lossy --quality 60 --compression 5 \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

Lossless output for archival copies where every pixel must be preserved. In
this mode `--quality` and `--compression` tune compression effort, with
`--compression 6` spending the most CPU for the smallest lossless files:

```sh
uv run microgallery ingest --output webp/ --lossless --quality 90 --compression 6 \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

### Generate the gallery

Run `gallery-maker` on the WebP output folder through the `index` subcommand:

```sh
uv run microgallery index webp/
```

The `index` command writes `index.html` into the photo folder. By default,
both the HTML title and gallery heading are derived from the photo folder name
as `Gallery for <dirname>`. If a timestamp is detected in the folder name or
image filenames, the average month and year are appended, for example
`Gallery for <dirname> » April 2006`. Use `--filename`, `--columns`,
`--no-clickable`, `--window-title`, `--gallery-title`, and `--footer-text` to
customize the gallery. The default footer links to the `gallery-maker` and `microgallery`
repositories. The `gallery-maker` dependency is pinned to the
`media-toolbox/gallery-maker` fork
until WebP support is available upstream.

## Releasing

Package versions are derived from Git tags with `versioningit` using tags like
`vX.Y.Z`. Pushing a matching tag triggers the PyPI release workflow, which
builds and checks the source distribution and wheel, then publishes through
PyPI trusted publishing using the `pypi` GitHub environment. Configure the
matching trusted publisher in the PyPI project settings before the first
release.

## License

microgallery is licensed under the GNU Affero General Public License v3.0 or
later. The license matches the GPL license of `gallery-maker`.
