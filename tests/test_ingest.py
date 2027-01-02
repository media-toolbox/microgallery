"""Tests for ZIP ingestion and WebP conversion."""

import io
import os
import re
import stat
import sys
import zipfile
from pathlib import Path

import pytest
from click.testing import CliRunner
from PIL import Image, JpegImagePlugin

from microgallery.cli import cli
from microgallery.ingest import DecoderUnavailableError, ImageConverter


def make_image(image_format: str = "JPEG") -> bytes:
    """Create a small image in memory using the requested format."""
    image = Image.new("RGB", (8, 6), color=(120, 80, 40))
    buffer = io.BytesIO()
    image.save(buffer, format=image_format)
    return buffer.getvalue()


def make_sized_jpeg(width: int, height: int) -> bytes:
    """Create a JPEG with the requested dimensions."""
    image = Image.new("RGB", (width, height), color=(40, 80, 120))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


def make_oriented_jpeg() -> bytes:
    """Create a 40x20 JPEG that should display as 20x40 via EXIF orientation."""
    image = Image.new("RGB", (40, 20), color=(120, 80, 40))
    exif = Image.Exif()
    exif[0x0112] = 6  # Rotate 90 degrees clockwise.
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def make_archive(path: Path, members: dict[str, bytes]) -> Path:
    """Write a ZIP archive with the given member names and bytes."""
    with zipfile.ZipFile(path, "w") as bundle:
        for name, data in members.items():
            bundle.writestr(name, data)
    return path


def test_ingest_converts_images_from_archives(tmp_path: Path) -> None:
    """JPG images in nested archive folders become WebP files."""
    first = make_archive(
        tmp_path / "first.zip",
        {
            "photos/Trip/IMG_0001.JPG": make_image(),
            "photos/notes.txt": b"not an image",
            "__MACOSX/photos/._IMG_0001.JPG": b"metadata",
        },
    )
    second = make_archive(
        tmp_path / "second.zip",
        {
            "IMG_0002.jpeg": make_image(),
            "IMG_0001.JPG": make_image(),
        },
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "--output", str(output), str(first), str(second)]
    )

    assert result.exit_code == 0
    assert "Converted 3 image(s)" in result.output
    names = sorted(p.name for p in output.iterdir() if p.name != ".mgingest")
    assert names == [
        "first-IMG_0001.webp",
        "second-IMG_0001.webp",
        "second-IMG_0002.webp",
    ]
    with Image.open(output / "first-IMG_0001.webp") as image:
        assert image.format == "WEBP"
        assert image.size == (8, 6)
    assert b"VP8 " in (output / "first-IMG_0001.webp").read_bytes()


def test_ingest_skips_existing_targets_by_default(tmp_path: Path) -> None:
    """Existing output images are not overwritten without --overwrite."""
    archive = make_archive(tmp_path / "skip.zip", {"photo.jpg": make_image()})
    output = tmp_path / "webp"
    output.mkdir()
    existing = output / "skip-photo.webp"
    existing.write_bytes(b"existing")

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(archive)])

    assert result.exit_code == 0
    assert existing.read_bytes() == b"existing"
    assert "Skipped 1 existing image(s)." in result.output
    assert "Processed 1 archive(s): 0 converted, 1 skipped, 0 failed." in result.output


