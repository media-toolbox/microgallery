"""Tests for folder ingestion."""

import io
import tarfile
import zipfile
from pathlib import Path

import pytest
from click.testing import CliRunner
from PIL import Image

from microgallery.cli import cli
from microgallery.ingest import ArchiveIngestor, IngestError
from microgallery.stats import StatsStore


def make_image(
    image_format: str = "JPEG",
    color: tuple[int, int, int] = (120, 80, 40),
) -> bytes:
    """Create a small image in memory using the requested format."""
    image = Image.new("RGB", (8, 6), color=color)
    buffer = io.BytesIO()
    image.save(buffer, format=image_format)
    return buffer.getvalue()


def make_zip(path: Path, members: dict[str, bytes]) -> Path:
    """Write a ZIP archive with the given members."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as bundle:
        for name, data in members.items():
            bundle.writestr(name, data)
    return path


def make_tar(path: Path, members: dict[str, bytes]) -> Path:
    """Write a tar archive with the given members."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(path, "w") as bundle:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            bundle.addfile(info, io.BytesIO(data))
    return path


def output_names(output: Path) -> list[str]:
    """Return sorted output file names excluding ingest metadata."""
    return sorted(
        path.name for path in output.iterdir() if path.name != ".mgingest"
    )


def test_ingest_reads_images_from_folder_recursively(tmp_path: Path) -> None:
    """Folder inputs yield nested images with the folder name prefix."""
    folder = tmp_path / "photos"
    (folder / "day1").mkdir(parents=True)
    (folder / "day2").mkdir()
    (folder / "day1" / "first.jpg").write_bytes(make_image())
    (folder / "day2" / "second.png").write_bytes(make_image("PNG"))
    (folder / "notes.txt").write_text("not an image", encoding="utf-8")
    (folder / ".hidden.jpg").write_bytes(make_image())
    macos = folder / "__MACOSX"
    macos.mkdir()
    (macos / "._first.jpg").write_bytes(make_image())
    output = tmp_path / "webp"

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(folder)])

    assert result.exit_code == 0, result.output
    assert output_names(output) == ["photos-first.webp", "photos-second.webp"]
    assert "Reading folder" in result.output


def test_ingest_reads_archives_inside_folders(tmp_path: Path) -> None:
    """Folders may contain images and archives, including nested archives."""
    folder = tmp_path / "trip"
    folder.mkdir()
    (folder / "direct.jpg").write_bytes(make_image())
    make_zip(folder / "bundle.zip", {"archived.jpg": make_image()})
    make_tar(folder / "archives" / "inner.tar", {"deep.jpg": make_image()})
    output = tmp_path / "webp"

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(folder)])

    assert result.exit_code == 0, result.output
    assert output_names(output) == [
        "trip-bundle-archived.webp",
        "trip-direct.webp",
        "trip-inner-deep.webp",
    ]
    assert "Processed 3 archive(s)" in result.output


def test_ingest_expands_folder_wildcards(tmp_path: Path) -> None:
    """Quoted glob patterns can expand to folders as well as archives."""
    folder = tmp_path / "photos-2027"
    folder.mkdir()
    (folder / "photo.jpg").write_bytes(make_image())
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(tmp_path / "photos-*")]
    )

    assert result.exit_code == 0, result.output
    assert output_names(output) == ["photos-2027-photo.webp"]


def test_ingest_resolves_duplicate_stems_within_folder(tmp_path: Path) -> None:
    """Duplicate image stems in nested folders get numeric suffixes."""
    folder = tmp_path / "camera"
    (folder / "day1").mkdir(parents=True)
    (folder / "day2").mkdir()
    (folder / "day1" / "IMG_0001.JPG").write_bytes(make_image())
    (folder / "day2" / "IMG_0001.JPG").write_bytes(make_image())
    output = tmp_path / "webp"

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(folder)])

    assert result.exit_code == 0, result.output
    assert output_names(output) == [
        "camera-IMG_0001-2.webp",
        "camera-IMG_0001.webp",
    ]


