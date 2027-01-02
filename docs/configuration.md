# Project configuration

`mgproject.toml` stores all settings for `ingest` and `index` so a project can
be processed with a single command.

Create a blueprint in the working directory:

```sh
uvx microgallery init
```

`init` writes `mgproject.toml` and refuses to overwrite an existing file. The
blueprint contains all supported options:

```toml
[ingest]
archives = ["*.zip"]
output = "webp"
quality = 85
lossless = false
compression = 4
# resize = "25%"
overwrite = false
dry_run = false

[index]
folder = "webp"
filename = "index.html"
columns = 4
clickable = true
# window_title = "Summer"
# gallery_title = "Holiday photos"
# footer_text = "Made with gallery-maker and microgallery."
# extra_html = "<p>Custom gallery information.</p>"
```

Paths, folders, and glob patterns are resolved relative to the configuration
file. `[ingest].archives` accepts archive files, folders, or glob patterns
matching either. A leading `~` expands to the user's home directory. The
options match the flags of `microgallery ingest` and `microgallery index`:

- `[ingest]`: `archives`, `output`, `quality`, `lossless`, `compression`,
  `resize`, `overwrite`, `dry_run`.
- `[index]`: `folder`, `filename`, `columns`, `clickable`, `window_title`,
  `gallery_title`, `footer_text`, `extra_html`. `extra_html` provides arbitrary
  HTML content for the gallery Info dialog and defaults to an ingest statistics
  report when metadata exists.

## Process a project

Run both ingest and index from `mgproject.toml`:

```sh
uvx microgallery process
```

The command reads `./mgproject.toml` by default; pass `--config PATH` to use a
different file. When `[index].folder` is omitted, `process` indexes the
`[ingest].output` folder. Ingest statistics are written into a hidden
`.mgingest/` directory inside the output folder: unique operation history files
plus per-output-file provenance manifests. This avoids concurrent collisions
and keeps repeated ingests coherent.

`microgallery ingest` and `microgallery index` also read `./mgproject.toml`
when present, or an explicit `--config PATH` file. Each command validates only
its own configuration section, while `process` validates both. Positional
arguments and command-line flags override the corresponding configuration
values:

```sh
uvx microgallery ingest --overwrite "archive-*.zip"
uvx microgallery index --columns 2
```

Without a configuration file, both commands keep their standalone defaults.