def test_ingest_overwrite_replaces_existing_targets(tmp_path: Path) -> None:
    """The --overwrite flag regenerates existing output images."""
    archive = make_archive(tmp_path / "replace.zip", {"photo.jpg": make_image()})
    output = tmp_path / "webp"
    output.mkdir()
    existing = output / "replace-photo.webp"
    existing.write_bytes(b"existing")

    result = CliRunner().invoke(
        cli, ["ingest", "--overwrite", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0
    data = existing.read_bytes()
    assert data != b"existing"
    assert b"VP8 " in data
    assert "Converted 1 image(s)" in result.output


def test_ingest_cleans_up_failed_atomic_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed replace leaves the old target and no temporary files."""
    archive = make_archive(tmp_path / "atomic.zip", {"photo.jpg": make_image()})
    output = tmp_path / "webp"
    output.mkdir()
    existing = output / "atomic-photo.webp"
    existing.write_bytes(b"existing")

    def fail_replace(source: Path, target: Path) -> None:
        raise OSError("replace failed")

    monkeypatch.setattr("microgallery.ingest.os.replace", fail_replace)

    result = CliRunner().invoke(
        cli, ["ingest", "--overwrite", "-o", str(output), str(archive)]
    )

    assert result.exit_code != 0
    assert existing.read_bytes() == b"existing"
    assert [p for p in output.iterdir() if p.name != ".mgingest"] == [existing]


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_ingest_preserves_existing_file_permissions(tmp_path: Path) -> None:
    """Overwriting an existing output preserves its file mode."""
    archive = make_archive(tmp_path / "mode.zip", {"photo.jpg": make_image()})
    output = tmp_path / "webp"
    output.mkdir()
    existing = output / "mode-photo.webp"
    existing.write_bytes(b"existing")
    existing.chmod(0o640)

    result = CliRunner().invoke(
        cli, ["ingest", "--overwrite", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0
    assert stat.S_IMODE(existing.stat().st_mode) == 0o640


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_ingest_new_file_respects_umask(tmp_path: Path) -> None:
    """New output files use the process umask instead of mode 0600."""
    archive = make_archive(tmp_path / "mode.zip", {"photo.jpg": make_image()})
    output = tmp_path / "webp"
    previous_umask = os.umask(0o027)
    try:
        result = CliRunner().invoke(
            cli, ["ingest", "-o", str(output), str(archive)]
        )
    finally:
        os.umask(previous_umask)

    assert result.exit_code == 0
    mode = stat.S_IMODE((output / "mode-photo.webp").stat().st_mode)
    assert mode == 0o640


def test_ingest_resolves_duplicate_members_within_archive(tmp_path: Path) -> None:
    """Duplicate member stems in one archive get numeric suffixes."""
    archive = make_archive(
        tmp_path / "camera.zip",
        {
            "day1/IMG_0001.JPG": make_image(),
            "day2/IMG_0001.JPG": make_image(),
        },
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(archive)])

    assert result.exit_code == 0
    names = sorted(p.name for p in output.iterdir() if p.name != ".mgingest")
    assert names == ["camera-IMG_0001-2.webp", "camera-IMG_0001.webp"]


def test_ingest_passes_compression_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Quality, lossless mode, and compression effort reach the WebP encoder."""
    monkeypatch.setattr(
        "microgallery.ingest.PyvipsBackend.convert",
        lambda self, data, ext: None,
    )
    archive = make_archive(tmp_path / "settings.zip", {"photo.jpg": make_image()})
    output = tmp_path / "webp"
    encoder_options: dict[str, object] = {}
    original_save = Image.Image.save

    def recording_save(self: Image.Image, fp: object, **kwargs: object) -> None:
        if kwargs.get("format") == "WEBP":
            encoder_options.update(kwargs)
        original_save(self, fp, **kwargs)

    monkeypatch.setattr(Image.Image, "save", recording_save)
    result = CliRunner().invoke(
        cli,
        [
            "ingest",
            "--quality",
            "70",
            "--lossless",
            "--compression",
            "6",
            "-o",
            str(output),
            str(archive),
        ],
    )

    assert result.exit_code == 0
    assert encoder_options["quality"] == 70
    assert encoder_options["lossless"] is True
    assert encoder_options["method"] == 6
    assert "using pillow" in result.output


def test_ingest_supports_lossless_webp(tmp_path: Path) -> None:
    """The --lossless flag encodes WebP files with lossless compression."""
    archive = make_archive(tmp_path / "lossless.zip", {"photo.jpg": make_image()})
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "--lossless", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0
    data = (output / "lossless-photo.webp").read_bytes()
    assert b"VP8L" in data


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("25%", (10, 5)),
        ("20x", (20, 10)),
        ("x10", (20, 10)),
        ("30x10", (20, 10)),
    ],
)
def test_ingest_resize_option(
    tmp_path: Path, expression: str, expected: tuple[int, int]
) -> None:
    """The --resize option resizes output images proportionally."""
    archive = make_archive(
        tmp_path / "resize.zip", {"photo.jpg": make_sized_jpeg(40, 20)}
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli,
        ["ingest", "--resize", expression, "-o", str(output), str(archive)],
    )

    assert result.exit_code == 0
    with Image.open(output / "resize-photo.webp") as image:
        assert image.size == expected


