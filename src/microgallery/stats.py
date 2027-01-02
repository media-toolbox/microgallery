"""Ingest statistics persisted in ``mgingest.toml``."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib  # type: ignore[no-redef]

import tomli_w

STATS_FILENAME = "mgingest.toml"


class StatsError(Exception):
    """Raised when ingest statistics cannot be read or written."""


class StatsWriteError(StatsError):
    """Raised when the statistics file cannot be written."""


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


class StatsFile:
    """Append ingest operation metadata to an ``mgingest.toml`` file."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def is_writable(self) -> bool:
        """Return whether the statistics directory can accept a new file."""
        directory = self.path.parent
        if not directory.is_dir() or not os.access(directory, os.W_OK):
            return False
        probe: Path | None = None
        try:
            fd, name = tempfile.mkstemp(
                prefix=f".{self.path.name}.",
                suffix=".check",
                dir=directory,
            )
            os.close(fd)
            probe = Path(name)
            return True
        except OSError:
            return False
        finally:
            if probe is not None:
                probe.unlink(missing_ok=True)

    def append(self, stats: IngestStats) -> None:
        """Append one ingest operation record to the statistics file."""
        document = self.read()
        records = document.get("ingest", [])
        if not isinstance(records, list):
            raise StatsError(
                f"[ingest] in {self.path} must be an array of tables"
            )
        records.append(stats.to_dict())
        document["ingest"] = records
        if "version" not in document:
            document = {"version": 1, **document}
        try:
            content = tomli_w.dumps(document)
        except Exception as exc:
            raise StatsError(
                f"cannot serialize statistics for {self.path}: {exc}"
            ) from exc
        self.write_atomic(content)

    def read(self) -> dict[str, Any]:
        """Read the existing statistics document."""
        if not self.path.exists():
            return {}
        try:
            document = tomllib.loads(self.path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise StatsError(
                f"cannot read statistics file {self.path}: {exc}"
            ) from exc
        except tomllib.TOMLDecodeError as exc:
            raise StatsError(
                f"invalid TOML in statistics file {self.path}: {exc}"
            ) from exc
        if not isinstance(document, dict):
            raise StatsError(
                f"statistics file {self.path} must contain a TOML table"
            )
        return document

    def write_atomic(self, content: str) -> None:
        """Write text through a temporary file and atomically replace target."""
        temporary: Path | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                dir=self.path.parent,
            )
            temporary = Path(name)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
            os.replace(temporary, self.path)
        except OSError as exc:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            raise StatsWriteError(
                f"cannot write statistics file {self.path}: {exc}"
            ) from exc
