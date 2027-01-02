# Generate the gallery

Run `gallery-maker` on the WebP output folder through the `index` subcommand[^uv]:

```sh
uvx microgallery index webp/
```

The options can also be stored in an `mgproject.toml` file; see
[Project configuration](configuration.md).

The `index` command writes `index.html` into the photo folder. By default,
both the HTML title and gallery heading are derived from the photo folder name
as `Gallery for <dirname>`. If a timestamp is detected in the folder name or
image filenames, the average month and year are appended, for example
`Gallery for <dirname> » April 2006`.

Use `--filename`, `--columns`, `--no-clickable`, `--window-title`,
`--gallery-title`, and `--footer-text` to customize the gallery. The default
footer links to the `gallery-maker` and `microgallery` repositories.

Clickable galleries support keyboard navigation. Arrow Down opens the zoom
modal with the top-left visible picture, Arrow Up closes the modal, and Arrow
Left or Arrow Right steps to the previous or next picture while the modal is
open. The arrow-key script is only added when the gallery is clickable.

A hamburger menu in the top-right corner opens an **Info** dialog. When ingest
statistics metadata exists in the photo folder, the dialog renders a formatted
report with input/output totals and processing parameters generated from the
same metadata as the `microgallery ingest` summary. Use `--extra-html HTML` or
`[index].extra_html` in `mgproject.toml` to display arbitrary HTML content in
the Info dialog instead. Without metadata or custom HTML, the dialog explains
that no information is available.

The hamburger menu also contains **About**, which describes the microgallery
project and links to its GitHub repository, issue tracker, and Read the Docs
documentation.

The `gallery-maker` dependency is pinned to the `media-toolbox/gallery-maker`
fork until WebP support is available upstream.

[^uv]: Install the [uv](https://docs.astral.sh/uv/) package manager first, for
    example with `brew install uv` or `pip install uv`, or see the
    [installation guide](https://docs.astral.sh/uv/getting-started/installation/)
    for more options.