def test_ingest_rejects_invalid_resize(tmp_path: Path) -> None:
    """An invalid --resize expression produces a parameter error."""
    archive = make_archive(tmp_path / "resize.zip", {"photo.jpg": make_image()})

    result = CliRunner().invoke(
        cli,
        ["ingest", "--resize", "0%", "-o", str(tmp_path / "webp"), str(archive)],
    )

    assert result.exit_code != 0
    assert "percentage must be greater than zero" in result.output


def test_ingest_uses_jpeg_draft_when_resizing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """JPEG decoding requests a reduced draft size before resizing."""
    monkeypatch.setattr(
        "microgallery.ingest.PyvipsBackend.convert",
        lambda self, data, ext: None,
    )
    archive = make_archive(
        tmp_path / "draft.zip", {"photo.jpg": make_sized_jpeg(400, 200)}
    )
    output = tmp_path / "webp"
    drafts: list[tuple[str, tuple[int, int]]] = []
    original_draft = JpegImagePlugin.JpegImageFile.draft

    def recording_draft(
        self: JpegImagePlugin.JpegImageFile,
        mode: str,
        size: tuple[int, int],
    ) -> None:
        drafts.append((mode, size))
        original_draft(self, mode, size)

    monkeypatch.setattr(JpegImagePlugin.JpegImageFile, "draft", recording_draft)
    result = CliRunner().invoke(
        cli,
        ["ingest", "--resize", "25%", "-o", str(output), str(archive)],
    )

    assert result.exit_code == 0
    assert drafts == [("RGB", (100, 50))]
    with Image.open(output / "draft-photo.webp") as image:
        assert image.size == (100, 50)


def test_converter_uses_half_size_for_small_percentage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """rawpy half-size decoding is requested for targets at or below 50%."""
    from microgallery.resize import ResizeSpec

    calls: list[dict[str, object]] = []

    class FakeRaw:
        def __enter__(self) -> "FakeRaw":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def postprocess(self, **kwargs: object) -> object:
            calls.append(kwargs)
            return object()

    fake_rawpy = type(
        "rawpy_stub",
        (),
        {"imread": staticmethod(lambda path: FakeRaw())},
    )
    monkeypatch.setitem(sys.modules, "rawpy", fake_rawpy)
    monkeypatch.setattr(
        "microgallery.ingest.Image.fromarray",
        lambda array: Image.new("RGB", (4, 4)),
    )
    converter = ImageConverter(resize=ResizeSpec.parse("25%"))
    source = tmp_path / "source.cr3"
    source.write_bytes(b"raw")

    image, target = converter._load_external_with_rawpy(source, tmp_path)

    assert calls == [{"half_size": True}]
    assert image.size == (4, 4)
    assert target == (2, 2)


def test_converter_does_not_resize_external_image_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """External decoders that pre-resize report their final target size."""
    from microgallery.resize import ResizeSpec

    converter = ImageConverter(resize=ResizeSpec.parse("25%"))
    resized = Image.new("RGB", (10, 5), color=(20, 30, 40))
    monkeypatch.setattr(
        converter, "_load_external", lambda data, ext: (resized, (10, 5))
    )

    output = converter.convert(b"raw", ".cr3")

    with Image.open(io.BytesIO(output)) as image:
        assert image.size == (10, 5)


