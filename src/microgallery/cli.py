"""Command-line interface for microgallery."""

from __future__ import annotations

import glob
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import click

from . import __version__
from .index import (
    GalleryBuildError,
    GalleryDefaults,
    GallerySettings,
    build_gallery,
)
from .ingest import ArchiveIngestor, IngestError
from .resize import ResizeError, ResizeSpec


@click.group()
@click.version_option(__version__, prog_name="microgallery")
def cli() -> None:
    """Create a compact WebP photo gallery."""


@contextmanager
def _log_progress() -> Iterator[None]:
    """Temporarily emit microgallery INFO logs to stderr."""
    logger = logging.getLogger("microgallery")
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    previous_level = logger.level
    previous_propagate = logger.propagate
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    try:
        yield
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)
        logger.propagate = previous_propagate


def _expand_archive_patterns(patterns: tuple[Path, ...]) -> tuple[Path, ...]:
    """Expand archive glob patterns and return unique files."""
    archives: list[Path] = []
    seen: set[Path] = set()
    for pattern in patterns:
        # expanduser() resolves ~ via HOME on POSIX and USERPROFILE on Windows.
        expanded = str(pattern.expanduser())
        candidates = [expanded]
        if os.name != "nt" and "\\ " in expanded:
            # Accept paths copied from POSIX shells with escaped spaces.
            candidates.append(expanded.replace("\\ ", " "))
        files: list[Path] = []
        for candidate in candidates:
            matches = sorted(
                Path(match) for match in glob.glob(candidate, recursive=True)
            )
            files = [match for match in matches if match.is_file()]
            if files:
                break
        if not files:
            raise click.BadParameter(
                f"no archive files match {pattern}", param_hint="'ARCHIVES...'"
            )
        for path in files:
            resolved = path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                archives.append(path)
    return tuple(archives)


@cli.command()
@click.argument(
    "archives",
    nargs=-1,
    required=True,
    type=click.Path(path_type=Path),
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
    help="WebP quality (1-100); compression effort with --lossless.",
)
@click.option(
    "--lossless/--lossy",
    default=False,
    show_default=True,
    help="Encode lossless WebP images instead of lossy images.",
)
@click.option(
    "--compression",
    type=click.IntRange(0, 6),
    default=4,
    show_default=True,
    help="WebP compression effort (0=fastest, 6=slowest/best); applies to both modes.",
)
@click.option(
    "--resize",
    "resize_expression",
    metavar="SPEC",
    help="Resize preserving proportions: 25%, 240x, x480, or 240x480.",
)
@click.option(
    "--overwrite",
    is_flag=True,
    help="Overwrite existing output images instead of skipping them.",
)
def ingest(
    archives: tuple[Path, ...],
    output_dir: Path,
    quality: int,
    lossless: bool,
    compression: int,
    resize_expression: str | None,
    overwrite: bool,
) -> None:
    """Extract images from ZIP archives and convert them to WebP."""
    try:
        resize = (
            ResizeSpec.parse(resize_expression)
            if resize_expression is not None
            else None
        )
    except ResizeError as exc:
        raise click.BadParameter(str(exc), param_hint="'--resize'") from exc
    try:
        expanded = _expand_archive_patterns(archives)
        with _log_progress():
            report = ArchiveIngestor(
                output_dir,
                quality=quality,
                lossless=lossless,
                compression=compression,
                resize=resize,
                overwrite=overwrite,
            ).ingest(expanded)
    except (IngestError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    click.echo(f"Converted {len(report.converted)} image(s) to {output_dir}.")
    if report.skipped:
        click.echo(f"Skipped {len(report.skipped)} existing image(s).")
    if not report.converted and not report.skipped and not report.failures:
        click.echo("No supported images found.")
    if report.failures:
        raise click.ClickException(
            f"Failed to convert {len(report.failures)} image(s)."
        )


@cli.command()
@click.argument(
    "folder",
    type=click.Path(exists=True, file_okay=False, readable=True, path_type=Path),
)
@click.option(
    "--filename",
    default=GalleryDefaults.filename,
    show_default=True,
    help="Generated HTML filename inside the photo folder.",
)
@click.option(
    "--columns",
    type=click.IntRange(1, 4),
    default=GalleryDefaults.columns,
    show_default=True,
    help="Number of columns in the gallery grid.",
)
@click.option(
    "--clickable/--no-clickable",
    default=GalleryDefaults.clickable,
    show_default=True,
    help="Open a full-size preview when an image is clicked.",
)
@click.option(
    "--window-title",
    help="Title shown in the browser tab. Defaults to a folder-derived title.",
)
@click.option(
    "--gallery-title",
    help="Heading displayed above the gallery. Defaults to a folder-derived title.",
)
@click.option(
    "--footer-text",
    help="Footer text. Defaults to a linked gallery-maker and microgallery credit.",
)
def index(
    folder: Path,
    filename: str,
    columns: int,
    clickable: bool,
    window_title: str | None,
    gallery_title: str | None,
    footer_text: str | None,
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
