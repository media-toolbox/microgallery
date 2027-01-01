"""Command-line interface for microgallery."""

from pathlib import Path

import click

from . import __version__
from .ingest import IngestError, ingest_archives


@click.group()
@click.version_option(__version__, prog_name="microgallery")
def cli() -> None:
    """Create a compact WebP photo gallery."""


@cli.command()
@click.argument(
    "archives",
    nargs=-1,
    required=True,
    type=click.Path(exists=True, dir_okay=False, readable=True, path_type=Path),
)
@click.option(
    "-o",
    "--output",
    "output_dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=Path("webp"),
    show_default=True,
    help="Folder where the converted WebP images are written.",
)
@click.option(
    "--quality",
    type=click.IntRange(1, 100),
    default=85,
    show_default=True,
    help="WebP encoding quality.",
)
def ingest(archives: tuple[Path, ...], output_dir: Path, quality: int) -> None:
    """Extract JPG and CR3 images from ZIP archives and convert them to WebP."""
    try:
        report = ingest_archives(archives, output_dir, quality=quality)
    except (IngestError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    for failure in report.failures:
        click.echo(f"warning: {failure.source}: {failure.reason}", err=True)

    click.echo(f"Converted {len(report.converted)} image(s) to {output_dir}.")
    if not report.converted and not report.failures:
        click.echo("No JPG or CR3 images found.")
    if report.failures:
        raise click.ClickException(
            f"Failed to convert {len(report.failures)} image(s)."
        )


def main() -> None:
    """Run the microgallery command-line interface."""
    cli()


if __name__ == "__main__":
    main()
