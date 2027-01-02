"""Tests for the optional pyvips/libvips conversion backend."""

import io
from pathlib import Path

import pytest
from PIL import Image

from microgallery.ingest import ImageConverter, PyvipsBackend
from microgallery.resize import ResizeSpec


def make_image(image_format: str = "JPEG") -> bytes:
    """Create a small image in memory."""
    image = Image.new("RGB", (40, 20), color=(120, 80, 40))
    buffer = io.BytesIO()
    image.save(buffer, format=image_format)
    return buffer.getvalue()


class FakeImage:
    """Minimal pyvips image stand-in recording WebP save options."""

    def __init__(self, width: int = 40, height: int = 20) -> None:
        self.width = width
        self.height = height
        self.options: dict[str, object] = {}

    def webpsave_buffer(self, **kwargs: object) -> bytes:
        """Record encoder options and return marker WebP bytes."""
        self.options = kwargs
        return b"fake-webp"


class FakePyvips:
    """Minimal pyvips module stand-in."""

    def __init__(self) -> None:
        self.loads: list[tuple[str, dict[str, object]]] = []
        self.thumbnails: list[tuple[str, int, dict[str, object]]] = []
        self.images: list[FakeImage] = []
        self.fail_load = False

    def image(self) -> FakeImage:
        """Create a fake image tracked by this module."""
        image = FakeImage()
        self.images.append(image)
        return image

    def make_image_module(self) -> object:
        """Return an object mimicking ``pyvips.Image``."""
        outer = self

        class Image:
            @staticmethod
            def new_from_file(path: str, **kwargs: object) -> FakeImage:
                outer.loads.append((path, kwargs))
                if outer.fail_load:
                    raise RuntimeError("no loader for this file format")
                return outer.image()

            @staticmethod
            def thumbnail(
                path: str,
                width: int,
                height: int = 0,
                **kwargs: object,
            ) -> FakeImage:
                outer.thumbnails.append(
                    (path, width, {"height": height, **kwargs})
                )
                return outer.image()

        return Image


def install_fake_pyvips(backend: PyvipsBackend) -> tuple[FakePyvips, object]:
    """Inject a fake pyvips module into a PyvipsBackend."""
    fake = FakePyvips()
    fake.Image = fake.make_image_module()
    backend.module = fake
    backend.module_checked = True
    return fake, fake.Image


def test_pyvips_backend_is_preferred(monkeypatch: pytest.MonkeyPatch) -> None:
    """ImageConverter tries pyvips before ImageMagick or Pillow."""
    converter = ImageConverter(quality=70, lossless=True, compression=6)
    captured: dict[str, object] = {}

    def fake_convert(data: bytes, extension: str) -> bytes:
        captured["data"] = data
        captured["extension"] = extension
        return b"pyvips-webp"

    def must_not_run(*args: object, **kwargs: object) -> object:
        raise AssertionError("fallback backend should not run")

    monkeypatch.setattr(converter.pyvips, "convert", fake_convert)
    monkeypatch.setattr(converter, "_encode_webp", must_not_run)
    monkeypatch.setattr(converter, "convert_external_with_imagemagick", must_not_run)

    result = converter.convert(b"image data", ".CR3")

    assert result == b"pyvips-webp"
    assert captured == {"data": b"image data", "extension": ".cr3"}
    assert converter.last_backend == "pyvips"


