# Generate the gallery

Run `gallery-maker` on the WebP output folder through the `index` subcommand:

```sh
uv run microgallery index webp/
```

The `index` command writes `index.html` into the photo folder. Use
`--filename`, `--columns`, `--no-clickable`, `--window-title`,
`--gallery-title`, and `--footer-text` to customize the gallery. The
`gallery-maker` dependency is pinned to the `media-toolbox/gallery-maker` fork
until WebP support is available upstream.
