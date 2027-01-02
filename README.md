# microgallery

A photo gallery that fits into a box.

Turn camera archives into a compact, self-contained WebP photo gallery with a
single static `index.html`.

## Features

- Ingest JPG, PNG, TIFF, WebP, RAW, HEIC/HEIF, and PDF files from folders, ZIP, tar, and compressed archives, including nested archives and archives inside folders.
- Resize proportionally and choose lossy or lossless WebP compression.
- Use libvips via pyvips as the preferred fast resize and conversion backend, with Pillow/ImageMagick fallbacks.
- Process image conversions in parallel batches based on available processor cores.
- Generate a responsive HTML gallery with `gallery-maker`, including keyboard navigation for the zoom view, an Info dialog for ingest statistics, and an About dialog linking project resources.
- Runs on Linux, macOS, and Windows.

## Quick start

Run the following commands[^uv]:

```sh
uvx microgallery ingest --output webp/ "Beautiful pics-*-*.zip"
uvx microgallery index webp/
```

Open `webp/index.html` in a browser.

## Documentation

- [Project configuration](https://github.com/media-toolbox/microgallery/blob/main/docs/configuration.md) — `mgproject.toml`, `init`, and `process`.
- [Prior art](https://github.com/media-toolbox/microgallery/blob/main/docs/prior-art.md) — self-hosted libraries, static gallery generators, and positioning.
- [Ingest camera archives and folders](https://github.com/media-toolbox/microgallery/blob/main/docs/ingest.md) — formats, path handling, naming,
  resizing, and WebP compression.
- [Generate the gallery](https://github.com/media-toolbox/microgallery/blob/main/docs/gallery.md) — titles, timestamps, and gallery
  options.
- [Releasing](https://github.com/media-toolbox/microgallery/blob/main/docs/releasing.md) — versioning and PyPI publication.

## License

microgallery is licensed under the GNU Affero General Public License v3.0 or
later.

## Credits

With thanks to the people and projects that make microgallery possible:

- The [Python](https://www.python.org/) community and contributors.
- The [Pillow](https://python-pillow.org/) maintainers and contributors.
- The [WebP](https://developers.google.com/speed/webp) team at Google and the
  libwebp contributors.
- [Vedrana Dahl](https://github.com/vedranaa) for
  [gallery-maker](https://github.com/vedranaa/gallery_maker).
- The maintainers of [Click](https://click.palletsprojects.com/),
  [pdf2image](https://github.com/Belval/pdf2image) and Poppler,
  [rawpy](https://github.com/letmaik/rawpy) and LibRaw,
  [ImageMagick](https://imagemagick.org/), and [uv](https://docs.astral.sh/uv/).

[^uv]: Install the [uv](https://docs.astral.sh/uv/) package manager first, for
    example with `brew install uv` or `pip install uv`, or see the
    [installation guide](https://docs.astral.sh/uv/getting-started/installation/)
    for more options.
