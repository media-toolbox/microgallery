"""Tests for tar, compressed, and nested archive ingestion."""

import bz2
import gzip
import io
import lzma
import tarfile
import zipfile
from collections.abc import Callable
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


def make_zip_bytes(members: dict[str, bytes]) -> bytes:
    """Create ZIP archive bytes with the given members."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        for name, data in members.items():
            bundle.writestr(name, data)
    return buffer.getvalue()


def make_archive(path: Path, members: dict[str, bytes]) -> Path:
    """Write a ZIP archive with the given members."""
    path.write_bytes(make_zip_bytes(members))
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


@pytest.mark.parametrize(
    ("suffix", "mode"),
    [
        (".tar", "w"),
        (".tar.gz", "w:gz"),
        (".tgz", "w:gz"),
        (".tar.bz2", "w:bz2"),
        (".tar.xz", "w:xz"),
    ],
)
def test_ingest_reads_tar_archives(
    tmp_path: Path, suffix: str, mode: str
) -> None:
    """Plain and compressed tar archives are ingested with clean stems."""
    archive = tmp_path / f"photos{suffix}"
    archive.write_bytes(
        make_tar_bytes(
            {
                "nested/day1/photo.jpg": make_image(),
                "not-an-image.txt": b"text",
                "__MACOSX/._photo.jpg": b"metadata",
            },
            mode=mode,
        )
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in output.iterdir() if p.name != ".mgingest") == [
        "photos-photo.webp"
    ]
    assert "Processed 1 archive(s)" in result.output


def test_ingest_streams_top_level_archives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Top-level archives are streamed instead of fully buffered."""
    zip_archive = make_archive(
        tmp_path / "pics.zip", {"photo.jpg": make_image()}
    )
    tar_archive = tmp_path / "photos.tar"
    tar_archive.write_bytes(make_tar_bytes({"photo.jpg": make_image()}))
    output = tmp_path / "webp"

    def reject_read_bytes(self: Path) -> bytes:
        raise AssertionError(f"archive was buffered: {self}")

    monkeypatch.setattr(Path, "read_bytes", reject_read_bytes)

    result = CliRunner().invoke(
        cli,
        [
            "ingest",
            "-o",
            str(output),
            str(zip_archive),
            str(tar_archive),
        ],
    )

    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in output.iterdir() if p.name != ".mgingest") == [
        "photos-photo.webp",
        "pics-photo.webp",
    ]


@pytest.mark.parametrize(
    ("suffix", "compress"),
    [
        (".gz", gzip.compress),
        (".bz2", bz2.compress),
        (".xz", lzma.compress),
    ],
)
def test_ingest_reads_single_compressed_files(
    tmp_path: Path, suffix: str, compress: Callable[[bytes], bytes]
) -> None:
    """Single gzip, bzip2, and xz compressed images are ingested."""
    archive = tmp_path / f"photo.jpg{suffix}"
    archive.write_bytes(compress(make_image()))
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in output.iterdir() if p.name != ".mgingest") == ["photo.webp"]


def test_ingest_reads_tar_nested_in_zip(tmp_path: Path) -> None:
    """A tar archive stored inside a ZIP archive is processed recursively."""
    inner = make_tar_bytes({"nested/photo.jpg": make_image()}, mode="w:gz")
    archive = make_archive(
        tmp_path / "outer.zip",
        {
            "archives/inner.tar.gz": inner,
            "direct.jpg": make_image(),
        },
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in output.iterdir() if p.name != ".mgingest") == [
        "outer-direct.webp",
        "outer-inner-photo.webp",
    ]
    assert "Processed 2 archive(s)" in result.output


def test_ingest_reads_zip_nested_in_tar(tmp_path: Path) -> None:
    """A ZIP archive stored inside a tar archive is processed recursively."""
    inner = make_zip_bytes({"nested/photo.jpg": make_image()})
    archive = tmp_path / "outer.tar"
    archive.write_bytes(
        make_tar_bytes(
            {"archives/inner.zip": inner, "direct.jpg": make_image()}
        )
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in output.iterdir() if p.name != ".mgingest") == [
        "outer-direct.webp",
        "outer-inner-photo.webp",
    ]


def test_ingest_reads_deeply_nested_and_compressed_archives(
    tmp_path: Path,
) -> None:
    """Nested archives and compressed images can be mixed at any depth."""
    inner_zip = make_zip_bytes(
        {
            "photo.jpg": make_image(),
            "compressed.jpg.gz": gzip.compress(make_image()),
        }
    )
    middle_tar = make_tar_bytes({"inner.zip": inner_zip}, mode="w:gz")
    archive = make_archive(
        tmp_path / "outer.zip", {"middle.tar.gz": middle_tar}
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in output.iterdir() if p.name != ".mgingest") == [
        "outer-middle-inner-compressed.webp",
        "outer-middle-inner-photo.webp",
    ]
    assert "Processed 4 archive(s)" in result.output


def test_ingest_reports_invalid_tar_archive(tmp_path: Path) -> None:
    """A corrupt tar input produces a clear error."""
    archive = tmp_path / "invalid.tar.gz"
    archive.write_bytes(b"not a tar archive")

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(tmp_path / "webp"), str(archive)]
    )

    assert result.exit_code != 0
    assert "cannot read archive" in result.output
