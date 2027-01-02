"""Tests for parallel batch ingest processing."""

import io
import threading
import time
import zipfile
from pathlib import Path

import pytest
from click.testing import CliRunner
from PIL import Image

from microgallery.cli import cli
from microgallery.ingest import BatchPlanner, ImageConverter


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


def test_batch_planner_uses_available_cores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The batch planner derives workers and batch size from CPU cores."""
    monkeypatch.setattr("microgallery.ingest.os.cpu_count", lambda: 4)

    planner = BatchPlanner(item_count=8)

    assert planner.worker_count == 4
    assert planner.batch_size == 2

    single = BatchPlanner(item_count=1)
    assert single.worker_count == 1
    assert single.batch_size == 1

    empty = BatchPlanner(item_count=0)
    assert empty.worker_count == 1
    assert empty.batch_size == 1


def test_ingest_parallelizes_image_conversions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Multiple image conversions run concurrently across batches."""
    members = {
        f"photo-{index}.jpg": make_image((index * 10, 60, 90))
        for index in range(8)
    }
    archive = make_archive(tmp_path / "pics.zip", members)
    output = tmp_path / "webp"
    lock = threading.Lock()
    active = 0
    max_active = 0
    original_convert = ImageConverter.convert

    def recording_convert(
        self: ImageConverter, data: bytes, extension: str
    ) -> bytes:
        nonlocal active, max_active
        with lock:
            active += 1
            max_active = max(max_active, active)
        try:
            time.sleep(0.05)
            return original_convert(self, data, extension)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr("microgallery.ingest.os.cpu_count", lambda: 4)
    monkeypatch.setattr(ImageConverter, "convert", recording_convert)

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert max_active > 1
    assert len([p for p in output.iterdir() if p.name != ".mgingest"]) == 8
    assert "Processed 1 archive(s): 8 converted, 0 skipped, 0 failed." in result.output
    assert "8/8" in result.output


def test_parallel_batches_preserve_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One failed conversion in a parallel batch does not cancel others."""
    archive = make_archive(
        tmp_path / "mixed.zip",
        {
            "good.jpg": make_image(),
            "broken.CR3": b"not a raw image",
        },
    )
    output = tmp_path / "webp"
    monkeypatch.setattr("microgallery.ingest.os.cpu_count", lambda: 4)

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )

    assert result.exit_code != 0
    assert "1 converted, 0 skipped, 1 failed." in result.output
    assert [p.name for p in output.iterdir() if p.name != ".mgingest"] == [
        "mixed-good.webp"
    ]


def test_ingest_logs_worker_count_and_batch_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Parallel ingest logs its worker thread count and batch size."""
    members = {
        f"photo-{index}.jpg": make_image((index * 10, 60, 90))
        for index in range(8)
    }
    archive = make_archive(tmp_path / "pics.zip", members)
    output = tmp_path / "webp"
    monkeypatch.setattr("microgallery.ingest.os.cpu_count", lambda: 4)

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert "Using 4 worker threads" in result.output
    assert "(batch size 2)." in result.output


def test_ingest_logs_sequential_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Single-item ingest logs main-thread sequential processing."""
    archive = make_archive(tmp_path / "one.zip", {"photo.jpg": make_image()})
    monkeypatch.setattr("microgallery.ingest.os.cpu_count", lambda: 1)

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(tmp_path / "webp"), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert "Using 1 worker in the main thread" in result.output


def test_batch_planner_caps_workers_for_high_core_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """High core counts use a conservative worker cap and larger batches."""
    monkeypatch.setattr("microgallery.ingest.os.cpu_count", lambda: 16)

    planner = BatchPlanner(item_count=100)

    assert planner.worker_count == 4
    assert planner.batch_size == 8


def test_ingest_zero_items_logs_sequential_mode_without_pool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Zero-item ingest logs sequential mode without spawning workers."""
    archive = make_archive(
        tmp_path / "empty.zip", {"notes.txt": b"not an image"}
    )
    monkeypatch.setattr("microgallery.ingest.os.cpu_count", lambda: 16)

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(tmp_path / "webp"), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert "No supported images found." in result.output
    assert "Using 1 worker in the main thread" in result.output
    assert "worker threads" not in result.output
