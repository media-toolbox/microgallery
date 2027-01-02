# Generate the gallery

Run `gallery-maker` on the WebP output folder through the `index` subcommand[^uv]:

```sh
uvx microgallery index webp/
```

The options can also be stored in an `mgproject.toml` file; see
[Project configuration](configuration.md).

When ingest metadata is present in the photo folder's `.mgingest/` directory,
`index` also prints a humanized ingest summary and a small input/output detail
table after creating the gallery. This includes processed input size and
archive count, conversion outcome counts, current WebP output size/count,
average file size, the recorded shrinking parameters, and processing start
time/duration with average duration per input item.

The `index` command writes `index.html` into the photo folder. By default,
both the HTML title and gallery heading are derived from the photo folder name
as `Gallery for <dirname>`. If a timestamp is detected in the folder name or
image filenames, the average month and year are appended, for example
`Gallery for <dirname> » April 2006`.

Use `--filename`, `--columns`, `--no-clickable`, `--window-title`,
`--gallery-title`, and `--footer-text` to customize the gallery. The default
footer links to the `gallery-maker` and `microgallery` repositories.

The `gallery-maker` dependency is pinned to the `media-toolbox/gallery-maker`
fork until WebP support is available upstream.

[^uv]: Install the [uv](https://docs.astral.sh/uv/) package manager first, for
    example with `brew install uv` or `pip install uv`, or see the
    [installation guide](https://docs.astral.sh/uv/getting-started/installation/)
    for more options.
