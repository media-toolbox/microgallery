"""Ingest images from folders and archives into a WebP folder."""

from __future__ import annotations

import bz2
import gzip
import io
import logging
import lzma
import math
import os
import shutil
import subprocess
import tarfile
import tempfile
import threading
import zipfile
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

from PIL import ExifTags, Image, ImageOps

from .resize import ResizeSpec

logger = logging.getLogger(__name__)

STANDARD_IMAGE_EXTENSIONS = frozenset(
    {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
)
RAW_IMAGE_EXTENSIONS = frozenset(
    {
        ".3fr",
        ".arw",
        ".cr2",
        ".cr3",
        ".crw",
        ".dcr",
        ".dng",
        ".erf",
        ".fff",
        ".iiq",
        ".kdc",
        ".mef",
        ".mos",
        ".mrw",
        ".nef",
        ".nrw",
        ".orf",
        ".pef",
        ".raf",
        ".raw",
        ".rw2",
        ".rwl",
        ".sr2",
        ".srf",
        ".srw",
        ".x3f",
    }
)
EXTERNAL_IMAGE_EXTENSIONS = RAW_IMAGE_EXTENSIONS | {".heic", ".heif"}
PDF_EXTENSIONS = frozenset({".pdf"})
IMAGE_EXTENSIONS = (
    STANDARD_IMAGE_EXTENSIONS | EXTERNAL_IMAGE_EXTENSIONS | PDF_EXTENSIONS
)


class IngestError(Exception):
    """Raised when an input archive or folder cannot be processed."""


class ImageConversionError(Exception):
    """Raised when an image cannot be converted to WebP."""


class DecoderUnavailableError(RuntimeError):
    """Raised when an external decoder lacks the required format support."""


class DecoderCapabilities:
    """Track per-format support for an external decoder."""

    def __init__(self) -> None:
        self._unsupported_formats: set[str] = set()

    def is_supported(self, extension: str) -> bool:
        """Return whether the decoder should be tried for this extension."""
        return extension.lower() not in self._unsupported_formats

    def record_success(self, extension: str) -> None:
        """Clear a previous unsupported result for the extension."""
        self._unsupported_formats.discard(extension.lower())

    def record_unavailable(self, extension: str) -> None:
        """Mark an extension as unsupported by the decoder."""
        self._unsupported_formats.add(extension.lower())


@dataclass(frozen=True)
class IngestFailure:
    """A source image that could not be converted."""

    source: str
    reason: str


@dataclass(frozen=True)
class IngestArtifact:
    """Provenance metadata for one output image."""

    source: str
    target: Path
    input_size_bytes: int
    output_size_bytes: int
    backend: str | None = None
    backfilled: bool = False


@dataclass
class IngestReport:
    """Result of an ingest run."""

    converted: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)
    failures: list[IngestFailure] = field(default_factory=list)
    artifacts: list[IngestArtifact] = field(default_factory=list)
    archive_count: int = 0
    planned: int = 0
    dry_run: bool = False


class PyvipsBackend:
    """Optional resize and WebP conversion backend using libvips via pyvips."""

    def __init__(
        self,
        quality: int = 85,
        lossless: bool = False,
        compression: int = 4,
        resize: ResizeSpec | None = None,
    ) -> None:
        self.quality = quality
        self.lossless = lossless
        self.compression = compression
        self.resize = resize
        self.module: Any | None = None
        self.module_checked = False

    def import_module(self) -> Any | None:
        """Import pyvips once when it is installed and usable."""
        if not self.module_checked:
            self.module_checked = True
            try:
                import pyvips  # type: ignore[import-not-found]
            except (ImportError, OSError):
                self.module = None
            else:
                self.module = pyvips
        return self.module

    def convert(self, data: bytes, extension: str) -> bytes | None:
        """Resize and encode an image with libvips, or return ``None``."""
        ext = extension.lower()
        if ext in PDF_EXTENSIONS:
            return None
        pyvips = self.import_module()
        if pyvips is None:
            return None
        with tempfile.TemporaryDirectory(prefix="microgallery-") as tmp:
            source = Path(tmp) / f"source{ext}"
            source.write_bytes(data)
            try:
                image = pyvips.Image.new_from_file(
                    str(source), access="sequential", autorotate=True
                )
                if self.resize is not None:
                    target = self.resize.target_size(
                        (image.width, image.height)
                    )
                    if target != (image.width, image.height):
                        image = pyvips.Image.thumbnail(
                            str(source),
                            target[0],
                            height=target[1],
                            size="force",
                        )
                content = image.webpsave_buffer(
                    Q=self.quality,
                    lossless=self.lossless,
                    effort=self.compression,
                )
            except Exception as exc:
                logger.debug(
                    "pyvips could not convert %s image: %s", ext, exc
                )
                return None
            return bytes(content)


