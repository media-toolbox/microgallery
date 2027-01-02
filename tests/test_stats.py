"""Tests for per-operation ingest statistics metadata."""

import io
import zipfile
from pathlib import Path

import pytest
from click.testing import CliRunner
from PIL import Image

from microgallery.cli import cli
from microgallery.stats import (
    IngestStats,
    StatsStore,
    StatsWriteError,
)

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib  # type: ignore[no-redef]


def make_image(color: tuple[int, int, int] = (120, 80, 40)) -> bytes:
    """Create a small JPEG in memory."""
    image = Image.new("RGB", (8, 6), color=color)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


def make_archive(path: Path, members: dict[str, bytes]) -> Path:
    """Write a ZIP archive with the given members."""
    with zipfile.ZipFile(path, "w") as bundle:
        for name, data in members.items():
            bundle.writestr(name, data)
    return path


def stats_directory(output: Path) -> Path:
    """Return the sidecar metadata directory for an output folder."""
    return output.parent / f".{output.name}.mgingest"


def read_stats(output: Path) -> list[dict[str, object]]:
    """Read all ingest records from an output folder's metadata directory."""
    return StatsStore(stats_directory(output)).read_records()


def test_ingest_records_statistics(tmp_path: Path) -> None:
    """Each ingest writes a metadata file with input and output metadata."""
    archive = make_archive(
        tmp_path / "pics.zip",
        {"first.jpg": make_image(), "second.jpg": make_image()},
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli,
        [
            "ingest",
            "--resize",
            "50%",
            "--lossless",
            "--quality",
            "70",
            "--compression",
            "6",
            "--overwrite",
            "-o",
            str(output),
            str(archive),
        ],
    )

    assert result.exit_code == 0, result.output
    stats_dir = stats_directory(output)
    files = list(stats_dir.glob("*.toml"))
    assert len(files) == 1
    document = tomllib.loads(files[0].read_text(encoding="utf-8"))
    assert document["version"] == 1
    records = document["ingest"]
    assert len(records) == 1
    record = records[0]
    assert record["input_size_bytes"] == archive.stat().st_size
    assert record["input_archives"] == 1
    assert record["processed_archives"] == 1
    assert record["input_items"] == 2
    assert record["converted"] == 2
    assert record["skipped"] == 0
    assert record["failed"] == 0
    assert record["output_items"] == 2
    assert record["output_size_bytes"] == sum(
        path.stat().st_size
        for path in output.iterdir()
        if path.is_file()
    )
    assert record["duration_seconds"] >= 0
    assert record["resize"] == "50%"
    assert record["quality"] == 70
    assert record["lossless"] is True
    assert record["compression"] == 6
    assert record["overwrite"] is True


def test_ingest_writes_separate_files_per_operation(tmp_path: Path) -> None:
    """Subsequent runs create separate metadata files without collisions."""
    first = make_archive(tmp_path / "first.zip", {"a.jpg": make_image()})
    second = make_archive(
        tmp_path / "second.zip", {"b.jpg": make_image((10, 20, 30))}
    )
    output = tmp_path / "webp"

    for archive in (first, second):
        result = CliRunner().invoke(
            cli, ["ingest", "-o", str(output), str(archive)]
        )
        assert result.exit_code == 0, result.output

    files = list(stats_directory(output).glob("*.toml"))
    assert len(files) == 2
    records = sorted(
        read_stats(output), key=lambda item: int(item["output_items"])
    )
    assert records[0]["input_archives"] == 1
    assert records[0]["output_items"] == 1
    assert records[1]["input_items"] == 1
    assert records[1]["output_items"] == 2
    assert records[1]["output_size_bytes"] == sum(
        path.stat().st_size
        for path in output.iterdir()
        if path.is_file()
    )


def test_process_records_statistics_with_output(tmp_path: Path) -> None:
    """process writes metadata inside the generated output folder."""
    project = tmp_path / "project"
    project.mkdir()
    make_archive(project / "pics.zip", {"photo.jpg": make_image()})
    config = project / "mgproject.toml"
    config.write_text(
        """
[ingest]
archives = ["pics.zip"]
output = "webp"

[index]
folder = "webp"
""",
        encoding="utf-8",
    )

    result = CliRunner().invoke(cli, ["process", "--config", str(config)])

    assert result.exit_code == 0, result.output
    assert stats_directory(project / "webp").is_dir()
    assert not (tmp_path / "mgingest.toml").exists()
    assert (project / "webp" / "index.html").is_file()


def test_dry_run_does_not_write_statistics(tmp_path: Path) -> None:
    """Dry runs do not create metadata files."""
    archive = make_archive(tmp_path / "pics.zip", {"photo.jpg": make_image()})
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "--dry-run", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert not stats_directory(output).exists()


def test_stats_store_unique_filenames(tmp_path: Path) -> None:
    """Writing identical metadata twice produces distinct files."""
    stats = IngestStats(
        timestamp="2027-01-02T10:00:00+00:00",
        duration_seconds=1.0,
        input_size_bytes=10,
        input_archives=1,
        processed_archives=1,
        input_items=1,
        converted=1,
        skipped=0,
        failed=0,
        output_size_bytes=20,
        output_items=1,
    )
    store = StatsStore(stats_directory(tmp_path / "webp"))

    first = store.write(stats)
    second = store.write(stats)

    assert first != second
    assert first.is_file() and second.is_file()
    assert len(store.read_records()) == 2


def test_ingest_warns_when_statistics_cannot_be_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Metadata write failures log a warning and do not fail ingest."""
    archive = make_archive(tmp_path / "pics.zip", {"photo.jpg": make_image()})
    output = tmp_path / "webp"

    def fail_write(self: StatsStore, stats: IngestStats) -> Path:
        raise StatsWriteError("disk full")

    monkeypatch.setattr(StatsStore, "write", fail_write)

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert "Cannot write ingest statistics" in result.output
    assert (output / "pics-photo.webp").is_file()
    assert not stats_directory(output).exists()
