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
- An AGPL license for microgallery, matching the GPL license of `gallery-maker`.
