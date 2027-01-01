"""Command-line interface for microgallery."""

from pathlib import Path

import click

from . import __version__
from .index import GalleryBuildError, GallerySettings, build_gallery


@click.group()
@click.version_option(__version__, prog_name="microgallery")
def cli() -> None:
    """Create a compact WebP photo gallery."""


@cli.command()
@click.argument(
    "folder",
    type=click.Path(exists=True, file_okay=False, readable=True, path_type=Path),
)
@click.option(
    "--filename",
    default="index.html",
    show_default=True,
    help="Generated HTML filename inside the photo folder.",
)
@click.option(
    "--columns",
    type=click.IntRange(1, 4),
    default=4,
    show_default=True,
    help="Number of columns in the gallery grid.",
)
@click.option(
    "--clickable/--no-clickable",
    default=True,
    show_default=True,
    help="Open a full-size preview when an image is clicked.",
)
@click.option(
    "--window-title",
    default="Gallery",
    show_default=True,
    help="Title shown in the browser tab.",
)
@click.option(
    "--gallery-title",
    default="MY GALLERY",
    show_default=True,
    help="Heading displayed above the gallery.",
)
@click.option(
    "--footer-text",
    default="Made with gallery-maker.",
    show_default=True,
    help="Footer text displayed below the gallery.",
)
def index(
    folder: Path,
    filename: str,
    columns: int,
    clickable: bool,
    window_title: str,
    gallery_title: str,
    footer_text: str,
) -> None:
    """Generate an index.html photo gallery for a folder of images."""
    settings = GallerySettings(
        filename=filename,
        columns=columns,
        clickable=clickable,
        window_title=window_title,
        gallery_title=gallery_title,
        footer_text=footer_text,
    )
    try:
        target = build_gallery(folder, settings)
    except (GalleryBuildError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Created gallery at {target}.")


def main() -> None:
    """Run the microgallery command-line interface."""
    cli()


if __name__ == "__main__":
    main()