def test_ingest_dry_run_counts_folder_contents(tmp_path: Path) -> None:
    """Dry-run sweeps folders, images, and nested archives without writing."""
    folder = tmp_path / "photos"
    folder.mkdir()
    (folder / "photo.jpg").write_bytes(make_image())
    make_zip(folder / "bundle.zip", {"archived.jpg": make_image()})
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "--dry-run", "-o", str(output), str(folder)]
    )

    assert result.exit_code == 0, result.output
    assert "Dry run: would process 2 image(s) from 2 archive(s)." in result.output
    assert not output.exists()


def test_ingest_skips_output_folder_inside_input_folder(tmp_path: Path) -> None:
    """A rerun ignores generated WebP files inside the input folder."""
    folder = tmp_path / "photos"
    folder.mkdir()
    (folder / "photo.jpg").write_bytes(make_image())
    output = folder / "webp"
    runner = CliRunner()

    first = runner.invoke(cli, ["ingest", "-o", str(output), str(folder)])
    assert first.exit_code == 0, first.output
    assert output_names(output) == ["photos-photo.webp"]

    second = runner.invoke(cli, ["ingest", "-o", str(output), str(folder)])
    assert second.exit_code == 0, second.output
    assert "Skipped 1 existing image(s)." in second.output
    assert output_names(output) == ["photos-photo.webp"]


@pytest.mark.parametrize("dry_run", [False, True])
def test_ingest_rejects_output_folder_as_input_folder(
    tmp_path: Path, dry_run: bool
) -> None:
    """An input folder cannot also be used as the output folder."""
    folder = tmp_path / "photos"
    folder.mkdir()
    (folder / "photo.jpg").write_bytes(make_image())
    args = ["ingest", "-o", str(folder), str(folder)]
    if dry_run:
        args.insert(1, "--dry-run")

    result = CliRunner().invoke(cli, args)

    assert result.exit_code != 0
    assert "output folder cannot be the same as input folder" in result.output
    assert not (folder / "photos-photo.webp").exists()


def test_ingestor_rejects_output_folder_as_input_folder(tmp_path: Path) -> None:
    """Direct ArchiveIngestor calls also reject an in-place output folder."""
    folder = tmp_path / "photos"
    folder.mkdir()
    (folder / "photo.jpg").write_bytes(make_image())

    with pytest.raises(
        IngestError,
        match="output folder cannot be the same as input folder",
    ):
        ArchiveIngestor(folder).ingest([folder])

    assert not (folder / "photos-photo.webp").exists()


def test_ingest_reads_folder_from_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[ingest].archives accepts folders in mgproject.toml."""
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "photos"
    folder.mkdir()
    (folder / "photo.jpg").write_bytes(make_image())
    (tmp_path / "mgproject.toml").write_text(
        """
[ingest]
archives = ["photos"]
output = "webp"
""",
        encoding="utf-8",
    )

    result = CliRunner().invoke(cli, ["ingest"])

    assert result.exit_code == 0, result.output
    assert output_names(tmp_path / "webp") == ["photos-photo.webp"]


def test_ingest_records_folder_statistics_and_provenance(tmp_path: Path) -> None:
    """Folder inputs record sizes, counts, and per-file sources."""
    folder = tmp_path / "photos"
    folder.mkdir()
    first = folder / "first.jpg"
    second = folder / "second.jpg"
    first.write_bytes(make_image())
    second.write_bytes(make_image(color=(10, 20, 30)))
    output = tmp_path / "webp"

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(folder)])

    assert result.exit_code == 0, result.output
    store = StatsStore.for_output(output)
    records = store.read_records()
    assert len(records) == 1
    record = records[0]
    assert record["input_size_bytes"] == first.stat().st_size + second.stat().st_size
    assert record["input_archives"] == 1
    assert record["processed_archives"] == 1
    assert record["input_items"] == 2
    manifest = sorted(
        store.read_manifest(output), key=lambda item: item["name"]
    )
    assert [item["source"] for item in manifest] == [
        f"{folder}:first.jpg",
        f"{folder}:second.jpg",
    ]