def test_pyvips_backend_resizes_and_encodes_with_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pyvips backend resizes to exact dimensions and passes WebP options."""
    backend = PyvipsBackend(
        quality=70,
        lossless=True,
        compression=6,
        resize=ResizeSpec.parse("50%"),
    )
    fake, _ = install_fake_pyvips(backend)

    result = backend.convert(make_image(), ".png")

    assert result == b"fake-webp"
    assert len(fake.loads) == 1
    source, load_options = fake.loads[0]
    assert source.endswith("source.png")
    assert load_options == {"access": "sequential", "autorotate": True}
    assert len(fake.thumbnails) == 1
    _, width, thumbnail_options = fake.thumbnails[0]
    assert width == 20
    assert thumbnail_options == {"height": 10, "size": "force"}
    assert fake.images[-1].options == {
        "Q": 70,
        "lossless": True,
        "effort": 6,
    }
    assert not Path(source).exists()


def test_pyvips_backend_returns_none_on_load_failure() -> None:
    """pyvips failures return None so the caller can fall back."""
    backend = PyvipsBackend()
    fake, _ = install_fake_pyvips(backend)
    fake.fail_load = True

    assert backend.convert(b"not an image", ".jpg") is None


def test_pyvips_backend_skips_pdf() -> None:
    """PDF handling remains with pdf2image rather than pyvips."""
    backend = PyvipsBackend()
    fake, _ = install_fake_pyvips(backend)

    assert backend.convert(b"%PDF-1.7", ".pdf") is None
    assert fake.loads == []


def test_pyvips_backend_falls_back_to_pillow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ImageConverter falls back to Pillow when pyvips cannot decode input."""
    converter = ImageConverter()
    backend = converter.pyvips
    fake, _ = install_fake_pyvips(backend)
    fake.fail_load = True

    result = converter.convert(make_image("PNG"), ".png")

    with Image.open(io.BytesIO(result)) as image:
        assert image.format == "WEBP"


def test_pyvips_real_conversion_when_available() -> None:
    """Exercise the real pyvips backend."""
    pytest.importorskip("pyvips")
    backend = PyvipsBackend(
        quality=70,
        resize=ResizeSpec.parse("50%"),
    )

    result = backend.convert(make_image(), ".png")

    assert result is not None
    with Image.open(io.BytesIO(result)) as image:
        assert image.format == "WEBP"
        assert image.size == (20, 10)


def test_converter_records_imagemagick_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """External ImageMagick conversion reports the imagemagick backend."""
    converter = ImageConverter()
    monkeypatch.setattr(converter.pyvips, "convert", lambda data, ext: None)
    monkeypatch.setattr(
        converter,
        "convert_external_with_imagemagick",
        lambda data, ext: b"magick-webp",
    )

    result = converter.convert(b"raw", ".cr3")

    assert result == b"magick-webp"
    assert converter.last_backend == "imagemagick"


def test_converter_records_pillow_and_decoder_backends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fallback conversion reports Pillow and the external decoder used."""
    converter = ImageConverter()
    monkeypatch.setattr(converter.pyvips, "convert", lambda data, ext: None)
    monkeypatch.setattr(
        converter, "_encode_webp", lambda image: b"pillow-webp"
    )
    image = Image.new("RGB", (4, 3))

    monkeypatch.setattr(
        converter, "_load_standard", lambda data, ext: (image, None)
    )
    assert converter.convert(b"png", ".png") == b"pillow-webp"
    assert converter.last_backend == "pillow"

    monkeypatch.setattr(
        converter,
        "convert_external_with_imagemagick",
        lambda data, ext: None,
    )

    def rawpy(source: Path, workdir: Path) -> tuple[Image.Image, None]:
        return image, None

    def unavailable(
        source: Path, workdir: Path
    ) -> tuple[Image.Image, None]:
        raise RuntimeError("unavailable")

    monkeypatch.setattr(
        converter, "_load_external_with_rawpy", rawpy
    )
    monkeypatch.setattr(
        converter, "_load_external_with_sips", unavailable
    )
    monkeypatch.setattr(
        converter, "_load_external_with_imagemagick", unavailable
    )
    assert converter.convert(b"raw", ".cr3") == b"pillow-webp"
    assert converter.last_backend == "rawpy+pillow"


def test_ingest_logs_pyvips_backend(tmp_path: Path) -> None:
    """Successful ingest logs identify pyvips as the conversion backend."""
    import zipfile

    from click.testing import CliRunner

    from microgallery.cli import cli

    archive = tmp_path / "pics.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("photo.jpg", make_image())

    result = CliRunner().invoke(
        cli, ["ingest", "-o", str(tmp_path / "webp"), str(archive)]
    )

    assert result.exit_code == 0, result.output
    assert "Converting " in result.output
    assert "using pyvips" in result.output
