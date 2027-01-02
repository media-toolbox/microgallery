"""Command-line interface for microgallery."""

from __future__ import annotations

import glob
import logging
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import TypeVar

import click

from . import __version__
from .config import (
    CONFIG_FILENAME,
    ConfigError,
    IndexConfig,
    IngestConfig,
    ProjectConfig,
    discover_config,
)
from .index import GalleryBuildError, GalleryDefaults, build_gallery
from .ingest import ArchiveIngestor, IngestError, IngestReport
from .resize import ResizeError, ResizeSpec

ConfigT = TypeVar("ConfigT")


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


def _resolve_config_path(
    config_path: Path | None, *, required: bool
) -> Path | None:
    """Return the explicit or discovered configuration file path."""
    if config_path is not None:
        return config_path
    path = discover_config()
    if path is None and required:
        raise click.ClickException(
            f"configuration file not found in {Path.cwd()}; "
            "run 'microgallery init' first"
        )
    return path


def _load_config(
    loader: Callable[[Path], ConfigT],
    config_path: Path | None,
    *,
    required: bool,
) -> ConfigT | None:
    """Load configuration with the given section loader."""
    path = _resolve_config_path(config_path, required=required)
    if path is None:
        return None
    try:
        return loader(path)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc


def _perform_ingest(config: IngestConfig) -> IngestReport:
    """Run an ingest operation for a fully resolved configuration."""
    if not config.archives:
        raise click.UsageError(
            "Missing argument 'ARCHIVES...' and no [ingest].archives "
            "configured"
        )
    try:
        expanded = _expand_archive_patterns(config.archives)
        with _log_progress():
            return ArchiveIngestor(
                config.output_dir,
                quality=config.quality,
                lossless=config.lossless,
                compression=config.compression,
                resize=config.resize,
                overwrite=config.overwrite,
            ).ingest(expanded)
    except (IngestError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc


def _report_ingest(report: IngestReport, output_dir: Path) -> None:
    """Display ingest results and fail when conversions failed."""
    click.echo(f"Converted {len(report.converted)} image(s) to {output_dir}.")
    if report.skipped:
        click.echo(f"Skipped {len(report.skipped)} existing image(s).")
    if not report.converted and not report.skipped and not report.failures:
        click.echo("No supported images found.")
    if report.failures:
        raise click.ClickException(
            f"Failed to convert {len(report.failures)} image(s)."
        )


def _perform_index(config: IndexConfig) -> Path:
    """Run a gallery index operation for a fully resolved configuration."""
    if config.folder is None:
        raise click.UsageError(
            "Missing argument 'FOLDER' and no [index].folder configured"
        )
    try:
        return build_gallery(config.folder, config.gallery_settings())
    except (GalleryBuildError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc


@cli.command()
def init() -> None:
    """Create a blueprint mgproject.toml in the working directory."""
    path = Path.cwd() / CONFIG_FILENAME
    try:
        ProjectConfig.write_blueprint(path)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Created {path.name}.")


@cli.command()
@click.argument(
    "archives",
    nargs=-1,
    required=False,
    type=click.Path(path_type=Path),
)
@click.option(
    "-o",
    "--output",
    "output_dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="Folder where the converted WebP images are written [default: webp].",
)
@click.option(
    "--quality",
    type=click.IntRange(1, 100),
    default=None,
    help="WebP quality (1-100); compression effort with --lossless "
    "[default: 85].",
)
@click.option(
    "--lossless/--lossy",
    default=None,
    help="Encode lossless WebP images instead of lossy images.",
)
@click.option(
    "--compression",
    type=click.IntRange(0, 6),
    default=None,
    help="WebP compression effort (0=fastest, 6=slowest/best); applies to "
    "both modes [default: 4].",
)
@click.option(
    "--resize",
    "resize_expression",
    metavar="SPEC",
    help="Resize preserving proportions: 25%, 240x, x480, or 240x480.",
)
@click.option(
    "--overwrite/--no-overwrite",
    default=None,
    help="Overwrite existing output images instead of skipping them.",
)
@click.option(
    "--config",
    "config_path",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help=f"Project configuration file [default: ./{CONFIG_FILENAME} if present].",
)
def ingest(
    archives: tuple[Path, ...],
    output_dir: Path | None,
    quality: int | None,
    lossless: bool | None,
    compression: int | None,
    resize_expression: str | None,
    overwrite: bool | None,
    config_path: Path | None,
) -> None:
    """Extract images from archives and convert them to WebP."""
    configured = _load_config(
        ProjectConfig.load_ingest, config_path, required=False
    )
    defaults = configured if configured is not None else IngestConfig()
    try:
        resize = (
            ResizeSpec.parse(resize_expression)
            if resize_expression is not None
            else defaults.resize
        )
    except ResizeError as exc:
        raise click.BadParameter(str(exc), param_hint="'--resize'") from exc
    config = IngestConfig(
        archives=archives or defaults.archives,
        output_dir=output_dir if output_dir is not None else defaults.output_dir,
        quality=quality if quality is not None else defaults.quality,
        lossless=lossless if lossless is not None else defaults.lossless,
        compression=(
            compression if compression is not None else defaults.compression
        ),
        resize=resize,
        overwrite=overwrite if overwrite is not None else defaults.overwrite,
    )
    report = _perform_ingest(config)
    _report_ingest(report, config.output_dir)


@cli.command()
@click.argument(
    "folder",
    required=False,
    type=click.Path(exists=True, file_okay=False, readable=True, path_type=Path),
)
@click.option(
    "--filename",
    default=None,
    help=f"Generated HTML filename inside the photo folder "
    f"[default: {GalleryDefaults.filename}].",
)
@click.option(
    "--columns",
    type=click.IntRange(1, 4),
    default=None,
    help=f"Number of columns in the gallery grid "
    f"[default: {GalleryDefaults.columns}].",
)
@click.option(
    "--clickable/--no-clickable",
    default=None,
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
@click.option(
    "--config",
    "config_path",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help=f"Project configuration file [default: ./{CONFIG_FILENAME} if present].",
)
def index(
    folder: Path | None,
    filename: str | None,
    columns: int | None,
    clickable: bool | None,
    window_title: str | None,
    gallery_title: str | None,
    footer_text: str | None,
    config_path: Path | None,
) -> None:
    """Generate an index.html photo gallery for a folder of images."""
    configured = _load_config(
        ProjectConfig.load_index, config_path, required=False
    )
    defaults = configured if configured is not None else IndexConfig()
    config = IndexConfig(
        folder=folder if folder is not None else defaults.folder,
        filename=filename if filename is not None else defaults.filename,
        columns=columns if columns is not None else defaults.columns,
        clickable=clickable if clickable is not None else defaults.clickable,
        window_title=(
            window_title if window_title is not None else defaults.window_title
        ),
        gallery_title=(
            gallery_title
            if gallery_title is not None
            else defaults.gallery_title
        ),
        footer_text=(
            footer_text if footer_text is not None else defaults.footer_text
        ),
    )
    target = _perform_index(config)
    click.echo(f"Created gallery at {target}.")


@cli.command()
@click.option(
    "--config",
    "config_path",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help=f"Project configuration file [default: ./{CONFIG_FILENAME}].",
)
def process(config_path: Path | None) -> None:
    """Ingest images and generate the gallery using mgproject.toml."""
    project = _load_config(ProjectConfig.load, config_path, required=True)
    assert project is not None
    if not project.ingest.archives:
        raise click.ClickException(
            "[ingest].archives must configure at least one archive"
        )
    report = _perform_ingest(project.ingest)
    _report_ingest(report, project.ingest.output_dir)
    # Default the gallery folder to the ingest output when omitted.
    index_config = project.index
    if index_config.folder is None:
        index_config = replace(index_config, folder=project.ingest.output_dir)
    target = _perform_index(index_config)
    click.echo(f"Created gallery at {target}.")


def main() -> None:
    """Run the microgallery command-line interface."""
    cli()


if __name__ == "__main__":
    main()