def test_rawpy_uses_half_size_for_pixel_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Half-size raw decoding is used when dimension limits fit within it."""
    from types import SimpleNamespace

    from microgallery.resize import ResizeSpec

    calls: list[dict[str, object]] = []

    class FakeRaw:
        sizes = SimpleNamespace(iwidth=4000, iheight=3000)

        def __enter__(self) -> "FakeRaw":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def postprocess(self, **kwargs: object) -> object:
            calls.append(kwargs)
            return object()

    fake_rawpy = type(
        "rawpy_stub",
        (),
        {"imread": staticmethod(lambda path: FakeRaw())},
    )
    monkeypatch.setitem(sys.modules, "rawpy", fake_rawpy)
    monkeypatch.setattr(
        "microgallery.ingest.Image.fromarray",
        lambda array: Image.new("RGB", (2000, 1500)),
    )
    converter = ImageConverter(resize=ResizeSpec.parse("240x"))
    source = tmp_path / "source.cr3"
    source.write_bytes(b"raw")

    image, target = converter._load_external_with_rawpy(source, tmp_path)

    assert calls == [{"half_size": True}]
    assert image.size == (2000, 1500)
    assert target == (240, 180)


def test_rawpy_half_size_uses_flip_orientation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Half-size rawpy checks use the orientation reported by flip."""
    from types import SimpleNamespace

    from microgallery.resize import ResizeSpec

    calls: list[dict[str, object]] = []

    class FakeRaw:
        sizes = SimpleNamespace(iwidth=4000, iheight=3000, flip=0)

        def __enter__(self) -> "FakeRaw":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def postprocess(self, **kwargs: object) -> object:
            calls.append(kwargs)
            return object()

    fake_rawpy = type(
        "rawpy_stub",
        (),
        {"imread": staticmethod(lambda path: FakeRaw())},
    )
    monkeypatch.setitem(sys.modules, "rawpy", fake_rawpy)
    monkeypatch.setattr(
        "microgallery.ingest.Image.fromarray",
        lambda array: Image.new("RGB", (2000, 1500)),
    )
    converter = ImageConverter(resize=ResizeSpec.parse("1600x"))
    source = tmp_path / "source.cr3"
    source.write_bytes(b"raw")

    image, target = converter._load_external_with_rawpy(source, tmp_path)

    assert calls == [{"half_size": True}]
    assert image.size == (2000, 1500)
    assert target == (1600, 1200)


