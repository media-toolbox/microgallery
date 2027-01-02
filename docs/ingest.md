# Ingesting camera archives and folders

Run the ingest command[^uv]:

```sh
uvx microgallery ingest --output webp/ \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

The same parameters can be stored in an `mgproject.toml` file; see
[Project configuration](configuration.md).

Inputs can be archive files, folders, or quoted wildcard patterns that expand
to either. Quoted wildcard patterns are expanded by the `ingest` command, so
they work the same way on Linux, macOS, and Windows. A leading `~` also expands
to the user's home directory, using `HOME` on Unix and `USERPROFILE` on Windows.
On POSIX systems, backslash-escaped spaces in patterns are also accepted.

## Supported formats

The `ingest` command reads common image formats (JPEG, PNG, TIFF, WebP, BMP,
GIF), PDF files, camera RAW formats (CR2, CR3, NEF, ARW, DNG, RAF, ORF, RW2,
and others), and HEIC/HEIF images from folders and archives, converts them to
WebP, and writes them to the output folder.

Supported archive formats are ZIP (`.zip`), tar (`.tar`), compressed tar
(`.tar.gz`, `.tgz`, `.tar.bz2`, `.tbz`, `.tbz2`, `.tar.xz`, `.txz`), and
individually compressed files (`.gz`, `.bz2`, `.xz`). Archives inside archives
are extracted recursively, so a tarball stored in a ZIP archive or a ZIP
archive stored in a tarball is processed as well. Each nested container archive
adds its stem to the output name; for example, `photo.jpg` inside `inner.tar`
inside `outer.zip` becomes `outer-inner-photo.webp`. Single-file compression
wrappers (`.gz`, `.bz2`, `.xz`) do not add a name segment, so `photo.jpg.gz`
inside `outer.zip` becomes `outer-photo.webp`.

Folders are traversed recursively. They can contain images, archives, and
nested subfolders in any combination. Each folder counts as one input container
in progress, archive counts, and statistics, and its name prefixes output files
like an archive stem. Hidden entries and `__MACOSX` metadata are skipped, and
an output folder located inside an input folder is excluded from traversal.
An input folder cannot also be used as the output folder. Archives found in
folders are extracted recursively with their stems added to the output name.

microgallery installs `pyvips[binary]`, which bundles libvips, and uses
libvips as its preferred backend for resizing and encoding images to WebP. The
bundled libvips binary includes common formats such as JPEG, PNG, WebP, TIFF,
HEIF, and GIF, but does not include LibRaw/RAW or PDF loaders. RAW files can use
libvips only when the loaded libvips build includes LibRaw/`dcrawload`; the
bundled `pyvips[binary]` wheels do not, so RAW conversion normally falls back to
the decoders below. PDF files always use `pdf2image` and poppler.

Conversion log messages identify the selected backend, for example
`Converting ... using pyvips`, `using imagemagick`, or `using sips+pillow`.

If pyvips is unavailable or cannot decode an input, standard formats are
decoded with Pillow. RAW and HEIC/HEIF images use ImageMagick when available to
apply EXIF orientation, resize, and encode WebP in a single operation. If
ImageMagick is unavailable or cannot decode the input, microgallery falls back
to `rawpy` when installed, otherwise macOS `sips` or ImageMagick decode followed
by Pillow resizing and encoding. PDF files are converted with `pdf2image` and
poppler; their first-page handling follows `gallery-maker`'s `fix_images()`
implementation in `vedranaa/gallery_maker`. EXIF orientation is applied before
resizing and conversion.

Output files are named `<input-stem>-<member-stem>.webp`, where the input stem
is an archive stem or folder name, for example
`Beautiful pics-20270101T181829Z-1-001-A02A4044.webp`. A folder `trip/`
containing `day1/photo.jpg` yields `trip-photo.webp`, and an archive
`inner.zip` inside it yields `trip-inner-photo.webp`. If two members yield the
same name, a numeric suffix is added.

## Re-running ingest

Existing target images are skipped by default, so additional folders or
archives can be ingested incrementally into the same output folder. Pass
`--overwrite` to regenerate existing files, for example after changing
`--resize`, `--quality`, `--lossless`, or `--compression`:

```sh
uvx microgallery ingest --output webp/ --overwrite \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

## Progress and dry run

Before converting images, `ingest` sweeps all input folders, archives, and
nested archives to count the image items to process. During conversion it
displays a `tqdm` progress bar on stderr while keeping log messages readable.

Use `--dry-run` to run only the sweep and report how many images and input
containers would be processed without creating the output folder, writing
files, or converting images:

```sh
uvx microgallery ingest --dry-run --output webp/ \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

The same option can be enabled with `dry_run = true` in `[ingest]` of
`mgproject.toml`. When running `microgallery process` in dry-run mode, gallery
generation is skipped as well.

## Parallel processing

Image conversion runs in parallel batches. The worker count is derived from
available processor cores, capped at 4 to avoid oversubscribing native image
backends such as libvips/ImageMagick, while batch sizes are balanced across
workers and limited to keep at most 32 in-flight items for bounded memory use. Archive
members are still discovered and assigned output names in deterministic order,
and progress and failure reporting work across all batches. Ingest logs the
selected worker count and batch size before conversion starts.

## Ingest statistics

Each non-dry-run ingest writes metadata into a hidden `.mgingest/` directory
directly inside the resolved output folder. With `--output webp/`, the layout is:

```text
webp/
├── <converted>.webp
└── .mgingest/
    ├── operations/
    │   └── ingest-<timestamp>-<uuid>.toml
    └── files/
        └── <output-name>.toml
