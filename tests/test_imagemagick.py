"""Tests for the single-step ImageMagick resize and WebP conversion path."""

import io
from pathlib import Path

import pytest
from PIL import Image

from microgallery.ingest import ImageConverter
from microgallery.resize import ResizeSpec


def make_webp() -> bytes:
    """Create a small WebP payload."""
    image = Image.new("RGB", (8, 6), color=(20, 30, 40))
    buffer = io.BytesIO()
    image.save(buffer, format="WEBP")
    return buffer.getvalue()


def test_external_conversion_uses_single_step_imagemagick(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """RAW and HEIF images are resized and encoded in one ImageMagick call."""
    webp = make_webp()
    converter = ImageConverter(
        quality=70,
        lossless=True,
        compression=6,
        resize=ResizeSpec.parse("1024x"),
    )
    commands: list[list[str]] = []

    def fake_run(command: list[str]) -> str:
        commands.append(command)
        Path(command[-1]).write_bytes(webp)
        return ""

    def must_not_run(*args: object, **kwargs: object) -> object:
        raise AssertionError("fallback conversion should not run")

    monkeypatch.setattr(
        "microgallery.ingest.shutil.which",
        lambda name: "/usr/bin/magick" if name == "magick" else None,
    )
    monkeypatch.setattr(
        ImageConverter, "_run_command", staticmethod(fake_run)
    )
    monkeypatch.setattr(converter, "_encode_webp", must_not_run)
    monkeypatch.setattr(converter, "_load_external", must_not_run)

    result = converter.convert(b"raw data", ".cr3")

    assert result == webp
    assert len(commands) == 1
    command = commands[0]
    assert command[0] == "/usr/bin/magick"
    assert command[1].endswith("source.cr3")
    assert "-auto-orient" in command
    assert command[command.index("-resize") + 1] == "1024x>"
    assert command[command.index("-quality") + 1] == "70"
    assert "webp:lossless=true" in command
    assert "webp:method=6" in command
    assert command[-1].endswith("output.webp")


def test_external_conversion_falls_back_when_imagemagick_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed ImageMagick call falls back to the decode-then-encode path."""
    converter = ImageConverter(resize=ResizeSpec.parse("50%"))
    commands: list[list[str]] = []
    decoded = Image.new("RGB", (10, 6), color=(20, 30, 40))

    def fake_run(command: list[str]) -> str:
        commands.append(command)
        raise RuntimeError("cannot decode input")

    monkeypatch.setattr(
        "microgallery.ingest.shutil.which",
        lambda name: "/usr/bin/magick" if name == "magick" else None,
    )
    monkeypatch.setattr(
        ImageConverter, "_run_command", staticmethod(fake_run)
    )
    monkeypatch.setattr(
        converter, "_load_external", lambda data, ext: (decoded, None)
    )

    output = converter.convert(b"broken raw", ".cr3")

    assert len(commands) == 1
    with Image.open(io.BytesIO(output)) as image:
        assert image.format == "WEBP"
        assert image.size == (5, 3)


def test_imagemagick_webp_command_defaults_without_resize() -> None:
    """Default lossy conversion omits resize and lossless defines."""
    converter = ImageConverter()
    command = converter.imagemagick_webp_command(
        "/usr/bin/magick",
        Path("input.cr3"),
        Path("output.webp"),
    )

    assert "-resize" not in command
    assert "webp:lossless=true" not in command
    assert "webp:method=4" in command
    assert command[-1] == "output.webp"