def test_pixel_limit_external_loader_prefers_imagemagick(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pixel-limit resizes prefer ImageMagick before sips."""
    from microgallery.resize import ResizeSpec

    converter = ImageConverter(resize=ResizeSpec.parse("240x"))
    calls: list[str] = []

    def rawpy(source: Path, workdir: Path) -> object:
        calls.append("rawpy")
        raise RuntimeError("unavailable")

    def imagemagick(
        source: Path, workdir: Path
    ) -> tuple[Image.Image, tuple[int, int]]:
        calls.append("imagemagick")
        return Image.new("RGB", (240, 180)), (240, 180)

    def sips(
        source: Path, workdir: Path
    ) -> tuple[Image.Image, tuple[int, int]]:
        calls.append("sips")
        return Image.new("RGB", (240, 180)), (240, 180)

    monkeypatch.setattr(converter, "_load_external_with_rawpy", rawpy)
    monkeypatch.setattr(
        converter, "_load_external_with_imagemagick", imagemagick
    )
    monkeypatch.setattr(converter, "_load_external_with_sips", sips)

    converter._load_external(b"raw", ".cr3")

    assert calls == ["rawpy", "imagemagick"]
    assert converter._imagemagick_capabilities.is_supported(".cr3")


def test_pixel_limit_loader_caches_imagemagick_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After an ImageMagick failure, later files try sips first."""
    from microgallery.resize import ResizeSpec

    converter = ImageConverter(resize=ResizeSpec.parse("240x"))
    calls: list[str] = []

    def rawpy(source: Path, workdir: Path) -> object:
        calls.append("rawpy")
        raise RuntimeError("unavailable")

    def imagemagick(source: Path, workdir: Path) -> object:
        calls.append("imagemagick")
        raise DecoderUnavailableError("no decode delegate")

    def sips(
        source: Path, workdir: Path
    ) -> tuple[Image.Image, tuple[int, int]]:
        calls.append("sips")
        return Image.new("RGB", (240, 180)), (240, 180)

    monkeypatch.setattr(converter, "_load_external_with_rawpy", rawpy)
    monkeypatch.setattr(
        converter, "_load_external_with_imagemagick", imagemagick
    )
    monkeypatch.setattr(converter, "_load_external_with_sips", sips)

    converter._load_external(b"raw", ".cr3")
    assert calls == ["rawpy", "imagemagick", "sips"]
    assert not converter._imagemagick_capabilities.is_supported(".cr3")

    calls.clear()
    converter._load_external(b"raw", ".cr3")
    assert calls == ["rawpy", "sips"]


def test_pixel_limit_loader_does_not_cache_file_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An image-specific ImageMagick failure does not disable its preference."""
    from microgallery.resize import ResizeSpec

    converter = ImageConverter(resize=ResizeSpec.parse("240x"))
    calls: list[str] = []
    state = {"fail": True}

    def rawpy(source: Path, workdir: Path) -> object:
        calls.append("rawpy")
        raise RuntimeError("unavailable")

    def imagemagick(
        source: Path, workdir: Path
    ) -> tuple[Image.Image, tuple[int, int]]:
        calls.append("imagemagick")
        if state["fail"]:
            raise RuntimeError("corrupt image")
        return Image.new("RGB", (240, 180)), (240, 180)

    def sips(
        source: Path, workdir: Path
    ) -> tuple[Image.Image, tuple[int, int]]:
        calls.append("sips")
        return Image.new("RGB", (240, 180)), (240, 180)

    monkeypatch.setattr(converter, "_load_external_with_rawpy", rawpy)
    monkeypatch.setattr(
        converter, "_load_external_with_imagemagick", imagemagick
    )
    monkeypatch.setattr(converter, "_load_external_with_sips", sips)

    converter._load_external(b"raw", ".cr3")
    assert calls == ["rawpy", "imagemagick", "sips"]
    assert converter._imagemagick_capabilities.is_supported(".cr3")

    calls.clear()
    state["fail"] = False
    converter._load_external(b"raw", ".cr3")
    assert calls == ["rawpy", "imagemagick"]
    assert converter._imagemagick_capabilities.is_supported(".cr3")


def test_imagemagick_capability_is_per_extension(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failure for one format does not disable ImageMagick for another."""
    from microgallery.resize import ResizeSpec

    converter = ImageConverter(resize=ResizeSpec.parse("240x"))
    calls: list[str] = []

    def rawpy(source: Path, workdir: Path) -> object:
        calls.append("rawpy")
        raise RuntimeError("unavailable")

    def imagemagick(
        source: Path, workdir: Path
    ) -> tuple[Image.Image, tuple[int, int]]:
        calls.append(f"imagemagick:{source.suffix}")
        if source.suffix == ".cr3":
            raise DecoderUnavailableError("no decode delegate")
        return Image.new("RGB", (240, 180)), (240, 180)

    def sips(
        source: Path, workdir: Path
    ) -> tuple[Image.Image, tuple[int, int]]:
        calls.append(f"sips:{source.suffix}")
        return Image.new("RGB", (240, 180)), (240, 180)

    monkeypatch.setattr(converter, "_load_external_with_rawpy", rawpy)
    monkeypatch.setattr(
        converter, "_load_external_with_imagemagick", imagemagick
    )
    monkeypatch.setattr(converter, "_load_external_with_sips", sips)

    converter._load_external(b"raw", ".cr3")
    assert calls == ["rawpy", "imagemagick:.cr3", "sips:.cr3"]

    calls.clear()
    converter._load_external(b"raw", ".heic")
    assert calls == ["rawpy", "imagemagick:.heic"]


def test_imagemagick_uses_python_resize_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ImageMagick results are resized to the exact Python target size."""
    from microgallery.resize import ResizeSpec

    converter = ImageConverter(resize=ResizeSpec.parse("50%"))
    source = tmp_path / "source.cr3"
    source.write_bytes(b"raw")
    commands: list[list[str]] = []

    def fake_run(command: list[str]) -> str:
        commands.append(command)
        if "info:" in command:
            return "401 201\n"
        return ""

    monkeypatch.setattr(
        "microgallery.ingest.shutil.which",
        lambda name: "/usr/bin/magick" if name == "magick" else None,
    )
    monkeypatch.setattr(
        ImageConverter, "_run_command", staticmethod(fake_run)
    )
    monkeypatch.setattr(
        ImageConverter,
        "_open_generated_image",
        staticmethod(lambda path: Image.new("RGB", (201, 101))),
    )

    image, target = converter._load_external_with_imagemagick(source, tmp_path)

    assert image.size == (201, 101)
    assert target == (200, 100)
    assert "-ping" in commands[0]
    assert commands[0][-2:] == ["%w %h %[orientation]", "info:"]
    assert "-resize" in commands[1]


def test_imagemagick_probe_honors_orientation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The metadata probe swaps dimensions for rotated ImageMagick images."""
    from microgallery.resize import ResizeSpec

    converter = ImageConverter(resize=ResizeSpec.parse("50%"))
    source = tmp_path / "source.cr3"
    source.write_bytes(b"raw")
    commands: list[list[str]] = []

    def fake_run(command: list[str]) -> str:
        commands.append(command)
        if "info:" in command:
            return "401 201 RightTop\n"
        return ""

    monkeypatch.setattr(
        "microgallery.ingest.shutil.which",
        lambda name: "/usr/bin/magick" if name == "magick" else None,
    )
    monkeypatch.setattr(
        ImageConverter, "_run_command", staticmethod(fake_run)
    )
    monkeypatch.setattr(
        ImageConverter,
        "_open_generated_image",
        staticmethod(lambda path: Image.new("RGB", (101, 201))),
    )

    image, target = converter._load_external_with_imagemagick(source, tmp_path)

    assert image.size == (101, 201)
    assert target == (100, 200)
    assert "-auto-orient" not in commands[0]


def test_sips_resizes_pixel_limits_safely(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """sips resamples pixel limits to a safe orientation-agnostic size."""
    from microgallery.resize import ResizeSpec

    converter = ImageConverter(resize=ResizeSpec.parse("240x"))
    source = tmp_path / "source.cr3"
    source.write_bytes(b"raw")
    commands: list[list[str]] = []

    def fake_run(command: list[str]) -> str:
        commands.append(command)
        if "-g" in command:
            return "  pixelWidth: 4000\n  pixelHeight: 3000\n"
        return ""

    monkeypatch.setattr(
        "microgallery.ingest.shutil.which", lambda name: "/usr/bin/sips"
    )
    monkeypatch.setattr(
        ImageConverter, "_run_command", staticmethod(fake_run)
    )
    monkeypatch.setattr(
        ImageConverter,
        "_open_generated_image",
        staticmethod(lambda path: Image.new("RGB", (320, 240))),
    )

    image, target = converter._load_external_with_sips(source, tmp_path)

    assert image.size == (320, 240)
    assert target == (240, 180)
    index = commands[1].index("--resampleHeightWidth")
    assert commands[1][index + 1 : index + 3] == ["240", "320"]


def test_sips_resizes_percentage_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """sips receives resample dimensions for percentage resize specs."""
    from microgallery.resize import ResizeSpec

    converter = ImageConverter(resize=ResizeSpec.parse("50%"))
    source = tmp_path / "source.cr3"
    source.write_bytes(b"raw")
    commands: list[list[str]] = []

    def fake_run(command: list[str]) -> str:
        commands.append(command)
        if "-g" in command:
            return "  pixelWidth: 400\n  pixelHeight: 200\n"
        return ""

    monkeypatch.setattr(
        "microgallery.ingest.shutil.which", lambda name: "/usr/bin/sips"
    )
    monkeypatch.setattr(
        ImageConverter, "_run_command", staticmethod(fake_run)
    )
    monkeypatch.setattr(
        ImageConverter,
        "_open_generated_image",
        staticmethod(lambda path: Image.new("RGB", (200, 100))),
    )

    image, target = converter._load_external_with_sips(source, tmp_path)

    assert image.size == (200, 100)
    assert target == (200, 100)
    index = commands[1].index("--resampleHeightWidth")
    assert commands[1][index + 1 : index + 3] == ["100", "200"]


def test_ingest_applies_exif_orientation(tmp_path: Path) -> None:
    """EXIF-rotated images are stored upright in the WebP output."""
    archive = make_archive(
        tmp_path / "oriented.zip", {"rotated.jpg": make_oriented_jpeg()}
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(archive)])

    assert result.exit_code == 0
    with Image.open(output / "oriented-rotated.webp") as image:
        assert image.size == (20, 40)


def test_ingest_resizes_exif_oriented_jpeg(tmp_path: Path) -> None:
    """Resize limits apply to the upright dimensions of rotated JPEGs."""
    archive = make_archive(
        tmp_path / "oriented-resize.zip",
        {"rotated.jpg": make_oriented_jpeg()},
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "--resize", "50%", "-o", str(output), str(archive)]
    )

    assert result.exit_code == 0
    with Image.open(output / "oriented-resize-rotated.webp") as image:
        assert image.size == (10, 20)


