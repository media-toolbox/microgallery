"""Human-readable ingest summaries for the gallery index command."""

from __future__ import annotations

import html
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tabulate import tabulate

from .stats import StatsStore


def format_size(value: float) -> str:
    """Format a byte count with binary units."""
    if value < 1024:
        return f"{int(round(value))} B"
    size = float(value)
    for unit in ("KiB", "MiB", "GiB", "TiB", "PiB"):
        size /= 1024
        if size < 1024 or unit == "PiB":
            return f"{size:.1f} {unit}"
    return f"{int(round(value))} B"


def format_average_size(size: int, count: int) -> str:
    """Format an average byte size prefixed with a tilde."""
    if count <= 0:
        return "~0 B"
    return f"~{format_size(size / count)}"


def format_duration(seconds: float) -> str:
    """Format a duration in human-readable units."""
    seconds = max(0.0, float(seconds))
    if seconds < 1:
        return f"{seconds * 1000:.1f} ms"
    if seconds < 60:
        return f"{seconds:.1f} s"
    minutes, remainder = divmod(seconds, 60)
    if minutes < 60:
        return f"{int(minutes)}m {remainder:.1f}s"
    hours, minutes = divmod(minutes, 60)
    return f"{int(hours)}h {int(minutes)}m"


def format_average_duration(seconds: float, count: int) -> str:
    """Format average processing duration per processed item."""
    if count <= 0:
        return "~0.0 ms per processed item"
    return f"~{format_duration(seconds / count)} per processed item"


def format_timestamp(value: str) -> str:
    """Format an ISO timestamp in human-readable UTC form."""
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def format_parameters(record: dict[str, Any]) -> str | None:
    """Render conversion parameters from an operation or manifest record."""
    if "quality" not in record:
        return None
    parts: list[str] = []
    resize = record.get("resize")
    if isinstance(resize, str) and resize:
        parts.extend(["--resize", resize])
    lossless = bool(record.get("lossless", False))
    parts.append("--lossless" if lossless else "--lossy")
    quality = record.get("quality", 85)
    compression = record.get("compression", 4)
    parts.extend(
        [
            "--quality",
            str(quality),
            "--compression",
            str(compression),
        ]
    )
    return " ".join(parts)