class ImageConverter:
    """Convert supported image data to WebP."""

    def __init__(
        self,
        quality: int = 85,
        lossless: bool = False,
        compression: int = 4,
        resize: ResizeSpec | None = None,
    ) -> None:
        self.quality = quality
        self.lossless = lossless
        self.compression = compression
        self.resize = resize
        self.pyvips = PyvipsBackend(
            quality=quality,
            lossless=lossless,
            compression=compression,
            resize=resize,
        )
        self._imagemagick_capabilities = DecoderCapabilities()
        self._last_external_decoder: str | None = None
        self.last_backend: str | None = None

    def convert(self, data: bytes, extension: str) -> bytes:
        """Return WebP bytes for an image with the given extension.

        The name of the backend used for the conversion is stored in
        ``last_backend`` for logging.
        """
        ext = extension.lower()
        self.last_backend = None
        encoded = self.pyvips.convert(data, ext)
        if encoded is not None:
            self.last_backend = "pyvips"
            return encoded
        resized_target: tuple[int, int] | None = None
        if ext in PDF_EXTENSIONS:
            image = self._load_pdf(data)
            backend = "pdf2image+pillow"
        elif ext in EXTERNAL_IMAGE_EXTENSIONS:
            encoded = self.convert_external_with_imagemagick(data, ext)
            if encoded is not None:
                self.last_backend = "imagemagick"
                return encoded
            self._last_external_decoder = None
            image, resized_target = self._load_external(data, ext)
            decoder = self._last_external_decoder
            backend = f"{decoder}+pillow" if decoder else "pillow"
        else:
            image, resized_target = self._load_standard(data, ext)
            backend = "pillow"
        image = self._normalize_orientation(image)
        if self.resize is not None:
            if resized_target is not None:
                if image.size != resized_target:
                    image = image.resize(
                        resized_target, Image.Resampling.LANCZOS
                    )
            else:
                image = self.resize.apply(image)
        content = self._encode_webp(image)
        self.last_backend = backend
        return content

    def convert_external_with_imagemagick(
        self, data: bytes, extension: str
    ) -> bytes | None:
        """Resize and encode a RAW or HEIF image in one ImageMagick call.

        Returns WebP bytes, or ``None`` when ImageMagick is unavailable or
        cannot handle the input so callers can fall back to the older
        decode-then-encode pipeline.
        """
        ext = extension.lower()
        if not self._imagemagick_capabilities.is_supported(ext):
            return None
        executable = shutil.which("magick") or shutil.which("convert")
        if executable is None:
            return None
        with tempfile.TemporaryDirectory(prefix="microgallery-") as tmp:
            source = Path(tmp) / f"source{ext}"
            target = Path(tmp) / "output.webp"
            source.write_bytes(data)
            command = self.imagemagick_webp_command(
                executable, source, target
            )
            try:
                self._run_command(command)
            except RuntimeError as exc:
                if self._is_decoder_unavailable(exc):
                    self._imagemagick_capabilities.record_unavailable(ext)
                return None
            if not target.is_file():
                return None
            content = target.read_bytes()
            self._imagemagick_capabilities.record_success(ext)
            return content

    def imagemagick_webp_command(
        self, executable: str, source: Path, target: Path
    ) -> list[str]:
        """Build a single-step resize and WebP conversion command."""
        command = [executable, str(source), "-auto-orient"]
        if self.resize is not None:
            command.extend(["-resize", self.resize.imagemagick_geometry()])
        command.extend(["-quality", str(self.quality)])
        if self.lossless:
            command.extend(["-define", "webp:lossless=true"])
        command.extend(
            ["-define", f"webp:method={self.compression}", str(target)]
        )
        return command

    def _load_standard(
        self, data: bytes, extension: str
    ) -> tuple[Image.Image, tuple[int, int] | None]:
        """Decode a standard image, drafting JPEGs when resizing."""
        try:
            with Image.open(io.BytesIO(data)) as image:
                resized_target = self._draft_jpeg(image, extension)
                image.load()
                return image, resized_target
        except Exception as exc:
            raise ImageConversionError(f"cannot decode image: {exc}") from exc

    def _draft_jpeg(
        self, image: Image.Image, extension: str
    ) -> tuple[int, int] | None:
        """Ask the JPEG decoder for a smaller decode when resizing."""
        if self.resize is None or extension not in {".jpg", ".jpeg"}:
            return None
        orientation = image.getexif().get(ExifTags.Base.Orientation, 1)
        width, height = image.size
        swapped = orientation in {5, 6, 7, 8}
        oriented_size = (height, width) if swapped else (width, height)
        target = self.resize.target_size(oriented_size)
        if target[0] >= oriented_size[0] and target[1] >= oriented_size[1]:
            return None
        draft_size = (target[1], target[0]) if swapped else target
        image.draft("RGB", draft_size)
        return target

    @staticmethod
    def _normalize_orientation(image: Image.Image) -> Image.Image:
        """Apply EXIF orientation so decoded pixels are upright."""
        try:
            orientation = image.getexif().get(ExifTags.Base.Orientation, 1)
            if orientation == 1:
                return image
            transposed = ImageOps.exif_transpose(image)
            return transposed if transposed is not None else image
        except Exception as exc:
            raise ImageConversionError(
                f"cannot normalize image orientation: {exc}"
            ) from exc

    def _load_pdf(self, data: bytes) -> Image.Image:
        """Decode the first page of a PDF file.

        The first-page PDF handling follows gallery-maker's fix_images()
        implementation (https://github.com/vedranaa/gallery_maker).
        """
        with tempfile.TemporaryDirectory(prefix="microgallery-") as tmp:
            source = Path(tmp) / "source.pdf"
            source.write_bytes(data)
            try:
                from pdf2image import convert_from_path
            except ImportError as exc:
                raise ImageConversionError(
                    "PDF support requires the pdf2image package"
                ) from exc
            try:
                pages = convert_from_path(
                    str(source), first_page=1, last_page=1
                )
            except Exception as exc:
                raise ImageConversionError(
                    f"cannot decode PDF image: {exc}"
                ) from exc
            if not pages:
                raise ImageConversionError("PDF contains no pages")
            return pages[0]

    def _load_external(
        self, data: bytes, extension: str
    ) -> tuple[Image.Image, tuple[int, int] | None]:
        """Decode RAW or HEIF data with an available external decoder."""
        with tempfile.TemporaryDirectory(prefix="microgallery-") as tmp:
            source = Path(tmp) / f"source{extension}"
            source.write_bytes(data)
            workdir = Path(tmp)

            # Prefer ImageMagick for pixel limits after a successful probe.
            prefer_imagemagick = (
                self.resize is not None
                and self.resize.percent is None
                and self._imagemagick_capabilities.is_supported(extension)
            )
            if prefer_imagemagick:
                loaders = (
                    self._load_external_with_rawpy,
                    self._load_external_with_imagemagick,
                    self._load_external_with_sips,
                )
            else:
                loaders = (
                    self._load_external_with_rawpy,
                    self._load_external_with_sips,
                    self._load_external_with_imagemagick,
                )
            errors: list[str] = []
            for loader in loaders:
                try:
                    result = loader(source, workdir)
                except Exception as exc:
                    if (
                        loader == self._load_external_with_imagemagick
                        and isinstance(exc, DecoderUnavailableError)
                    ):
                        self._imagemagick_capabilities.record_unavailable(
                            extension
                        )
                    errors.append(f"{loader.__name__}: {exc}")
                    continue
                if loader == self._load_external_with_imagemagick:
                    self._imagemagick_capabilities.record_success(extension)
                self._last_external_decoder = self.external_decoder_name(
                    loader
                )
                return result
            label = extension.lstrip(".").upper()
            raise ImageConversionError(
                f"cannot decode {label} image ({'; '.join(errors)})"
            )

    @staticmethod
    def external_decoder_name(loader: object) -> str:
        """Return a short decoder name for an external loader callable."""
        name = getattr(loader, "__name__", "external")
        prefix = "_load_external_with_"
        return name[len(prefix) :] if name.startswith(prefix) else name

    def _load_external_with_rawpy(
        self, source: Path, _workdir: Path
    ) -> tuple[Image.Image, tuple[int, int] | None]:
        """Decode a RAW file using rawpy when installed."""
        try:
            import rawpy  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("rawpy is not installed") from exc
        with rawpy.imread(str(source)) as raw:
            if self._raw_use_half_size(raw) and self.resize is not None:
                image = Image.fromarray(raw.postprocess(half_size=True))
                original_size = self._raw_original_size(raw, image.size)
                return image, self.resize.target_size(original_size)
            return Image.fromarray(raw.postprocess()), None

    def _raw_use_half_size(self, raw: object) -> bool:
        """Return whether half-size raw decoding still covers the target."""
        if self.resize is None:
            return False
        sizes = getattr(raw, "sizes", None)
        width = int(getattr(sizes, "iwidth", 0) or 0)
        height = int(getattr(sizes, "iheight", 0) or 0)
        if width > 0 and height > 0:
            flip = int(getattr(sizes, "flip", 0) or 0)
            original = (height, width) if flip & 4 else (width, height)
            target = self.resize.target_size(original)
            return (
                target[0] <= original[0] // 2
                and target[1] <= original[1] // 2
            )
        return self.resize.percent is not None and self.resize.percent <= 50

    @staticmethod
    def _raw_original_size(
        raw: object, decoded_size: tuple[int, int]
    ) -> tuple[int, int]:
        """Return full-resolution dimensions for a half-size rawpy image."""
        sizes = getattr(raw, "sizes", None)
        width = int(getattr(sizes, "iwidth", 0) or 0)
        height = int(getattr(sizes, "iheight", 0) or 0)
        if width > 0 and height > 0:
            for candidate in ((width, height), (height, width)):
                ceiled = ((candidate[0] + 1) // 2, (candidate[1] + 1) // 2)
                floored = (candidate[0] // 2, candidate[1] // 2)
                if decoded_size in (ceiled, floored):
                    return candidate
        return (decoded_size[0] * 2, decoded_size[1] * 2)

    def _load_external_with_sips(
        self, source: Path, workdir: Path
    ) -> tuple[Image.Image, tuple[int, int] | None]:
        """Decode a RAW or HEIF file with the macOS sips utility."""
        executable = shutil.which("sips")
        if executable is None:
            raise RuntimeError("sips is not available")
        target = workdir / "sips.png"
        command = [executable, "-s", "format", "png"]
        dimensions: tuple[int, int] | None = None
        if self.resize is not None:
            try:
                dimensions = self._sips_dimensions(executable, source)
            except RuntimeError:
                dimensions = None
            if dimensions is not None:
                target_size = self._sips_resample_size(dimensions)
                if target_size != dimensions:
                    command.extend(
                        [
                            "--resampleHeightWidth",
                            str(target_size[1]),
                            str(target_size[0]),
                        ]
                    )
        command.extend([str(source), "--out", str(target)])
        ImageConverter._run_command(command)
        image = ImageConverter._open_generated_image(target)
        if dimensions is not None and self.resize is not None:
            orientation = image.getexif().get(ExifTags.Base.Orientation, 1)
            swapped = orientation in {5, 6, 7, 8}
            oriented_size = (
                (dimensions[1], dimensions[0]) if swapped else dimensions
            )
            return image, self.resize.target_size(oriented_size)
        return image, None

    def _sips_resample_size(
        self, dimensions: tuple[int, int]
    ) -> tuple[int, int]:
        """Return an orientation-safe sips resample size."""
        if self.resize is None:
            return dimensions
        if self.resize.percent is not None:
            return self.resize.target_size(dimensions)
        scale = max(
            self.resize.scale_for(dimensions),
            self.resize.scale_for((dimensions[1], dimensions[0])),
        )
        if scale >= 1.0:
            return dimensions
        return (
            max(1, round(dimensions[0] * scale)),
            max(1, round(dimensions[1] * scale)),
        )

    @staticmethod
    def _sips_dimensions(
        executable: str, source: Path
    ) -> tuple[int, int] | None:
        """Read the original pixel dimensions reported by sips."""
        output = ImageConverter._run_command(
            [executable, "-g", "pixelWidth", "-g", "pixelHeight", str(source)]
        )
        width = 0
        height = 0
        for line in output.splitlines():
            key, separator, value = line.partition(":")
            if not separator:
                continue
            try:
                number = int(value.strip())
            except ValueError:
                continue
            if key.strip() == "pixelWidth":
                width = number
            elif key.strip() == "pixelHeight":
                height = number
        if width > 0 and height > 0:
            return (width, height)
        return None

    def _load_external_with_imagemagick(
        self, source: Path, workdir: Path
    ) -> tuple[Image.Image, tuple[int, int] | None]:
        """Decode a RAW or HEIF file with ImageMagick."""
        executable = shutil.which("magick") or shutil.which("convert")
        if executable is None:
            raise DecoderUnavailableError("ImageMagick is not available")
        target = workdir / "imagemagick.png"
        original_size: tuple[int, int] | None = None
        if self.resize is not None:
            try:
                original_size = self._imagemagick_dimensions(executable, source)
            except DecoderUnavailableError:
                raise
            except RuntimeError as exc:
                if self._is_decoder_unavailable(exc):
                    raise DecoderUnavailableError(str(exc)) from exc
                original_size = None
        command = [executable, str(source), "-auto-orient"]
        if self.resize is not None:
            command.extend(["-resize", self.resize.imagemagick_geometry()])
        command.append(str(target))
        try:
            ImageConverter._run_command(command)
        except RuntimeError as exc:
            if self._is_decoder_unavailable(exc):
                raise DecoderUnavailableError(str(exc)) from exc
            raise
        image = ImageConverter._open_generated_image(target)
        if self.resize is not None:
            if original_size is not None:
                return image, self.resize.target_size(original_size)
            return image, image.size
        return image, None

    @staticmethod
    def _is_decoder_unavailable(exc: Exception) -> bool:
        """Return whether an external decoder error indicates missing support."""
        detail = str(exc).lower()
        return any(
            marker in detail
            for marker in (
                "no decode delegate",
                "unsupported image format",
                "not authorized",
            )
        )

    @staticmethod
    def _imagemagick_dimensions(
        executable: str, source: Path
    ) -> tuple[int, int] | None:
        """Read auto-oriented dimensions with ImageMagick metadata probing."""
        output = ImageConverter._run_command(
            [
                executable,
                "-ping",
                str(source),
                "-format",
                "%w %h %[orientation]",
                "info:",
            ]
        )
        parts = output.strip().split()
        if len(parts) >= 2:
            try:
                width = int(parts[0])
                height = int(parts[1])
            except ValueError:
                return None
            orientation = parts[2] if len(parts) >= 3 else "Undefined"
            if orientation in {
                "LeftTop",
                "RightTop",
                "RightBottom",
                "LeftBottom",
            }:
                width, height = height, width
            return (width, height)
        return None

    def _encode_webp(self, image: Image.Image) -> bytes:
        """Encode a decoded image as WebP bytes."""
        if image.mode not in ("RGB", "RGBA"):
            has_alpha = (
                image.mode in ("LA", "PA", "La", "RGBa")
                or "transparency" in image.info
            )
            image = image.convert("RGBA" if has_alpha else "RGB")
        buffer = io.BytesIO()
        try:
            image.save(
                buffer,
                format="WEBP",
                quality=self.quality,
                lossless=self.lossless,
                method=self.compression,
            )
        except Exception as exc:
            raise ImageConversionError(f"cannot encode WebP image: {exc}") from exc
        return buffer.getvalue()

    @staticmethod
    def _run_command(command: list[str]) -> str:
        """Run an external decoder command and return its standard output."""
        try:
            result = subprocess.run(
                command, check=True, capture_output=True, text=True
            )
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or exc.stdout or str(exc)).strip()
            raise RuntimeError(detail) from exc
        return result.stdout

    @staticmethod
    def _open_generated_image(path: Path) -> Image.Image:
        """Load an image produced by an external decoder."""
        if not path.is_file():
            raise RuntimeError(f"decoder did not create {path.name}")
        try:
            with Image.open(path) as image:
                image.load()
                return image
        except Exception as exc:
            raise RuntimeError(f"cannot open decoded image: {exc}") from exc


class ArchiveEntry:
    """A regular file found inside an archive or folder with lazy bytes."""

    def __init__(self, name: str, loader: Callable[[], bytes]) -> None:
        self.name = name
        self.loader = loader
        self.cached: bytes | None = None

    @property
    def data(self) -> bytes:
        """Return member bytes, loading them on first access."""
        if self.cached is None:
            self.cached = self.loader()
        return self.cached


class ArchiveReader(ABC):
    """Read regular files from one archive or folder container."""

    def __init__(self, filename: str, source: Path | bytes) -> None:
        self.filename = filename
        self.source = source

    @classmethod
    @abstractmethod
    def matches(cls, filename: str) -> bool:
        """Return whether this reader handles the archive filename."""

    @abstractmethod
    def iter_files(
        self, accept: Callable[[str], bool]
    ) -> Iterator[ArchiveEntry]:
        """Yield accepted regular files from the archive."""

    @contextmanager
    def binary_stream(self) -> Iterator[BinaryIO]:
        """Open the archive source without buffering path-backed archives."""
        if isinstance(self.source, Path):
            with self.source.open("rb") as stream:
                yield stream
        else:
            with io.BytesIO(self.source) as stream:
                yield stream

    @staticmethod
    def _should_process(name: str, accept: Callable[[str], bool]) -> bool:
        """Skip macOS metadata, hidden files, and unaccepted paths."""
        path = Path(name)
        if "__MACOSX" in path.parts or path.name.startswith("."):
            return False
        return accept(name)


def iter_folder_files(
    folder: Path, excluded_dirs: Sequence[Path] = ()
) -> Iterator[tuple[str, Path]]:
    """Yield relative POSIX names and paths of files in a folder tree."""
    excluded = {path.resolve() for path in excluded_dirs}
    yield from _iter_folder_files(folder, (), excluded)


def _iter_folder_files(
    folder: Path, relative_parts: tuple[str, ...], excluded: set[Path]
) -> Iterator[tuple[str, Path]]:
    """Recursively yield files while skipping hidden and excluded folders."""
    for entry in sorted(folder.iterdir(), key=lambda item: item.name):
        if entry.name.startswith(".") or entry.name == "__MACOSX":
            continue
        if entry.is_dir() and not entry.is_symlink():
            if entry.resolve() in excluded:
                continue
            yield from _iter_folder_files(
                entry, (*relative_parts, entry.name), excluded
            )
        elif entry.is_file():
            yield "/".join((*relative_parts, entry.name)), entry


class FolderReader(ArchiveReader):
    """Read regular files recursively from a folder tree."""

    def __init__(
        self, folder: Path, excluded_dirs: Sequence[Path] = ()
    ) -> None:
        super().__init__(folder.name, folder)
        self.folder = folder
        self.excluded_dirs = excluded_dirs

    @classmethod
    def matches(cls, filename: str) -> bool:
        """Return false because folders are selected by path type."""
        return False

    def iter_files(
        self, accept: Callable[[str], bool]
    ) -> Iterator[ArchiveEntry]:
        """Yield accepted regular files in deterministic relative path order."""
        for name, path in iter_folder_files(
            self.folder, self.excluded_dirs
        ):
            if not self._should_process(name, accept):
                continue
            yield ArchiveEntry(
                name,
                lambda selected=path: selected.read_bytes(),
            )


class TarArchiveReader(ArchiveReader):
    """Read plain and compressed tar archives."""

    suffixes = (
        ".tar.gz",
        ".tar.bz2",
        ".tar.xz",
        ".tgz",
        ".tbz2",
        ".tbz",
        ".txz",
        ".tar",
    )

    @classmethod
    def matches(cls, filename: str) -> bool:
        """Return whether the filename uses a tar archive suffix."""
        lower = filename.lower()
        return any(lower.endswith(suffix) for suffix in cls.suffixes)

    def iter_files(
        self, accept: Callable[[str], bool]
    ) -> Iterator[ArchiveEntry]:
        """Yield accepted regular tar members."""
        with self.binary_stream() as stream, tarfile.open(
            fileobj=stream, mode="r:*"
        ) as bundle:
            members = sorted(bundle.getmembers(), key=lambda item: item.name)
            for member in members:
                if not member.isfile():
                    continue
                if not self._should_process(member.name, accept):
                    continue
                yield ArchiveEntry(
                    member.name,
                    lambda selected=member: self.read_member(bundle, selected),
                )

    @staticmethod
    def read_member(bundle: tarfile.TarFile, member: tarfile.TarInfo) -> bytes:
        """Read one regular tar member from an open bundle."""
        extracted = bundle.extractfile(member)
        if extracted is None:
            raise RuntimeError(f"cannot extract {member.name}")
        with extracted:
            return extracted.read()


class ZipArchiveReader(ArchiveReader):
    """Read ZIP archives."""

    @classmethod
    def matches(cls, filename: str) -> bool:
        """Return whether the filename uses the ZIP suffix."""
        return filename.lower().endswith(".zip")

    def iter_files(
        self, accept: Callable[[str], bool]
    ) -> Iterator[ArchiveEntry]:
        """Yield accepted regular ZIP members."""
        with self.binary_stream() as stream, zipfile.ZipFile(stream) as bundle:
            members = sorted(bundle.infolist(), key=lambda item: item.filename)
            for member in members:
                if member.is_dir():
                    continue
                if not self._should_process(member.filename, accept):
                    continue
                yield ArchiveEntry(
                    member.filename,
                    lambda selected=member: bundle.read(selected),
                )


class SingleFileArchiveReader(ArchiveReader):
    """Read a single compressed file such as ``photo.jpg.gz``."""

    suffix = ""

    @classmethod
    def matches(cls, filename: str) -> bool:
        """Return whether the filename ends with the compression suffix."""
        return filename.lower().endswith(cls.suffix)

    @abstractmethod
    def _decompress(self, data: bytes) -> bytes:
        """Return decompressed content."""

    def iter_files(
        self, accept: Callable[[str], bool]
    ) -> Iterator[ArchiveEntry]:
        """Yield the contained file under its decompressed name."""
        name = self.filename[: -len(self.suffix)]
        if not self._should_process(name, accept):
            return
        yield ArchiveEntry(name, self.read_content)

    def read_content(self) -> bytes:
        """Read and decompress the contained file."""
        with self.binary_stream() as stream:
            return self._decompress(stream.read())


class GzipArchiveReader(SingleFileArchiveReader):
    """Read gzip-compressed single files."""

    suffix = ".gz"

    def _decompress(self, data: bytes) -> bytes:
        """Decompress gzip data."""
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            return stream.read()


class Bzip2ArchiveReader(SingleFileArchiveReader):
    """Read bzip2-compressed single files."""

    suffix = ".bz2"

    def _decompress(self, data: bytes) -> bytes:
        """Decompress bzip2 data."""
        return bz2.decompress(data)


class XzArchiveReader(SingleFileArchiveReader):
    """Read xz-compressed single files."""

    suffix = ".xz"

    def _decompress(self, data: bytes) -> bytes:
        """Decompress xz data."""
        return lzma.decompress(data)


# Tar is checked before single-file decompressors so .tar.gz uses tarfile.
ARCHIVE_READERS: tuple[type[ArchiveReader], ...] = (
    TarArchiveReader,
    ZipArchiveReader,
    GzipArchiveReader,
    Bzip2ArchiveReader,
    XzArchiveReader,
)
ARCHIVE_SUFFIXES = (
    ".tar.gz",
    ".tar.bz2",
    ".tar.xz",
    ".tgz",
    ".tbz2",
    ".tbz",
    ".txz",
    ".tar",
    ".zip",
    ".bz2",
    ".gz",
    ".xz",
)
MAX_ARCHIVE_DEPTH = 16


def is_archive_name(filename: str) -> bool:
    """Return whether a filename names a supported archive format."""
    return any(reader.matches(filename) for reader in ARCHIVE_READERS)


def open_archive(
    filename: str, source: Path | bytes
) -> ArchiveReader | None:
    """Create a reader for an archive path or in-memory archive bytes."""
    for reader in ARCHIVE_READERS:
        if reader.matches(filename):
            return reader(filename, source)
    return None


def open_input(
    path: Path, excluded_dirs: Sequence[Path] = ()
) -> ArchiveReader | None:
    """Create a reader for a folder or archive input path."""
    if path.is_dir():
        return FolderReader(path, excluded_dirs)
    return open_archive(path.name, path)


def input_size_bytes(
    path: Path, excluded_dirs: Sequence[Path] = ()
) -> int:
    """Return the total byte size of an input file or folder contents."""
    if path.is_file():
        return path.stat().st_size
    if not path.is_dir():
        return 0
    return sum(
        file.stat().st_size
        for _, file in iter_folder_files(path, excluded_dirs)
    )


def validate_output_folder(
    inputs: Sequence[Path], output_dir: Path | None
) -> None:
    """Reject an output folder that is also a folder input."""
    if output_dir is None:
        return
    resolved_output = output_dir.resolve()
    for path in inputs:
        if path.is_dir() and path.resolve() == resolved_output:
            raise IngestError(
                f"output folder cannot be the same as input folder: {path}"
            )


def archive_stem(filename: str) -> str:
    """Return the archive basename without compound archive suffixes."""
    name = Path(filename).name
    lower = name.lower()
    for suffix in ARCHIVE_SUFFIXES:
        if lower.endswith(suffix) and len(name) > len(suffix):
            return name[: -len(suffix)]
    return Path(name).stem


def is_image_name(filename: str) -> bool:
    """Return whether an archive member name is a supported image."""
    path = Path(filename)
    if "__MACOSX" in path.parts or path.name.startswith("."):
        return False
    return path.suffix.lower() in IMAGE_EXTENSIONS


@dataclass(frozen=True)
class IngestPlan:
    """Input folders, archives, and image items found by a pre-ingest sweep."""

    archive_count: int
    item_count: int
    failures: tuple[IngestFailure, ...] = field(default_factory=tuple)


class ArchiveSweeper:
    """Count input containers and image items without converting images."""

    def __init__(
        self,
        archives: Sequence[Path],
        output_dir: Path | None = None,
    ) -> None:
        self.archives = archives
        self.output_dir = output_dir
        self.failures: list[IngestFailure] = []

    def sweep(self) -> IngestPlan:
        """Sweep all input sources and return the maximum item count."""
        validate_output_folder(self.archives, self.output_dir)
        self.failures = []
        archive_count = 0
        item_count = 0
        excluded = (self.output_dir,) if self.output_dir is not None else ()
        for archive in self.archives:
            reader = open_input(archive, excluded_dirs=excluded)
            if reader is None:
                raise IngestError(
                    f"cannot read archive {archive}: unsupported archive format"
                )
            try:
                archives, items = self.scan_reader(str(archive), reader, 0)
            except Exception as exc:
                kind = "folder" if archive.is_dir() else "archive"
                raise IngestError(
                    f"cannot read {kind} {archive}: {exc}"
                ) from exc
            archive_count += archives
            item_count += items
        return IngestPlan(
            archive_count, item_count, tuple(self.failures)
        )

    def scan_reader(
        self, display: str, reader: ArchiveReader, depth: int
    ) -> tuple[int, int]:
        """Count image items and nested archives in an open reader."""
        archive_count = 1
        item_count = 0

        def accept(name: str) -> bool:
            return is_image_name(name) or is_archive_name(name)

        for entry in reader.iter_files(accept):
            if is_archive_name(entry.name):
                if depth >= MAX_ARCHIVE_DEPTH:
                    continue
                nested_display = f"{display}:{entry.name}"
                try:
                    nested_reader = open_archive(
                        Path(entry.name).name, entry.data
                    )
                    if nested_reader is None:
                        continue
                    nested_archives, nested_items = self.scan_reader(
                        nested_display, nested_reader, depth + 1
                    )
                except Exception as exc:
                    logger.debug(
                        "Cannot read archive %s: %s",
                        nested_display,
                        exc,
                    )
                    self.failures.append(
                        IngestFailure(nested_display, str(exc))
                    )
                    continue
                archive_count += nested_archives
                item_count += nested_items
            elif is_image_name(entry.name):
                item_count += 1
        return archive_count, item_count


MAX_WORKERS = 4
MAX_IN_FLIGHT_ITEMS = 32


def default_worker_count() -> int:
    """Return a conservative worker count for CPU/native image backends."""
    return min(MAX_WORKERS, max(1, os.cpu_count() or 1))


@dataclass(frozen=True)
class IngestTask:
    """One archived image conversion job."""

    source: str
    target: Path
    extension: str
    data: bytes


@dataclass(frozen=True)
class IngestOutcome:
    """Result of one archived image conversion job."""

    converted: Path | None = None
    failure: IngestFailure | None = None
    artifact: IngestArtifact | None = None


class BatchPlanner:
    """Choose worker and batch sizes derived from available CPU cores."""

    def __init__(
        self, item_count: int | None = None, worker_count: int | None = None
    ) -> None:
        workers = (
            worker_count
            if worker_count is not None
            else default_worker_count()
        )
        workers = max(1, workers)
        if item_count is not None:
            if item_count <= 0:
                workers = 1
                self.batch_size = 1
            else:
                workers = min(workers, item_count)
                desired = math.ceil(item_count / workers)
                # Keep total in-flight items bounded to limit memory for large images.
                max_batch = max(1, MAX_IN_FLIGHT_ITEMS // workers)
                self.batch_size = max(1, min(desired, max_batch))
        else:
            self.batch_size = 1
        self.worker_count = workers


class BatchProcessor:
    """Submit conversion jobs in parallel batches and collect outcomes."""

    def __init__(
        self,
        ingestor: ArchiveIngestor,
        item_count: int | None,
        progress: Callable[[int], None] | None,
        worker_count: int | None = None,
    ) -> None:
        self.ingestor = ingestor
        self.planner = BatchPlanner(item_count, worker_count)
        self.progress = progress
        self.progress_lock = threading.Lock()
        self.executor: ThreadPoolExecutor | None = None
        self.batch: list[IngestTask] = []
        self.pending: list[tuple[int, Future[list[IngestOutcome]]]] = []
        self.results: dict[int, list[IngestOutcome]] = {}
        self.next_index = 0
        self.started = False

    def __enter__(self) -> BatchProcessor:
        self.log_workers()
        return self

    def log_workers(self) -> None:
        """Log the planned worker and batch configuration."""
        if self.planner.worker_count > 1:
            logger.info(
                "Using %d worker threads for parallel image conversion "
                "(batch size %d).",
                self.planner.worker_count,
                self.planner.batch_size,
            )
        else:
            logger.info(
                "Using 1 worker in the main thread "
                "(sequential image conversion)."
            )

    def setup_workers(self) -> None:
        """Start the worker pool before the first batch."""
        if self.started:
            return
        self.started = True
        if self.planner.worker_count > 1:
            self.executor = ThreadPoolExecutor(
                max_workers=self.planner.worker_count,
                thread_name_prefix="microgallery",
            )

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: object | None,
    ) -> None:
        if self.executor is not None:
            self.executor.shutdown(wait=True)

    def advance(self, count: int = 1) -> None:
        """Advance the progress callback in a thread-safe way."""
        if self.progress is None:
            return
        with self.progress_lock:
            self.progress(count)

    def submit(self, task: IngestTask) -> None:
        """Add a task to the current batch and flush when it is full."""
        self.batch.append(task)
        if len(self.batch) >= self.planner.batch_size:
            self.flush()

    def flush(self) -> None:
        """Start or run the current batch."""
        if not self.batch:
            return
        self.setup_workers()
        batch = self.batch
        self.batch = []
        self.next_index += 1
        index = self.next_index
        if self.executor is None:
            self.results[index] = self.process_batch(batch)
            return
        future = self.executor.submit(self.process_batch, batch)
        self.pending.append((index, future))
        if len(self.pending) >= self.planner.worker_count:
            self.collect_completed()

    def collect_completed(self) -> None:
        """Wait for at least one pending batch and store its outcomes."""
        if not self.pending:
            return
        done, _ = wait(
            [future for _, future in self.pending],
            return_when=FIRST_COMPLETED,
        )
        remaining: list[tuple[int, Future[list[IngestOutcome]]]] = []
        for index, future in self.pending:
            if future in done:
                self.results[index] = future.result()
            else:
                remaining.append((index, future))
        self.pending = remaining

    def finish(self) -> list[IngestOutcome]:
        """Flush the last batch and return all outcomes in submission order."""
        self.flush()
        if self.executor is not None:
            while self.pending:
                self.collect_completed()
        outcomes: list[IngestOutcome] = []
        for index in sorted(self.results):
            outcomes.extend(self.results[index])
        return outcomes

    def process_batch(self, tasks: list[IngestTask]) -> list[IngestOutcome]:
        """Convert and write one batch of tasks in the current thread."""
        converter = self.ingestor.converter_for_thread()
        outcomes: list[IngestOutcome] = []
        for task in tasks:
            try:
                content = converter.convert(task.data, task.extension)
                backend = getattr(converter, "last_backend", None)
                if backend:
                    logger.info(
                        "Converting %s using %s", task.source, backend
                    )
                else:
                    logger.info("Converting %s", task.source)
                self.ingestor._write_atomic(task.target, content)
                logger.info("Wrote %s", task.target)
                outcomes.append(
                    IngestOutcome(
                        converted=task.target,
                        artifact=IngestArtifact(
                            source=task.source,
                            target=task.target,
                            input_size_bytes=len(task.data),
                            output_size_bytes=len(content),
                            backend=backend,
                        ),
                    )
                )
            except Exception as exc:
                logger.warning(
                    "Failed to convert %s: %s", task.source, exc
                )
                outcomes.append(
                    IngestOutcome(
                        failure=IngestFailure(task.source, str(exc))
                    )
                )
            finally:
                self.advance(1)
        return outcomes


class ArchiveIngestor:
    """Extract images from folders and archives and convert them to WebP."""

    def __init__(
        self,
        output_dir: Path,
        quality: int = 85,
        lossless: bool = False,
        compression: int = 4,
        resize: ResizeSpec | None = None,
        overwrite: bool = False,
        needs_backfill: Callable[[Path], bool] | None = None,
    ) -> None:
        self.output_dir = output_dir
        self.overwrite = overwrite
        self.quality = quality
        self.lossless = lossless
        self.compression = compression
        self.resize = resize
        self.needs_backfill = needs_backfill
        self.converter_local = threading.local()
        self.converter = self.build_converter()

    def build_converter(self) -> ImageConverter:
        """Create an image converter configured like this ingestor."""
        return ImageConverter(
            quality=self.quality,
            lossless=self.lossless,
            compression=self.compression,
            resize=self.resize,
        )

    def converter_for_thread(self) -> ImageConverter:
        """Return a thread-local converter to avoid shared mutable state."""
        if threading.current_thread() is threading.main_thread():
            return self.converter
        converter = getattr(self.converter_local, "converter", None)
        if converter is None:
            converter = self.build_converter()
            self.converter_local.converter = converter
        return converter

    def ingest(
        self,
        archives: Sequence[Path],
        *,
        dry_run: bool = False,
        progress: Callable[[int], None] | None = None,
        item_count: int | None = None,
    ) -> IngestReport:
        """Ingest all images from the given folders or archives recursively."""
        validate_output_folder(archives, self.output_dir)
        if dry_run:
            plan = ArchiveSweeper(
                archives, output_dir=self.output_dir
            ).sweep()
            for failure in plan.failures:
                logger.warning(
                    "Cannot read archive %s: %s",
                    failure.source,
                    failure.reason,
                )
            logger.info(
                "Swept %d archive(s): %d image(s) to process.",
                plan.archive_count,
                plan.item_count,
            )
            return IngestReport(
                failures=list(plan.failures),
                archive_count=plan.archive_count,
                planned=plan.item_count,
                dry_run=True,
            )
        report = IngestReport()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        used_stems: set[str] = set()
        archive_count = 0

        with BatchProcessor(self, item_count, progress) as processor:
            for archive in archives:
                archive_count += self._ingest_archive(
                    archive, report, used_stems, processor
                )
            outcomes = processor.finish()

        for outcome in outcomes:
            if outcome.converted is not None:
                report.converted.append(outcome.converted)
            if outcome.failure is not None:
                report.failures.append(outcome.failure)
            if outcome.artifact is not None:
                report.artifacts.append(outcome.artifact)

        report.archive_count = archive_count
        logger.info(
            "Processed %d archive(s): %d converted, %d skipped, %d failed.",
            archive_count,
            len(report.converted),
            len(report.skipped),
            len(report.failures),
        )
        return report

    def _ingest_archive(
        self,
        archive: Path,
        report: IngestReport,
        used_stems: set[str],
        processor: BatchProcessor,
    ) -> int:
        """Ingest all candidate files from one top-level archive or folder."""
        is_folder = archive.is_dir()
        logger.info(
            "Reading %s %s", "folder" if is_folder else "archive", archive
        )
        reader = open_input(
            archive, excluded_dirs=(self.output_dir,)
        )
        if reader is None:
            raise IngestError(
                f"cannot read archive {archive}: unsupported archive format"
            )
        prefix: tuple[str, ...] = ()
        if isinstance(reader, FolderReader):
            folder_name = archive.resolve().name
            prefix = (folder_name,) if folder_name else ()
        elif not isinstance(reader, SingleFileArchiveReader):
            prefix = (archive_stem(archive.name),)
        try:
            return self._ingest_reader(
                str(archive),
                reader,
                prefix,
                report,
                used_stems,
                depth=0,
                processor=processor,
            )
        except IngestError:
            raise
        except Exception as exc:
            kind = "folder" if is_folder else "archive"
            raise IngestError(f"cannot read {kind} {archive}: {exc}") from exc

    def _ingest_reader(
        self,
        display: str,
        reader: ArchiveReader,
        prefix: tuple[str, ...],
        report: IngestReport,
        used_stems: set[str],
        depth: int,
        processor: BatchProcessor,
    ) -> int:
        """Process images and nested archives from an open input reader."""
        archive_count = 1

        def accept(name: str) -> bool:
            return is_image_name(name) or is_archive_name(name)

        for entry in reader.iter_files(accept):
            if is_archive_name(entry.name):
                if depth >= MAX_ARCHIVE_DEPTH:
                    logger.warning(
                        "Skipping archive nested too deeply: %s:%s",
                        display,
                        entry.name,
                    )
                    continue
                archive_count += self._ingest_nested_archive(
                    display,
                    entry,
                    prefix,
                    report,
                    used_stems,
                    depth,
                    processor,
                )
            elif is_image_name(entry.name):
                self._ingest_image(
                    display, entry, prefix, report, used_stems, processor
                )
        return archive_count

    def _ingest_nested_archive(
        self,
        parent_display: str,
        entry: ArchiveEntry,
        prefix: tuple[str, ...],
        report: IngestReport,
        used_stems: set[str],
        depth: int,
        processor: BatchProcessor,
    ) -> int:
        """Process a nested archive and return the archive count."""
        nested_display = f"{parent_display}:{entry.name}"
        try:
            reader = open_archive(Path(entry.name).name, entry.data)
            if reader is None:
                return 0
            nested_prefix = prefix
            if not isinstance(reader, SingleFileArchiveReader):
                nested_prefix = prefix + (archive_stem(entry.name),)
            logger.info("Reading archive %s", nested_display)
            return self._ingest_reader(
                nested_display,
                reader,
                nested_prefix,
                report,
                used_stems,
                depth=depth + 1,
                processor=processor,
            )
        except Exception as exc:
            logger.warning("Cannot read archive %s: %s", nested_display, exc)
            report.failures.append(IngestFailure(nested_display, str(exc)))
            return 0

    def _ingest_image(
        self,
        display: str,
        entry: ArchiveEntry,
        prefix: tuple[str, ...],
        report: IngestReport,
        used_stems: set[str],
        processor: BatchProcessor,
    ) -> None:
        """Queue or skip one input image for conversion."""
        source = f"{display}:{entry.name}"
        base_stem = "-".join((*prefix, Path(entry.name).stem))
        stem = self._unique_stem(base_stem, used_stems)
        target = self.output_dir / f"{stem}.webp"
        if not self.overwrite and target.exists():
            report.skipped.append(target)
            logger.info("Skipping existing %s", target)
            if self.needs_backfill is not None and self.needs_backfill(
                target
            ):
                try:
                    input_size = len(entry.data)
                    output_size = target.stat().st_size
                except Exception as exc:
                    logger.warning(
                        "Cannot backfill provenance for %s: %s", target, exc
                    )
                else:
                    report.artifacts.append(
                        IngestArtifact(
                            source=source,
                            target=target,
                            input_size_bytes=input_size,
                            output_size_bytes=output_size,
                            backfilled=True,
                        )
                    )
            processor.advance(1)
            return
        processor.submit(
            IngestTask(
                source=source,
                target=target,
                extension=Path(entry.name).suffix.lower(),
                data=entry.data,
            )
        )

    @staticmethod
    def _write_atomic(target: Path, content: bytes) -> None:
        """Write bytes to a temporary file and atomically replace the target."""
        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(content)
            os.chmod(temporary, ArchiveIngestor._target_mode(target))
            os.replace(temporary, target)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise

    @staticmethod
    def _target_mode(target: Path) -> int:
        """Return the existing target mode or the default umask-based mode."""
        try:
            return target.stat().st_mode & 0o777
        except FileNotFoundError:
            current_umask = os.umask(0)
            os.umask(current_umask)
            return 0o666 & ~current_umask

    @staticmethod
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


def ingest_archives(
    archives: Sequence[Path],
    output_dir: Path,
    quality: int = 85,
    lossless: bool = False,
    compression: int = 4,
    resize: ResizeSpec | None = None,
    overwrite: bool = False,
    dry_run: bool = False,
    progress: Callable[[int], None] | None = None,
    item_count: int | None = None,
) -> IngestReport:
    """Extract images from folders and archives and convert them to WebP."""
    return ArchiveIngestor(
        output_dir,
        quality=quality,
        lossless=lossless,
        compression=compression,
        resize=resize,
        overwrite=overwrite,
    ).ingest(
        archives,
        dry_run=dry_run,
        progress=progress,
        item_count=item_count,
    )