def test_converter_normalizes_external_orientation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decoded external images with EXIF orientation are also normalized."""
    oriented = Image.open(io.BytesIO(make_oriented_jpeg()))
    oriented.load()
    converter = ImageConverter()
    monkeypatch.setattr(
        converter, "_load_external", lambda data, ext: (oriented, None)
    )

    output = converter.convert(b"raw", ".cr3")

    with Image.open(io.BytesIO(output)) as image:
        assert image.size == (20, 40)


def test_ingest_preserves_palette_transparency(tmp_path: Path) -> None:
    """Palette PNG transparency is retained in the WebP output."""
    image = Image.new("P", (2, 2), color=1)
    image.putpalette([255, 0, 0, 0, 255, 0, 0, 0, 255] + [0] * (256 * 3 - 9))
    image.putpixel((0, 0), 0)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", transparency=0)
    archive = make_archive(
        tmp_path / "alpha.zip", {"photo.png": buffer.getvalue()}
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(archive)])

    assert result.exit_code == 0
    with Image.open(output / "alpha-photo.webp") as converted:
        assert converted.mode == "RGBA"
        assert converted.getpixel((0, 0))[3] == 0
        assert converted.getpixel((1, 1))[3] == 255


def test_ingest_preserves_grayscale_alpha(tmp_path: Path) -> None:
    """Grayscale+alpha PNG images remain transparent in WebP output."""
    image = Image.new("LA", (2, 2), color=(128, 0))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    archive = make_archive(
        tmp_path / "alpha.zip", {"photo.png": buffer.getvalue()}
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(archive)])

    assert result.exit_code == 0
    with Image.open(output / "alpha-photo.webp") as converted:
        assert converted.mode == "RGBA"
        assert converted.getpixel((0, 0))[3] == 0


def test_ingest_logs_progress(tmp_path: Path) -> None:
    """The CLI reports archive and conversion progress."""
    archive = make_archive(tmp_path / "log.zip", {"photo.jpg": make_image()})
    output = tmp_path / "webp"

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(archive)])

    assert result.exit_code == 0
    assert f"Reading archive {archive}" in result.output
    assert "Converting" in result.output
    assert "Wrote" in result.output
    assert "Processed 1 archive(s): 1 converted, 0 skipped, 0 failed." in result.output


def test_ingest_logs_timestamps(tmp_path: Path) -> None:
    """Log lines include timestamps, logger name, and level."""
    archive = make_archive(tmp_path / "log.zip", {"photo.jpg": make_image()})

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(tmp_path / "webp"), str(archive)]
    )

    assert result.exit_code == 0
    assert re.search(
        r"(?:^|\r)\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} - "
        r"microgallery\.ingest - INFO - Reading archive ",
        result.output,
    )


def test_ingest_converts_additional_standard_formats(tmp_path: Path) -> None:
    """PNG and TIFF archive members are converted as well."""
    archive = make_archive(
        tmp_path / "formats.zip",
        {
            "photo.png": make_image("PNG"),
            "scan.TIFF": make_image("TIFF"),
        },
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(archive)])

    assert result.exit_code == 0
    names = sorted(p.name for p in output.iterdir() if p.name != ".mgingest")
    assert names == ["formats-photo.webp", "formats-scan.webp"]


def test_ingest_dispatches_pdf_conversion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PDF members are decoded through the PDF loader."""
    decoded = Image.new("RGB", (4, 3), color=(10, 20, 30))
    converter = ImageConverter()
    monkeypatch.setattr(converter, "_load_pdf", lambda data: decoded)
    monkeypatch.setattr(
        "microgallery.ingest.ImageConverter", lambda quality, lossless=False, compression=4, resize=None, overwrite=False: converter
    )
    archive = make_archive(tmp_path / "document.zip", {"notes.PDF": b"%PDF-1.7"})
    output = tmp_path / "webp"

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(archive)])

    assert result.exit_code == 0
    assert (output / "document-notes.webp").is_file()


