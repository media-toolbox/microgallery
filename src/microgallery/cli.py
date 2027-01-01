"""Command-line interface for microgallery."""

import click

from . import __version__


@click.group()
@click.version_option(__version__, prog_name="microgallery")
def cli() -> None:
    """Create a compact WebP photo gallery."""


def main() -> None:
    """Run the microgallery command-line interface."""
    cli()


if __name__ == "__main__":
    main()