@dataclass(frozen=True)
class IngestSummary:
    """Aggregated report shown after gallery generation."""

    input_archives: int
    input_size_bytes: int
    input_items: int
    converted: int
    skipped: int
    failed: int
    output_size_bytes: int
    output_items: int
    parameters: str | None = None
    timestamp: str | None = None
    duration_seconds: float | None = None

    @classmethod
    def from_folder(cls, folder: Path) -> IngestSummary | None:
        """Read coherent metadata and existing output files for a gallery."""
        store = StatsStore.for_output(folder)
        operations = store.read_records()
        manifests = store.read_manifest(folder)
        if not operations and not manifests:
            return None
        output_files = [
            path
            for path in folder.iterdir()
            if path.is_file() and path.suffix.lower() == ".webp"
        ]
        output_size = sum(path.stat().st_size for path in output_files)
        output_items = len(output_files)
        operation = (
            max(operations, key=lambda item: str(item.get("timestamp", "")))
            if operations
            else {}
        )
        parameters = format_parameters(operation)
        if parameters is None:
            for manifest in manifests:
                parameters = format_parameters(manifest)
                if parameters is not None:
                    break
        timestamp: str | None = None
        duration_seconds: float | None = None
        if operation:
            input_size = int(operation.get("input_size_bytes", 0))
            input_archives = int(operation.get("input_archives", 0))
            input_items = int(operation.get("input_items", 0))
            converted = int(operation.get("converted", 0))
            skipped = int(operation.get("skipped", 0))
            failed = int(operation.get("failed", 0))
            raw_timestamp = operation.get("timestamp")
            if isinstance(raw_timestamp, str):
                timestamp = raw_timestamp
            raw_duration = operation.get("duration_seconds")
            if isinstance(raw_duration, (int, float)):
                duration_seconds = float(raw_duration)
        else:
            input_size = sum(
                int(item.get("input_size_bytes", 0)) for item in manifests
            )
            sources = {
                str(item.get("source", "")).rsplit(":", 1)[0]
                for item in manifests
                if item.get("source")
            }
            input_archives = len(sources)
            input_items = len(manifests)
            converted = len(manifests)
            skipped = 0
            failed = 0
        return cls(
            input_archives=input_archives,
            input_size_bytes=input_size,
            input_items=input_items,
            converted=converted,
            skipped=skipped,
            failed=failed,
            output_size_bytes=output_size,
            output_items=output_items,
            parameters=parameters,
            timestamp=timestamp,
            duration_seconds=duration_seconds,
        )

    @property
    def processed_items(self) -> int:
        """Return the number of items processed during ingest."""
        return max(0, self.converted + self.failed)

    def processed_sentence(self) -> str:
        """Return the leading summary of processed inputs and outcomes."""
        return (
            f"Processed {format_size(self.input_size_bytes)} in "
            f"{self.input_archives} archive(s): {self.converted} images "
            f"converted, {self.skipped} skipped, {self.failed} failed."
        )

    def result_sentence(self) -> str:
        """Return the summary of current gallery output files."""
        return (
            f"The result is {format_size(self.output_size_bytes)} in "
            f"{self.output_items} WebP files with an average file size of "
            f"{format_average_size(self.output_size_bytes, self.output_items)}."
        )

    def timing_sentence(self) -> str | None:
        """Return processing start and duration details when available."""
        processed_items = self.processed_items
        if processed_items <= 0:
            return None
        timing: list[str] = []
        if self.timestamp is not None:
            timing.append(
                f"Processing started at {format_timestamp(self.timestamp)}"
            )
        if self.duration_seconds is not None:
            duration = format_duration(self.duration_seconds)
            average = format_average_duration(
                self.duration_seconds, processed_items
            )
            if timing:
                timing.append(f"and took {duration} ({average}).")
            else:
                timing.append(f"Processing took {duration} ({average}).")
        return " ".join(timing) if timing else None

    def table_rows(self) -> list[list[str]]:
        """Return input and output detail rows for the summary table."""
        rows = [
            [
                "Count",
                (
                    f"{self.input_archives} archive(s), "
                    f"{self.input_items} image(s)"
                ),
                f"{self.output_items} WebP file(s)",
            ],
            [
                "Total size",
                format_size(self.input_size_bytes),
                format_size(self.output_size_bytes),
            ],
            [
                "Average size",
                format_average_size(self.input_size_bytes, self.input_items),
                format_average_size(self.output_size_bytes, self.output_items),
            ],
        ]
        if self.duration_seconds is not None and self.processed_items > 0:
            rows.append(
                [
                    "Processing time",
                    f"{format_duration(self.duration_seconds)} total",
                    format_average_duration(
                        self.duration_seconds, self.processed_items
                    ),
                ]
            )
        return rows

    def render(self) -> str:
        """Render the humanized report and input/output detail table."""
        lines = [self.processed_sentence(), self.result_sentence()]
        if self.parameters is not None:
            lines.append(
                f"The shrinking parameters were `{self.parameters}`."
            )
        timing = self.timing_sentence()
        if timing:
            lines.append(timing)
        table = tabulate(
            self.table_rows(),
            headers=("Metric", "Input", "Output"),
            tablefmt="simple",
        )
        lines.extend(["", table, "", "Enjoy your gallery."])
        return "\n".join(lines)

    def render_html(self) -> str:
        """Render the report as HTML for the gallery information dialog."""
        parts = [
            f"<p>{html.escape(self.processed_sentence())}</p>",
            f"<p>{html.escape(self.result_sentence())}</p>",
        ]
        if self.parameters is not None:
            parameters = html.escape(self.parameters)
            parts.append(
                "<p>The shrinking parameters were "
                f"<code>{parameters}</code>.</p>"
            )
        timing = self.timing_sentence()
        if timing:
            parts.append(f"<p>{html.escape(timing)}</p>")
        header_cells = "".join(
            f"<th>{html.escape(label)}</th>"
            for label in ("Metric", "Input", "Output")
        )
        rows = [
            (
                "<tr>"
                f'<th scope="row">{html.escape(label)}</th>'
                f"<td>{html.escape(input_value)}</td>"
                f"<td>{html.escape(output_value)}</td>"
                "</tr>"
            )
            for label, input_value, output_value in self.table_rows()
        ]
        parts.append(
            '<table class="mg-report-table">'
            f"<thead><tr>{header_cells}</tr></thead>"
            f"<tbody>{''.join(rows)}</tbody>"
            "</table>"
        )
        parts.append("<p>Enjoy your gallery.</p>")
        return "\n".join(parts)
