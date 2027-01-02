"""Ingest statistics persisted as per-operation TOML files."""

from __future__ import annotations

import os
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib  # type: ignore[no-redef]

import tomli_w

class StatsError(Exception):
    """Raised when ingest statistics cannot be read or written."""


class StatsWriteError(StatsError):
    """Raised when a statistics file cannot be written."""


@dataclass(frozen=True)
class IngestStats:
    """Metadata captured for one ingest operation."""

    timestamp: str
    duration_seconds: float
    input_size_bytes: int
    input_archives: int
    processed_archives: int
    input_items: int
    converted: int
    skipped: int
    failed: int
    output_size_bytes: int
    output_items: int
    resize: str | None = None
    quality: int = 85
    lossless: bool = False
    compression: int = 4
    overwrite: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Return the TOML-compatible record representation."""
        record: dict[str, Any] = {
            "timestamp": self.timestamp,
            "duration_seconds": self.duration_seconds,
            "input_size_bytes": self.input_size_bytes,
            "input_archives": self.input_archives,
            "processed_archives": self.processed_archives,
            "input_items": self.input_items,
            "converted": self.converted,
            "skipped": self.skipped,
            "failed": self.failed,
            "output_size_bytes": self.output_size_bytes,
            "output_items": self.output_items,
            "quality": self.quality,
            "lossless": self.lossless,
            "compression": self.compression,
            "overwrite": self.overwrite,
        }
        if self.resize is not None:
            record["resize"] = self.resize
        return record


class StatsStore:
    """Write one unique TOML metadata file per ingest operation."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    @classmethod
    def for_output(cls, output_dir: Path) -> StatsStore:
        """Return the metadata store next to an output folder."""
        resolved = output_dir.resolve()
        directory = resolved.parent / f".{resolved.name}.mgingest"
        return cls(directory)

    def write(self, stats: IngestStats) -> Path:
        """Write a unique statistics file atomically and return its path."""
        stamp = "".join(ch for ch in stats.timestamp if ch.isalnum())
        filename = f"ingest-{stamp}-{uuid.uuid4().hex}.toml"
        document = {
            "version": 1,
            "ingest": [stats.to_dict()],
        }
        try:
            content = tomli_w.dumps(document)
        except Exception as exc:
            raise StatsError(
                f"cannot serialize statistics for {self.directory}: {exc}"
            ) from exc
        return self.write_atomic(filename, content)

    def write_atomic(self, filename: str, content: str) -> Path:
        """Write text through a temporary file and atomically create target."""
        temporary: Path | None = None
        target = self.directory / filename
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(
                prefix=f".{filename}.",
                suffix=".tmp",
                dir=self.directory,
            )
            temporary = Path(name)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
            os.replace(temporary, target)
            return target
        except OSError as exc:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            raise StatsWriteError(
                f"cannot write statistics file {target}: {exc}"
            ) from exc

    def read_records(self) -> list[dict[str, Any]]:
        """Read all ingest records from the metadata directory."""
        if not self.directory.is_dir():
            return []
        records: list[dict[str, Any]] = []
        for path in sorted(self.directory.glob("*.toml")):
            try:
                document = tomllib.loads(path.read_text(encoding="utf-8"))
            except OSError as exc:
                raise StatsError(
                    f"cannot read statistics file {path}: {exc}"
                ) from exc
            except tomllib.TOMLDecodeError as exc:
                raise StatsError(
                    f"invalid TOML in statistics file {path}: {exc}"
                ) from exc
            if not isinstance(document, dict):
                raise StatsError(
                    f"statistics file {path} must contain a TOML table"
                )
            entries = document.get("ingest", [])
            if not isinstance(entries, list):
                raise StatsError(
                    f"[ingest] in {path} must be an array of tables"
                )
            records.extend(entries)
        return records
