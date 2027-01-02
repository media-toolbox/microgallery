"""Tests for per-operation ingest statistics metadata."""

import io
import zipfile
from pathlib import Path

import pytest
from click.testing import CliRunner
from PIL import Image

from microgallery.cli import cli
from microgallery.ingest import IngestArtifact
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
    """Return the metadata directory inside an output folder."""
    return output / ".mgingest"


def operations_directory(output: Path) -> Path:
    """Return the operation-history directory for an output folder."""
    return stats_directory(output) / "operations"


def manifest_directory(output: Path) -> Path:
    """Return the per-file manifest directory for an output folder."""
    return stats_directory(output) / "files"


def read_stats(output: Path) -> list[dict[str, object]]:
    """Read all ingest records from an output folder's metadata directory."""
    return StatsStore(stats_directory(output)).read_records()


def read_manifest(
    output: Path, *, existing_only: bool = False
) -> list[dict[str, object]]:
    """Read per-output-file provenance records."""
    store = StatsStore(stats_directory(output))
    return store.read_manifest(output if existing_only else None)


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
    files = list(operations_directory(output).glob("*.toml"))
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

    manifest = sorted(
        read_manifest(output), key=lambda item: item["name"]
    )
    assert [item["name"] for item in manifest] == [
        "pics-first.webp",
        "pics-second.webp",
    ]
    for item in manifest:
        assert item["source"].startswith(f"{archive}:")
        assert item["input_size_bytes"] > 0
        target = output / str(item["name"])
        assert item["output_size_bytes"] == target.stat().st_size
        assert item["backend"] == "pyvips"
        assert item["timestamp"] == record["timestamp"]
        assert item["resize"] == "50%"
        assert item["quality"] == 70
        assert item["lossless"] is True
        assert item["compression"] == 6
        assert item["overwrite"] is True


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

    files = list(operations_directory(output).glob("*.toml"))
    assert len(files) == 2
    manifest = read_manifest(output)
    assert len(manifest) == 2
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
    assert len(read_manifest(project / "webp")) == 1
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


def test_stats_store_unique_operation_files(tmp_path: Path) -> None:
    """Writing identical operations twice produces distinct files."""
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


def test_manifest_is_idempotent_for_repeated_ingests(
    tmp_path: Path,
) -> None:
    """Skipped reruns leave manifests intact; overwrites update them."""
    archive = make_archive(
        tmp_path / "pics.zip",
        {"a.jpg": make_image(), "b.jpg": make_image((10, 20, 30))},
    )
    output = tmp_path / "webp"

    first = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )
    assert first.exit_code == 0, first.output
    initial = {
        path.name: path.read_bytes()
        for path in manifest_directory(output).glob("*.toml")
    }
    assert len(initial) == 2

    second = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )
    assert second.exit_code == 0, second.output
    assert len(list(operations_directory(output).glob("*.toml"))) == 2
    assert {
        path.name: path.read_bytes()
        for path in manifest_directory(output).glob("*.toml")
    } == initial

    third = CliRunner().invoke(
        cli,
        [
            "ingest",
            "--overwrite",
            "--resize",
            "50%",
            "-o",
            str(output),
            str(archive),
        ],
    )
    assert third.exit_code == 0, third.output
    assert len(list(manifest_directory(output).glob("*.toml"))) == 2
    records = read_manifest(output)
    assert len(records) == 2
    assert all(item["resize"] == "50%" for item in records)


def test_manifest_records_replace_and_filter_deleted_files(
    tmp_path: Path,
) -> None:
    """Deterministic manifest names replace records and ignore deleted output."""
    output = tmp_path / "webp"
    output.mkdir()
    target = output / "photo.webp"
    target.write_bytes(b"webp")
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
        output_size_bytes=4,
        output_items=1,
    )
    store = StatsStore.for_output(output)

    artifact = IngestArtifact(
        source="pics.zip:photo.jpg",
        target=target,
        input_size_bytes=10,
        output_size_bytes=4,
        backend="pyvips",
    )
    first = store.write_file_record(artifact, stats)
    stats = IngestStats(**{**stats.__dict__, "quality": 60})
    second = store.write_file_record(artifact, stats)

    assert first == second
    records = store.read_manifest(output)
    assert len(records) == 1
    assert records[0]["quality"] == 60

    target.unlink()
    assert store.read_manifest(output) == []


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


