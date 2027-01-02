"""Human-readable ingest summaries for the gallery index command."""

from __future__ import annotations

from dataclasses import dataclass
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
        if operation:
            input_size = int(operation.get("input_size_bytes", 0))
            input_archives = int(operation.get("input_archives", 0))
            input_items = int(operation.get("input_items", 0))
            converted = int(operation.get("converted", 0))
            skipped = int(operation.get("skipped", 0))
            failed = int(operation.get("failed", 0))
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
        )

    def render(self) -> str:
        """Render the humanized report and input/output detail table."""
        lines = [
            (
                f"Processed {format_size(self.input_size_bytes)} in "
                f"{self.input_archives} archive(s): {self.converted} images "
                f"converted, {self.skipped} skipped, {self.failed} failed."
            ),
            (
                f"The result is {format_size(self.output_size_bytes)} in "
                f"{self.output_items} WebP files with an average file size of "
                f"{format_average_size(self.output_size_bytes, self.output_items)}."
            ),
        ]
        if self.parameters is not None:
            lines.append(
                f"The shrinking parameters were `{self.parameters}`."
            )
        table = tabulate(
            [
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
                    format_average_size(
                        self.input_size_bytes, self.input_items
                    ),
                    format_average_size(
                        self.output_size_bytes, self.output_items
                    ),
                ],
            ],
            headers=("Metric", "Input", "Output"),
            tablefmt="simple",
        )
        lines.extend(["", table, "", "Enjoy your gallery."])
        return "\n".join(lines)
