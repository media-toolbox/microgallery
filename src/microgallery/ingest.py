"""Ingest images from ZIP archives into a WebP folder."""

from __future__ import annotations

import io
import logging
import os
import shutil
import subprocess
import tempfile
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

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
    """Raised when an input archive cannot be processed."""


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


@dataclass
class IngestReport:
    """Result of an ingest run."""

    converted: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)
    failures: list[IngestFailure] = field(default_factory=list)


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
        self._imagemagick_capabilities = DecoderCapabilities()

    def convert(self, data: bytes, extension: str) -> bytes:
        """Return WebP bytes for an image with the given extension."""
        ext = extension.lower()
        resized_target: tuple[int, int] | None = None
        if ext in PDF_EXTENSIONS:
            image = self._load_pdf(data)
        elif ext in EXTERNAL_IMAGE_EXTENSIONS:
            image, resized_target = self._load_external(data, ext)
        else:
            image, resized_target = self._load_standard(data, ext)
        image = self._normalize_orientation(image)
        if self.resize is not None:
            if resized_target is not None:
                if image.size != resized_target:
                    image = image.resize(
                        resized_target, Image.Resampling.LANCZOS
                    )
            else:
                image = self.resize.apply(image)
        return self._encode_webp(image)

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
                return result
            label = extension.lstrip(".").upper()
            raise ImageConversionError(
                f"cannot decode {label} image ({'; '.join(errors)})"
            )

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


class ArchiveIngestor:
    """Extract images from ZIP archives and convert them to WebP."""

    def __init__(
        self,
        output_dir: Path,
        quality: int = 85,
        lossless: bool = False,
        compression: int = 4,
        resize: ResizeSpec | None = None,
        overwrite: bool = False,
    ) -> None:
        self.output_dir = output_dir
        self.overwrite = overwrite
        self.converter = ImageConverter(
            quality=quality,
            lossless=lossless,
            compression=compression,
            resize=resize,
        )

    def ingest(self, archives: Sequence[Path]) -> IngestReport:
        """Ingest all images from the given ZIP archives."""
        report = IngestReport()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        used_stems: set[str] = set()

        for archive in archives:
            self._ingest_archive(archive, report, used_stems)

        logger.info(
            "Processed %d archive(s): %d converted, %d skipped, %d failed.",
            len(archives),
            len(report.converted),
            len(report.skipped),
            len(report.failures),
        )
        return report

    def _ingest_archive(
        self, archive: Path, report: IngestReport, used_stems: set[str]
    ) -> None:
        """Ingest all candidate images from one archive."""
        logger.info("Reading archive %s", archive)
        try:
            with zipfile.ZipFile(archive) as bundle:
                members = sorted(bundle.infolist(), key=lambda item: item.filename)
                for member in members:
                    if not self._is_candidate(member):
                        logger.debug(
                            "Skipping archive member %s:%s", archive, member.filename
                        )
                        continue
                    self._ingest_member(
                        archive, member, bundle, report, used_stems
                    )
        except (OSError, zipfile.BadZipFile) as exc:
            logger.error("Cannot read archive %s: %s", archive, exc)
            raise IngestError(f"cannot read archive {archive}: {exc}") from exc

    def _ingest_member(
        self,
        archive: Path,
        member: zipfile.ZipInfo,
        bundle: zipfile.ZipFile,
        report: IngestReport,
        used_stems: set[str],
    ) -> None:
        """Convert one archive member and write it to the output folder."""
        source = f"{archive}:{member.filename}"
        base_stem = f"{Path(archive).stem}-{Path(member.filename).stem}"
        stem = self._unique_stem(base_stem, used_stems)
        target = self.output_dir / f"{stem}.webp"
        if not self.overwrite and target.exists():
            report.skipped.append(target)
            logger.info("Skipping existing %s", target)
            return
        try:
            logger.info("Converting %s", source)
            data = bundle.read(member)
            content = self.converter.convert(
                data, Path(member.filename).suffix.lower()
            )
            self._write_atomic(target, content)
            report.converted.append(target)
            logger.info("Wrote %s", target)
        except Exception as exc:
            logger.warning("Failed to convert %s: %s", source, exc)
            report.failures.append(IngestFailure(source, str(exc)))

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
    def _is_candidate(member: zipfile.ZipInfo) -> bool:
        """Return whether a ZIP member is an image that should be ingested."""
        if member.is_dir():
            return False
        path = Path(member.filename)
        if "__MACOSX" in path.parts or path.name.startswith("."):
            return False
        return path.suffix.lower() in IMAGE_EXTENSIONS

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
) -> IngestReport:
    """Extract images from ZIP archives and convert them to WebP."""
    return ArchiveIngestor(
        output_dir,
        quality=quality,
        lossless=lossless,
        compression=compression,
        resize=resize,
        overwrite=overwrite,
    ).ingest(archives)
