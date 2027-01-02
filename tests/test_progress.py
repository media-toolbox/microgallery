"""Tests for ingest progress reporting and dry-run mode."""

import io
import tarfile
import zipfile
from pathlib import Path

import pytest
from click.testing import CliRunner
from PIL import Image

from microgallery.cli import cli


def make_image() -> bytes:
    """Create a small JPEG in memory."""
    image = Image.new("RGB", (8, 6), color=(120, 80, 40))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


def make_archive(path: Path, members: dict[str, bytes]) -> Path:
    """Write a ZIP archive with the given members."""
    with zipfile.ZipFile(path, "w") as bundle:
        for name, data in members.items():
            bundle.writestr(name, data)
    return path


def make_tar_bytes(members: dict[str, bytes], mode: str = "w") -> bytes:
    """Create tar archive bytes using the requested compression mode."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode=mode) as bundle:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            bundle.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def test_ingest_dry_run_reports_and_writes_nothing(tmp_path: Path) -> None:
    """--dry-run sweeps inputs without creating output files."""
    archive = make_archive(
        tmp_path / "pics.zip",
        {
            "photo.jpg": make_image(),
            "notes.txt": b"not an image",
        },
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "--dry-run", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert "Dry run: would process 1 image(s) from 1 archive(s)." in result.output
    assert "Converting" not in result.output
    assert not output.exists()


def test_ingest_dry_run_counts_nested_archives(tmp_path: Path) -> None:
    """The sweep counts images in nested archives before processing."""
    inner = make_tar_bytes({"nested/photo.jpg": make_image()}, mode="w:gz")
    archive = make_archive(
        tmp_path / "outer.zip",
        {"inner.tar.gz": inner, "direct.jpg": make_image()},
    )

    result = CliRunner().invoke(
        cli, ["ingest", "--dry-run", "-o", str(tmp_path / "webp"), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert "Dry run: would process 2 image(s) from 2 archive(s)." in result.output


def test_ingest_shows_progress_without_hiding_logs(tmp_path: Path) -> None:
    """The progress bar reports total items while logs remain readable."""
    archive = make_archive(
        tmp_path / "pics.zip",
        {"first.jpg": make_image(), "second.jpg": make_image()},
    )

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(tmp_path / "webp"), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert "Ingesting images" in result.output
    assert "2/2" in result.output
    assert "Reading archive" in result.output
    assert "Converting" in result.output
    assert "Processed 1 archive(s): 2 converted, 0 skipped, 0 failed." in result.output


def test_ingest_reads_dry_run_from_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """mgproject.toml can enable dry-run mode."""
    monkeypatch.chdir(tmp_path)
    make_archive(tmp_path / "pics.zip", {"photo.jpg": make_image()})
    (tmp_path / "mgproject.toml").write_text(
        """
[ingest]
archives = ["pics.zip"]
output = "webp"
dry_run = true
""",
        encoding="utf-8",
    )

    result = CliRunner().invoke(cli, ["ingest"])

    assert result.exit_code == 0, result.output
    assert "Dry run: would process 1 image(s) from 1 archive(s)." in result.output
    assert not (tmp_path / "webp").exists()


def test_process_dry_run_skips_gallery_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """process does not create images or an index during a dry run."""
    monkeypatch.chdir(tmp_path)
    make_archive(tmp_path / "pics.zip", {"photo.jpg": make_image()})
    (tmp_path / "mgproject.toml").write_text(
        """
[ingest]
archives = ["pics.zip"]
output = "webp"
dry_run = true
""",
        encoding="utf-8",
    )

    result = CliRunner().invoke(cli, ["process"])

    assert result.exit_code == 0, result.output
    assert "Dry run: would process 1 image(s) from 1 archive(s)." in result.output
    assert "Dry run: skipping gallery generation." in result.output
    assert not (tmp_path / "webp").exists()


def test_ingest_dry_run_reports_corrupt_nested_archive(tmp_path: Path) -> None:
    """Dry-run reports corrupt nested archives instead of silently skipping."""
    archive = make_archive(
        tmp_path / "outer.zip", {"inner.tar.gz": b"not a tar archive"}
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "--dry-run", "-o", str(output), str(archive)]
    )

    assert result.exit_code != 0
    assert "Dry run: would process 0 image(s) from 1 archive(s)." in result.output
    assert "Cannot read archive" in result.output
    assert "Failed to convert 1 image(s)." in result.output
    assert "No supported images found." not in result.output
    assert not output.exists()


def test_ingest_logs_corrupt_nested_archive_once(tmp_path: Path) -> None:
    """Normal ingest warns once for a corrupt nested archive."""
    archive = make_archive(
        tmp_path / "outer.zip",
        {
            "inner.tar.gz": b"not a tar archive",
            "photo.jpg": make_image(),
        },
    )

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(tmp_path / "webp"), str(archive)]
    )

    assert result.exit_code != 0
    assert result.output.count("Cannot read archive") == 1
