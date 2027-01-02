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

from .ingest import IngestArtifact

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
    """Store operation history and per-output-file provenance metadata."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.operations_directory = directory / "operations"
        self.files_directory = directory / "files"

    @classmethod
    def for_output(cls, output_dir: Path) -> StatsStore:
        """Return the metadata store next to an output folder."""
        return cls(output_dir.resolve() / ".mgingest")

    def write(self, stats: IngestStats) -> Path:
        """Write a unique operation record atomically and return its path."""
        stamp = "".join(ch for ch in stats.timestamp if ch.isalnum())
        filename = f"ingest-{stamp}-{uuid.uuid4().hex}.toml"
        document = {
            "version": 1,
            "ingest": [stats.to_dict()],
        }
        content = self.serialize(document)
        return self.write_atomic(
            self.operations_directory / filename, content
        )

    def has_file_record(self, target: Path) -> bool:
        """Return whether a manifest already exists for an output image."""
        return (self.files_directory / f"{target.name}.toml").is_file()

    def needs_file_record(self, target: Path) -> bool:
        """Return whether a manifest is missing for an output image."""
        return not self.has_file_record(target)

    def write_file_record(
        self, artifact: IngestArtifact, stats: IngestStats
    ) -> Path:
        """Atomically write/replace provenance for one output image."""
        record: dict[str, Any] = {
            "name": artifact.target.name,
            "source": artifact.source,
            "input_size_bytes": artifact.input_size_bytes,
            "output_size_bytes": artifact.output_size_bytes,
            "backend": (
                artifact.backend
                or ("unknown" if artifact.backfilled else "")
            ),
        }
        if artifact.backfilled:
            record["backfilled"] = True
        else:
            record["timestamp"] = stats.timestamp
            record.update(
                {
                    "quality": stats.quality,
                    "lossless": stats.lossless,
                    "compression": stats.compression,
                    "overwrite": stats.overwrite,
                }
            )
            if stats.resize is not None:
                record["resize"] = stats.resize
        document = {
            "version": 1,
            "file": record,
        }
        content = self.serialize(document)
        target = self.files_directory / f"{artifact.target.name}.toml"
        return self.write_atomic(target, content)

    def serialize(self, document: dict[str, Any]) -> str:
        """Serialize a metadata document to TOML."""
        try:
            return tomli_w.dumps(document)
        except Exception as exc:
            raise StatsError(
                f"cannot serialize statistics for {self.directory}: {exc}"
            ) from exc

    def write_atomic(self, target: Path, content: str) -> Path:
        """Write text through a temporary file and atomically create target."""
        temporary: Path | None = None
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(
                prefix=f".{target.name}.",
                suffix=".tmp",
                dir=target.parent,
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
        """Read all operation records from the metadata directory."""
        if not self.operations_directory.is_dir():
            return []
        records: list[dict[str, Any]] = []
        for path in sorted(self.operations_directory.glob("*.toml")):
            document = self.read_document(path)
            entries = document.get("ingest", [])
            if not isinstance(entries, list):
                raise StatsError(
                    f"[ingest] in {path} must be an array of tables"
                )
            records.extend(entries)
        return records

    def read_manifest(
        self, output_dir: Path | None = None
    ) -> list[dict[str, Any]]:
        """Read per-output-file records, optionally filtering existing files."""
        if not self.files_directory.is_dir():
            return []
        records: list[dict[str, Any]] = []
        for path in sorted(self.files_directory.glob("*.toml")):
            document = self.read_document(path)
            record = document.get("file")
            if not isinstance(record, dict):
                raise StatsError(f"[file] in {path} must be a TOML table")
            if output_dir is not None:
                name = record.get("name")
                if not isinstance(name, str):
                    raise StatsError(f"[file].name in {path} must be a string")
                if not (output_dir / name).is_file():
                    continue
            records.append(record)
        return records

    def read_document(self, path: Path) -> dict[str, Any]:
        """Read one metadata document."""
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
        return document
