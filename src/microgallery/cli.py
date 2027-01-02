"""Command-line interface for microgallery."""

from __future__ import annotations

import glob
import logging
import os
import sys
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from dataclasses import replace
from pathlib import Path
from typing import TypeVar

import click
from tqdm import tqdm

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
from .ingest import (
    ArchiveIngestor,
    ArchiveSweeper,
    IngestError,
    IngestPlan,
    IngestReport,
    input_size_bytes,
)
from .reporting import IngestSummary
from .resize import ResizeError, ResizeSpec
from .stats import (
    IngestStats,
    StatsError,
    StatsStore,
    StatsWriteError,
)

ConfigT = TypeVar("ConfigT")


LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

logger = logging.getLogger(__name__)


class ProgressLogHandler(logging.StreamHandler):
    """Stream log records above an active tqdm progress bar."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            tqdm.write(self.format(record), file=self.stream)
            self.flush()
        except Exception:
            self.handleError(record)


def configure_logging() -> None:
    """Configure standard logging with timestamps for CLI output."""
    handler = ProgressLogHandler()
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    logging.basicConfig(
        level=logging.INFO,
        format=LOG_FORMAT,
        handlers=[handler],
        force=True,
    )


class InputPatterns:
    """Expand input glob patterns to unique files and folders."""

    def __init__(self, patterns: Sequence[Path]) -> None:
        self.patterns = patterns

    def expand(self) -> tuple[Path, ...]:
        """Expand input glob patterns and return unique files and folders."""
        inputs: list[Path] = []
        seen: set[Path] = set()
        for pattern in self.patterns:
            # expanduser() resolves ~ via HOME on POSIX and USERPROFILE on Windows.
            expanded = str(pattern.expanduser())
            candidates = [expanded]
            if os.name != "nt" and "\\ " in expanded:
                # Accept paths copied from POSIX shells with escaped spaces.
                candidates.append(expanded.replace("\\ ", " "))
            matches: list[Path] = []
            for candidate in candidates:
                found = sorted(
                    Path(match)
                    for match in glob.glob(candidate, recursive=True)
                )
                matches = [
                    match
                    for match in found
                    if match.is_file() or match.is_dir()
                ]
                if matches:
                    break
            if not matches:
                raise click.BadParameter(
                    f"no input files or folders match {pattern}",
                    param_hint="'INPUTS...'",
                )
            for path in matches:
                resolved = path.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    inputs.append(path)
        return tuple(inputs)


class ConfigSource:
    """Explicit or discovered ``mgproject.toml`` configuration source."""

    def __init__(self, config_path: Path | None) -> None:
        self.config_path = config_path

    def path(self, *, required: bool) -> Path | None:
        """Return the explicit or discovered configuration file path."""
        if self.config_path is not None:
            return self.config_path
        path = discover_config()
        if path is None and required:
            raise click.ClickException(
                f"configuration file not found in {Path.cwd()}; "
                "run 'microgallery init' first"
            )
        return path

    def load(
        self, loader: Callable[[Path], ConfigT], *, required: bool
    ) -> ConfigT | None:
        """Load configuration with the given section loader."""
        path = self.path(required=required)
        if path is None:
            return None
        try:
            return loader(path)
        except ConfigError as exc:
            raise click.ClickException(str(exc)) from exc

    def ingest(self) -> IngestConfig | None:
        """Load only the ``[ingest]`` section when configured."""
        return self.load(ProjectConfig.load_ingest, required=False)

    def index(self) -> IndexConfig | None:
        """Load only the ``[index]`` section when configured."""
        return self.load(ProjectConfig.load_index, required=False)

    def project(self) -> ProjectConfig:
        """Load and validate the complete project configuration."""
        project = self.load(ProjectConfig.load, required=True)
        assert project is not None
        return project

class IngestOperation:
    """Run an ingest configuration and report its results."""

    def __init__(self, config: IngestConfig) -> None:
        self.config = config
        self.expanded_inputs: tuple[Path, ...] = ()
        self.plan: IngestPlan | None = None

    def execute(self) -> IngestReport:
        """Ingest configured inputs, report results, and fail on errors."""
        started_at = datetime.now(timezone.utc)
        started = time.monotonic()
        report = self.ingest()
        duration = time.monotonic() - started
        if not report.dry_run:
            self.record_stats(report, started_at, duration)
        self.report(report)
        if not report.dry_run:
            try:
                summary = IngestSummary.from_folder(self.config.output_dir)
            except StatsError as exc:
                logger.warning("Cannot read ingest statistics: %s", exc)
            else:
                if summary is not None:
                    click.echo(summary.render())
        return report

    def ingest(self) -> IngestReport:
        """Run an ingest operation for a resolved configuration."""
        if not self.config.archives:
            raise click.UsageError(
                "Missing argument 'INPUTS...' and no [ingest].archives "
                "configured"
            )
        try:
            expanded = InputPatterns(self.config.archives).expand()
            self.expanded_inputs = expanded
            store = StatsStore.for_output(self.config.output_dir)
            ingestor = ArchiveIngestor(
                self.config.output_dir,
                quality=self.config.quality,
                lossless=self.config.lossless,
                compression=self.config.compression,
                resize=self.config.resize,
                overwrite=self.config.overwrite,
                needs_backfill=store.needs_file_record,
            )
            if self.config.dry_run:
                return ingestor.ingest(expanded, dry_run=True)
            plan = ArchiveSweeper(
                expanded, output_dir=self.config.output_dir
            ).sweep()
            self.plan = plan
            with tqdm(
                total=plan.item_count,
                desc="Ingesting images",
                unit="image",
                file=sys.stderr,
                disable=plan.item_count == 0,
            ) as progress:
                return ingestor.ingest(
                    expanded,
                    progress=progress.update,
                    item_count=plan.item_count,
                )
        except (IngestError, OSError) as exc:
            raise click.ClickException(str(exc)) from exc

    def record_stats(
        self,
        report: IngestReport,
        started_at: datetime,
        duration: float,
    ) -> None:
        """Store metadata for this ingest operation as a unique sidecar file."""
        store = StatsStore.for_output(self.config.output_dir)
        try:
            input_size = sum(
                input_size_bytes(
                    path, excluded_dirs=(self.config.output_dir,)
                )
                for path in self.expanded_inputs
            )
            output_size, output_items = self.output_totals()
            input_items = (
                self.plan.item_count
                if self.plan is not None
                else len(report.converted)
                + len(report.skipped)
                + len(report.failures)
            )
            stats = IngestStats(
                timestamp=started_at.isoformat(timespec="seconds"),
                duration_seconds=round(duration, 3),
                input_size_bytes=input_size,
                input_archives=len(self.expanded_inputs),
                processed_archives=report.archive_count,
                input_items=input_items,
                converted=len(report.converted),
                skipped=len(report.skipped),
                failed=len(report.failures),
                output_size_bytes=output_size,
                output_items=output_items,
                resize=(
                    self.config.resize.to_expression()
                    if self.config.resize is not None
                    else None
                ),
                quality=self.config.quality,
                lossless=self.config.lossless,
                compression=self.config.compression,
                overwrite=self.config.overwrite,
            )
            store.write(stats)
            for artifact in report.artifacts:
                store.write_file_record(artifact, stats)
        except StatsWriteError as exc:
            logger.warning(
                "Cannot write ingest statistics to %s: %s; skipping.",
                store.directory,
                exc,
            )
        except (OSError, StatsError) as exc:
            raise click.ClickException(str(exc)) from exc

    def output_totals(self) -> tuple[int, int]:
        """Return total size and count of WebP files in the output folder."""
        if not self.config.output_dir.is_dir():
            return 0, 0
        size = 0
        count = 0
        for path in self.config.output_dir.iterdir():
            if path.is_file() and path.suffix.lower() == ".webp":
                size += path.stat().st_size
                count += 1
        return size, count

    def report(self, report: IngestReport) -> None:
        """Display ingest results and fail when conversions failed."""
        if report.dry_run:
            click.echo(
                f"Dry run: would process {report.planned} image(s) from "
                f"{report.archive_count} archive(s)."
            )
            if report.planned == 0 and not report.failures:
                click.echo("No supported images found.")
            if report.failures:
                raise click.ClickException(
                    f"Failed to convert {len(report.failures)} image(s)."
                )
            return
        click.echo(
            f"Converted {len(report.converted)} image(s) to "
            f"{self.config.output_dir}."
        )
        if report.skipped:
            click.echo(f"Skipped {len(report.skipped)} existing image(s).")
        if not report.converted and not report.skipped and not report.failures:
            click.echo("No supported images found.")
        if report.failures:
            raise click.ClickException(
                f"Failed to convert {len(report.failures)} image(s)."
            )


class IndexOperation:
    """Build an HTML gallery from a resolved index configuration."""

    def __init__(self, config: IndexConfig) -> None:
        self.config = config

    def execute(self) -> Path:
        """Build the gallery, print its location, and return its path."""
        if self.config.folder is None:
            raise click.UsageError(
                "Missing argument 'FOLDER' and no [index].folder configured"
            )
        settings = self.config.gallery_settings()
        if settings.extra_html is None:
            report_html = self.report_html(self.config.folder)
            if report_html is not None:
                settings = replace(settings, extra_html=report_html)
        try:
            target = build_gallery(self.config.folder, settings)
        except (GalleryBuildError, OSError) as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(f"Created gallery at {target}.")
        return target

    def report_html(self, folder: Path) -> str | None:
        """Render an ingest metadata report for the gallery Info dialog."""
        try:
            summary = IngestSummary.from_folder(folder)
        except StatsError as exc:
            logger.warning("Cannot read ingest statistics: %s", exc)
            return None
        return summary.render_html() if summary is not None else None


@click.group()
@click.version_option(__version__, prog_name="microgallery")
def cli() -> None:
    """Create a compact WebP photo gallery."""
    configure_logging()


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
    "inputs",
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
    "--dry-run/--no-dry-run",
    default=None,
    help="Sweep inputs and report what would be processed without converting.",
)
@click.option(
    "--config",
    "config_path",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help=f"Project configuration file [default: ./{CONFIG_FILENAME} if present].",
)
def ingest(
    inputs: tuple[Path, ...],
    output_dir: Path | None,
    quality: int | None,
    lossless: bool | None,
    compression: int | None,
    resize_expression: str | None,
    overwrite: bool | None,
    dry_run: bool | None,
    config_path: Path | None,
) -> None:
    """Extract images from folders and archives and convert them to WebP."""
    configured = ConfigSource(config_path).ingest()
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
        archives=inputs or defaults.archives,
        output_dir=output_dir if output_dir is not None else defaults.output_dir,
        quality=quality if quality is not None else defaults.quality,
        lossless=lossless if lossless is not None else defaults.lossless,
        compression=(
            compression if compression is not None else defaults.compression
        ),
        resize=resize,
        overwrite=overwrite if overwrite is not None else defaults.overwrite,
        dry_run=dry_run if dry_run is not None else defaults.dry_run,
    )
    IngestOperation(config).execute()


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
    "--extra-html",
    help="HTML content displayed in the gallery Info dialog. Defaults to an "
    "ingest statistics report when metadata exists.",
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
    extra_html: str | None,
    config_path: Path | None,
) -> None:
    """Generate an index.html photo gallery for a folder of images."""
    configured = ConfigSource(config_path).index()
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
        extra_html=(
            extra_html if extra_html is not None else defaults.extra_html
        ),
    )
    IndexOperation(config).execute()


@cli.command()
@click.option(
    "--config",
    "config_path",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help=f"Project configuration file [default: ./{CONFIG_FILENAME}].",
)
def process(config_path: Path | None) -> None:
    """Ingest images and generate the gallery using mgproject.toml."""
    project = ConfigSource(config_path).project()
    if not project.ingest.archives:
        raise click.ClickException(
            "[ingest].archives must configure at least one input"
        )
    IngestOperation(project.ingest).execute()
    if project.ingest.dry_run:
        click.echo("Dry run: skipping gallery generation.")
        return
    # Default the gallery folder to the ingest output when omitted.
    index_config = project.index
    if index_config.folder is None:
        index_config = replace(index_config, folder=project.ingest.output_dir)
    IndexOperation(index_config).execute()


def main() -> None:
    """Run the microgallery command-line interface."""
    cli()


if __name__ == "__main__":
    main()