```

A relative `--output` path resolves against the current working directory.
A relative `[ingest].output` path in `mgproject.toml` resolves against the
configuration file directory, so `output = "webp"` there stores metadata in
`<project>/webp/.mgingest/`. An absolute output path stores metadata directly
inside that output folder.

- `operations/`: unique operation history files, one per run.
- `files/`: one provenance manifest record per converted or overwritten output
  image.

Separate unique operation files avoid collisions between concurrent instances,
while deterministic per-output-file manifest names keep repeated idempotent
ingests coherent. Existing skipped images leave existing manifest records untouched. If a
skipped output image has no manifest (for example after upgrading from an older
version or losing `.mgingest/`), its source and size metadata is backfilled and
marked `backfilled = true`; conversion parameters, conversion timestamp, and
backend are unknown and omitted for that record. Overwriting an image atomically replaces its manifest record with
the new provenance and parameters. After each non-dry-run ingest, microgallery prints a humanized summary and a
small input/output detail table using the collected metadata and current output
files. This includes processed input size and input container count (archives
and folders), conversion outcome counts, current WebP output size/count,
average file size, recorded shrinking parameters, processing start time,
duration, and average duration per processed item. Skipped items are excluded
from the average timing information
so no-op reruns do not skew it. The manifest-based design keeps repeated runs
coherent without double-counting. Operation
history files are an audit trail and should not be summed for current state.

The hidden metadata directory keeps metadata scoped to the output folder; the
static gallery renders the same because image discovery only considers image
files. If a metadata file cannot be written, microgallery logs a warning and
skips that metadata without failing the ingest.

Each operation file contains a record like:

```toml
version = 1

[[ingest]]
timestamp = "2027-01-02T10:00:00+00:00"
duration_seconds = 12.345
input_size_bytes = 20401094656
input_archives = 9
processed_archives = 9
input_items = 598
converted = 598
skipped = 0
failed = 0
output_size_bytes = 34603008
output_items = 613
resize = "1024x"
quality = 70
lossless = false
compression = 6
overwrite = false
```

Each manifest file records the output file's source, sizes, backend, timestamp,
and conversion parameters:

```toml
version = 1

[file]
name = "pics-photo.webp"
source = "pics.zip:photo.jpg"
input_size_bytes = 3024891
output_size_bytes = 55210
backend = "pyvips"
timestamp = "2027-01-02T10:00:00+00:00"
resize = "1024x"
quality = 70
lossless = false
compression = 6
overwrite = true
```

Dry runs do not create or update metadata files.

## Resize images

Use `--resize` to reduce image dimensions while preserving the original aspect
ratio:

- `25%` scales width and height to 25% of the original dimensions.
- `240x` limits the width to 240 pixels.
- `x480` limits the height to 480 pixels.
- `240x480` fits the image inside a 240x480 pixel box.

Pixel limits never upscale smaller images, and percentages above 100 upscale.
For example, resize a batch to 25% of its dimensions:

```sh
uvx microgallery ingest --output webp/ --resize 25% \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

Or combine resizing with lossy compression to keep gallery size small:

```sh
uvx microgallery ingest --output webp/ --resize 240x \
  --lossy --quality 60 --compression 6 \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

## WebP compression

WebP output is lossy by default. `--lossy` selects lossy compression (VP8) and
`--lossless` selects lossless compression (VP8L), which preserves every pixel
but usually produces larger files.

- `--quality` (1-100, default 85) sets lossy image quality. With `--lossless`
  the image remains pixel-exact and this value tunes encoding effort.
- `--compression` (0-6, default 4) sets WebP encoder effort for both lossy and
  lossless output; higher values trade encoding time for smaller files.

Balanced lossy output for a general photo gallery:

```sh
uvx microgallery ingest --output webp/ --lossy --quality 85 --compression 4 \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

Smaller lossy files for faster sharing or limited storage. Lower image quality
and stronger compression effort reduce size, though fine detail is reduced and
encoding takes slightly longer:

```sh
uvx microgallery ingest --output webp/ --lossy --quality 60 --compression 5 \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

Lossless output for archival copies where every pixel must be preserved. In
this mode `--quality` and `--compression` tune compression effort, with
`--compression 6` spending the most CPU for the smallest lossless files:

```sh
uvx microgallery ingest --output webp/ --lossless --quality 90 --compression 6 \
  "Beautiful pics-20270101T181829Z-1-*.zip"
```

[^uv]: Install the [uv](https://docs.astral.sh/uv/) package manager first, for
    example with `brew install uv` or `pip install uv`, or see the
    [installation guide](https://docs.astral.sh/uv/getting-started/installation/)
    for more options.