def test_skipped_existing_output_backfills_missing_manifest(
    tmp_path: Path,
) -> None:
    """Skipped outputs without manifests get basic provenance backfilled."""
    import shutil

    archive = make_archive(
        tmp_path / "pics.zip",
        {"photo.jpg": make_image()},
    )
    output = tmp_path / "webp"
    first = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )
    assert first.exit_code == 0, first.output
    original = read_manifest(output)[0]
    assert "backfilled" not in original

    shutil.rmtree(stats_directory(output))
    second = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )

    assert second.exit_code == 0, second.output
    assert "Skipped 1 existing image(s)." in second.output
    records = read_manifest(output)
    assert len(records) == 1
    record = records[0]
    assert record["name"] == original["name"]
    assert record["source"] == original["source"]
    assert record["input_size_bytes"] == original["input_size_bytes"]
    assert record["output_size_bytes"] == original["output_size_bytes"]
    assert record["backend"] == "unknown"
    assert record["backfilled"] is True
    assert "quality" not in record
    assert "timestamp" not in record


def test_ingest_prints_summary_and_table(tmp_path: Path) -> None:
    """ingest prints a humanized report and tabulated totals from metadata."""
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
            "-o",
            str(output),
            str(archive),
        ],
    )

    assert result.exit_code == 0, result.output
    assert "Processed " in result.output
    assert "in 1 archive(s): 2 images converted, 0 skipped, 0 failed." in result.output
    assert "The result is " in result.output
    assert "in 2 WebP files with an average file size of ~" in result.output
    assert (
        "The shrinking parameters were "
        "`--resize 50% --lossless --quality 70 --compression 6`."
        in result.output
    )
    assert "Metric" in result.output
    assert "Input" in result.output
    assert "Output" in result.output
    assert "Total size" in result.output
    assert "Average size" in result.output
    assert "Processing started at " in result.output
    assert " UTC" in result.output
    assert " and took " in result.output
    assert " per processed item" in result.output
    assert "Processing time" in result.output
    assert "Enjoy your gallery." in result.output

    index_result = CliRunner().invoke(cli, ["index", str(output)])
    assert index_result.exit_code == 0, index_result.output
    assert "Enjoy your gallery." not in index_result.output


def test_index_without_metadata_skips_ingest_summary(tmp_path: Path) -> None:
    """index keeps working and omits the report when metadata is absent."""
    output = tmp_path / "webp"
    output.mkdir()
    Image.new("RGB", (4, 3), color=(10, 20, 30)).save(
        output / "photo.webp", format="WEBP"
    )

    result = CliRunner().invoke(cli, ["index", str(output)])

    assert result.exit_code == 0, result.output
    assert "Created gallery at " in result.output
    assert "Enjoy your gallery." not in result.output


def test_summary_timing_excludes_skipped_items(tmp_path: Path) -> None:
    """Average ingest timing only uses processed items, not skipped ones."""
    from microgallery.reporting import IngestSummary

    summary = IngestSummary(
        input_archives=1,
        input_size_bytes=1000,
        input_items=10,
        converted=1,
        skipped=9,
        failed=0,
        output_size_bytes=500,
        output_items=10,
        timestamp="2027-01-02T10:00:00+00:00",
        duration_seconds=10.0,
    )
    rendered = summary.render()
    assert "Processing started at 2027-01-02 10:00:00 UTC" in rendered
    assert "took 10.0 s (~10.0 s per processed item)." in rendered

    all_skipped = IngestSummary(
        input_archives=1,
        input_size_bytes=1000,
        input_items=10,
        converted=0,
        skipped=10,
        failed=0,
        output_size_bytes=500,
        output_items=10,
        timestamp="2027-01-02T10:00:00+00:00",
        duration_seconds=10.0,
    )
    rendered_skipped = all_skipped.render()
    assert "Processing started at" not in rendered_skipped
    assert "Processing time" not in rendered_skipped
    assert "per processed item" not in rendered_skipped
