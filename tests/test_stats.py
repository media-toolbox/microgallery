"""Tests for ingest statistics recorded in mgingest.toml."""

import io
import zipfile
from pathlib import Path

import pytest
from click.testing import CliRunner
from PIL import Image

from microgallery.cli import cli
from microgallery.stats import STATS_FILENAME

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


def read_stats(path: Path) -> list[dict[str, object]]:
    """Read ingest records from a statistics file."""
    document = tomllib.loads(path.read_text(encoding="utf-8"))
    return document["ingest"]


def test_ingest_records_statistics(tmp_path: Path) -> None:
    """Each ingest appends a record with input and output metadata."""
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
    stats_path = tmp_path / STATS_FILENAME
    assert stats_path.is_file()
    document = tomllib.loads(stats_path.read_text(encoding="utf-8"))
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
        path.stat().st_size for path in output.iterdir()
    )
    assert record["duration_seconds"] >= 0
    assert record["resize"] == "50%"
    assert record["quality"] == 70
    assert record["lossless"] is True
    assert record["compression"] == 6
    assert record["overwrite"] is True


def test_ingest_appends_statistics_records(tmp_path: Path) -> None:
    """Subsequent ingest runs append records and report total output size."""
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

    records = read_stats(tmp_path / STATS_FILENAME)
    assert len(records) == 2
    assert records[0]["input_archives"] == 1
    assert records[0]["output_items"] == 1
    assert records[1]["input_items"] == 1
    assert records[1]["output_items"] == 2
    assert records[1]["output_size_bytes"] == sum(
        path.stat().st_size for path in output.iterdir()
    )


def test_process_records_statistics_in_working_directory(
    tmp_path: Path,
) -> None:
    """process writes mgingest.toml in the current working directory."""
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
    assert (tmp_path / STATS_FILENAME).is_file()
    assert not (project / STATS_FILENAME).exists()
    assert (project / "webp" / "index.html").is_file()


def test_dry_run_does_not_write_statistics(tmp_path: Path) -> None:
    """Dry runs do not create or update mgingest.toml."""
    archive = make_archive(tmp_path / "pics.zip", {"photo.jpg": make_image()})

    result = CliRunner().invoke(
        cli,
        ["ingest", "--dry-run", "-o", str(tmp_path / "webp"), str(archive)],
    )

    assert result.exit_code == 0, result.output
    assert not (tmp_path / STATS_FILENAME).exists()


def test_ingest_reports_invalid_statistics_file(tmp_path: Path) -> None:
    """A corrupt existing statistics file produces a clear error."""
    archive = make_archive(tmp_path / "pics.zip", {"photo.jpg": make_image()})
    (tmp_path / STATS_FILENAME).write_text("not = [valid toml", encoding="utf-8")

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(tmp_path / "webp"), str(archive)]
    )

    assert result.exit_code != 0
    assert "invalid TOML in statistics file" in result.output


def test_ingest_skips_statistics_when_cwd_not_writable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unwritable working directory logs a warning and skips statistics."""
    archive = make_archive(tmp_path / "pics.zip", {"photo.jpg": make_image()})
    output = tmp_path / "webp"
    monkeypatch.setattr(
        "microgallery.stats.StatsFile.is_writable", lambda self: False
    )

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert "is not writable; skipping ingest statistics." in result.output
    assert not (tmp_path / STATS_FILENAME).exists()
    assert (output / "pics-photo.webp").is_file()
