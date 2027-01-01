"""Ingest images from ZIP archives into a WebP folder."""

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps

IMAGE_EXTENSIONS = frozenset({".cr3", ".jpeg", ".jpg"})


class IngestError(Exception):
    """Raised when an input archive cannot be processed."""


class ImageConversionError(Exception):
    """Raised when an image cannot be converted to WebP."""


@dataclass(frozen=True)
class IngestFailure:
    """A source image that could not be converted."""

    source: str
    reason: str


@dataclass
class IngestReport:
    """Result of an ingest run."""

    converted: list[Path] = field(default_factory=list)
    failures: list[IngestFailure] = field(default_factory=list)


class ImageConverter:
    """Convert JPG and CR3 image data to WebP."""

    def __init__(self, quality: int = 85) -> None:
        self.quality = quality

    def convert(self, data: bytes, extension: str) -> bytes:
        """Return WebP bytes for an image with the given extension."""
        if extension.lower() == ".cr3":
            image = self._load_raw(data)
        else:
            image = self._load_standard(data)
        return self._encode_webp(image)

    @staticmethod
    def _load_standard(data: bytes) -> Image.Image:
        """Decode a JPEG image and apply its EXIF orientation."""
        try:
            with Image.open(io.BytesIO(data)) as image:
                image.load()
                normalized = ImageOps.exif_transpose(image)
                return normalized.copy()
        except Exception as exc:
            raise ImageConversionError(f"cannot decode image: {exc}") from exc

    def _load_raw(self, data: bytes) -> Image.Image:
        """Decode CR3 data with rawpy, macOS sips, or ImageMagick."""
        with tempfile.TemporaryDirectory(prefix="microgallery-") as tmp:
            source = Path(tmp) / "source.cr3"
            source.write_bytes(data)
            workdir = Path(tmp)

            # Raw decoders are tried from the most portable option to system tools.
            loaders = (
                self._load_raw_with_rawpy,
                self._load_raw_with_sips,
                self._load_raw_with_imagemagick,
            )
            errors: list[str] = []
            for loader in loaders:
                try:
                    return loader(source, workdir)
                except Exception as exc:
                    errors.append(f"{loader.__name__}: {exc}")
            raise ImageConversionError(f"cannot decode CR3 image ({'; '.join(errors)})")

    @staticmethod
    def _load_raw_with_rawpy(source: Path, _workdir: Path) -> Image.Image:
        """Decode a CR3 file using rawpy when installed."""
        try:
            import rawpy  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("rawpy is not installed") from exc
        with rawpy.imread(str(source)) as raw:
            return Image.fromarray(raw.postprocess())

    @staticmethod
    def _load_raw_with_sips(source: Path, workdir: Path) -> Image.Image:
        """Decode a CR3 file with the macOS sips utility."""
        executable = shutil.which("sips")
        if executable is None:
            raise RuntimeError("sips is not available")
        target = workdir / "sips.png"
        _run_command(
            [executable, "-s", "format", "png", str(source), "--out", str(target)]
        )
        return _open_generated_image(target)

    @staticmethod
    def _load_raw_with_imagemagick(source: Path, workdir: Path) -> Image.Image:
        """Decode a CR3 file with ImageMagick."""
        executable = shutil.which("magick") or shutil.which("convert")
        if executable is None:
            raise RuntimeError("ImageMagick is not available")
        target = workdir / "imagemagick.png"
        _run_command([executable, str(source), str(target)])
        return _open_generated_image(target)

    def _encode_webp(self, image: Image.Image) -> bytes:
        """Encode a decoded image as WebP bytes."""
        if image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGB")
        buffer = io.BytesIO()
        try:
            image.save(buffer, format="WEBP", quality=self.quality)
        except Exception as exc:
            raise ImageConversionError(f"cannot encode WebP image: {exc}") from exc
        return buffer.getvalue()


def ingest_archives(
    archives: Sequence[Path], output_dir: Path, quality: int = 85
) -> IngestReport:
    """Extract images from ZIP archives and convert them to WebP."""
    converter = ImageConverter(quality=quality)
    report = IngestReport()
    output_dir.mkdir(parents=True, exist_ok=True)
    used_stems: set[str] = set()

    for archive in archives:
        try:
            with zipfile.ZipFile(archive) as bundle:
                members = sorted(bundle.infolist(), key=lambda item: item.filename)
                for member in members:
                    if not _is_candidate(member):
                        continue
                    source = f"{archive}:{member.filename}"
                    try:
                        data = bundle.read(member)
                        content = converter.convert(
                            data, Path(member.filename).suffix.lower()
                        )
                        stem = _unique_stem(Path(member.filename).stem, used_stems)
                        target = output_dir / f"{stem}.webp"
                        target.write_bytes(content)
                        report.converted.append(target)
                    except Exception as exc:
                        report.failures.append(IngestFailure(source, str(exc)))
        except (OSError, zipfile.BadZipFile) as exc:
            raise IngestError(f"cannot read archive {archive}: {exc}") from exc
    return report


def _is_candidate(member: zipfile.ZipInfo) -> bool:
    """Return whether a ZIP member is an image that should be ingested."""
    if member.is_dir():
        return False
    path = Path(member.filename)
    if "__MACOSX" in path.parts or path.name.startswith("."):
        return False
    return path.suffix.lower() in IMAGE_EXTENSIONS


def _unique_stem(stem: str, used: set[str]) -> str:
    """Return a case-insensitive unique output stem."""
    base = stem.strip() or "image"
    candidate = base
    counter = 2
    while candidate.casefold() in used:
        candidate = f"{base}-{counter}"
        counter += 1
    used.add(candidate.casefold())
    return candidate


def _run_command(command: list[str]) -> None:
    """Run an external decoder command and report its failure output."""
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or str(exc)).strip()
        raise RuntimeError(detail) from exc


def _open_generated_image(path: Path) -> Image.Image:
    """Load an image produced by an external decoder."""
    if not path.is_file():
        raise RuntimeError(f"decoder did not create {path.name}")
    try:
        with Image.open(path) as image:
            image.load()
            return image.copy()
    except Exception as exc:
        raise RuntimeError(f"cannot open decoded image: {exc}") from exc
