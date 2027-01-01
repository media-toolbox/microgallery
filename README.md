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
  See [docs/index.md](docs/index.md) for usage instructions.
- A fork of `gallery-maker` that adds WebP support, proposed upstream as well.

## License

microgallery is licensed under the GNU Affero General Public License v3.0 or
later. The license matches the GPL license of `gallery-maker`.