@pytest.mark.parametrize("extension", ["CR3", "NEF", "DNG", "HEIC"])
def test_ingest_dispatches_external_conversion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extension: str
) -> None:
    """RAW and HEIF members are decoded through the external-image loader."""
    decoded = Image.new("RGB", (4, 3), color=(10, 20, 30))
    converter = ImageConverter()
    monkeypatch.setattr(
        converter, "_load_external", lambda data, ext: (decoded, None)
    )
    monkeypatch.setattr(
        "microgallery.ingest.ImageConverter", lambda quality, lossless=False, compression=4, resize=None, overwrite=False: converter
    )
    archive = make_archive(tmp_path / "raw.zip", {f"IMG_0003.{extension}": b"raw data"})
    output = tmp_path / "webp"

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(archive)])

    assert result.exit_code == 0
    assert (output / "raw-IMG_0003.webp").is_file()


def test_ingest_reports_conversion_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Invalid CR3 data is reported and exits non-zero."""
    archive = make_archive(tmp_path / "broken.zip", {"broken.CR3": b"not raw"})

    def fail(data: bytes) -> Image.Image:
        raise ValueError("unsupported raw image")

    monkeypatch.setattr(
        "microgallery.ingest.ImageConverter",
        type(
            "FailingConverter",
            (),
            {
                "__init__": lambda self, quality=85, lossless=False, compression=4, resize=None, overwrite=False: None,
                "convert": lambda self, data, extension: fail(data),
            },
        ),
    )
    output = tmp_path / "webp"

    result = CliRunner().invoke(cli, ["ingest", "-o", str(output), str(archive)])

    assert result.exit_code != 0
    assert "Failed to convert" in result.output
    assert "unsupported raw image" in result.output
    assert [p for p in output.iterdir() if p.name != ".mgingest"] == []


def test_ingest_expands_archive_wildcards(tmp_path: Path) -> None:
    """Quoted archive glob patterns are expanded by the CLI."""
    make_archive(tmp_path / "pics-1-001.zip", {"first.jpg": make_image()})
    make_archive(tmp_path / "pics-1-002.zip", {"second.jpg": make_image()})
    output = tmp_path / "webp"

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(output), str(tmp_path / "pics-1-*.zip")]
    )

    assert result.exit_code == 0
    names = sorted(p.name for p in output.iterdir() if p.name != ".mgingest")
    assert names == [
        "pics-1-001-first.webp",
        "pics-1-002-second.webp",
    ]


def test_ingest_expands_home_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Archive patterns can start with ~ to refer to the user's home folder."""
    home = tmp_path / "home"
    downloads = home / "Downloads"
    downloads.mkdir(parents=True)
    make_archive(downloads / "pics-1-001.zip", {"photo.jpg": make_image()})
    output = tmp_path / "webp"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))

    result = CliRunner().invoke(
        cli,
        [
            "ingest",
            "-o",
            str(output),
            "~/Downloads/pics-1-*.zip",
        ],
    )

    assert result.exit_code == 0
    assert [p.name for p in output.iterdir() if p.name != ".mgingest"] == [
        "pics-1-001-photo.webp"
    ]


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell escaping")
def test_ingest_expands_escaped_space_in_home_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """POSIX shell-escaped spaces work together with a leading tilde."""
    home = tmp_path / "home"
    downloads = home / "Downloads"
    downloads.mkdir(parents=True)
    make_archive(
        downloads / "Beautiful pics-1-001.zip", {"photo.jpg": make_image()}
    )
    output = tmp_path / "webp"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))

    result = CliRunner().invoke(
        cli,
        [
            "ingest",
            "-o",
            str(output),
            "~/Downloads/Beautiful\\ pics-1-*.zip",
        ],
    )

    assert result.exit_code == 0
    assert [p.name for p in output.iterdir() if p.name != ".mgingest"] == [
        "Beautiful pics-1-001-photo.webp"
    ]


def test_ingest_rejects_unmatched_archive_pattern(tmp_path: Path) -> None:
    """An archive pattern without matches produces a clear error."""
    result = CliRunner().invoke(
        cli,
        ["ingest", "-o", str(tmp_path / "webp"), str(tmp_path / "missing-*.zip")],
    )

    assert result.exit_code != 0
    assert "no input files or folders match" in result.output


def test_ingest_rejects_invalid_archive(tmp_path: Path) -> None:
    """A non-ZIP input archive produces a clear error."""
    archive = tmp_path / "invalid.zip"
    archive.write_bytes(b"not a zip archive")

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(tmp_path / "webp"), str(archive)]
    )

    assert result.exit_code != 0
    assert "cannot read archive" in result.output
