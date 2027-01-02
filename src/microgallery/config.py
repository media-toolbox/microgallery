"""Project configuration loaded from ``mgproject.toml``."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib  # type: ignore[no-redef]

from .index import GalleryDefaults, GallerySettings
from .resize import ResizeError, ResizeSpec

CONFIG_FILENAME = "mgproject.toml"

BLUEPRINT = """\
# microgallery project configuration.

[ingest]
# Archive files or glob patterns, expanded relative to this file.
archives = ["*.zip"]
# Folder where converted WebP images are written.
output = "webp"
# WebP quality (1-100); compression effort with lossless = true.
quality = 85
# Use lossless WebP encoding.
lossless = false
# WebP compression effort (0-6).
compression = 4
# Optional resize specification: 25%, 240x, x480, or 240x480.
# resize = "25%"
# Overwrite existing output images instead of skipping them.
overwrite = false

[index]
# Folder containing the WebP images and receiving index.html.
folder = "webp"
# Generated HTML filename inside the photo folder.
filename = "index.html"
# Number of columns in the gallery grid (1-4).
columns = 4
# Open a full-size preview when an image is clicked.
clickable = true
# Optional titles and footer text; defaults derive from the folder.
# window_title = "Summer"
# gallery_title = "Holiday photos"
# footer_text = "Made with gallery-maker and microgallery."
"""


class ConfigError(Exception):
    """Raised when a project configuration file is invalid."""


@dataclass(frozen=True)
class IngestConfig:
    """Settings for an ingest operation."""

    archives: tuple[Path, ...] = ()
    output_dir: Path = Path("webp")
    quality: int = 85
    lossless: bool = False
    compression: int = 4
    resize: ResizeSpec | None = None
    overwrite: bool = False


@dataclass(frozen=True)
class IndexConfig:
    """Settings for a gallery index operation."""

    folder: Path | None = None
    filename: str = GalleryDefaults.filename
    columns: int = GalleryDefaults.columns
    clickable: bool = GalleryDefaults.clickable
    window_title: str | None = None
    gallery_title: str | None = None
    footer_text: str | None = None

    def gallery_settings(self) -> GallerySettings:
        """Convert this configuration to gallery-maker settings."""
        return GallerySettings(
            filename=self.filename,
            columns=self.columns,
            clickable=self.clickable,
            window_title=self.window_title,
            gallery_title=self.gallery_title,
            footer_text=self.footer_text,
        )


@dataclass(frozen=True)
class ProjectConfig:
    """Complete project configuration from an ``mgproject.toml`` file."""

    ingest: IngestConfig
    index: IndexConfig

    @classmethod
    def load(cls, path: Path) -> ProjectConfig:
        """Read and validate both sections of a project configuration file."""
        document, base_dir = cls._read(path)
        return cls(
            ingest=_parse_ingest(_section(document, "ingest"), base_dir),
            index=_parse_index(_section(document, "index"), base_dir),
        )

    @classmethod
    def load_ingest(cls, path: Path) -> IngestConfig:
        """Read and validate only the ``[ingest]`` section."""
        document, base_dir = cls._read(path)
        return _parse_ingest(_section(document, "ingest"), base_dir)

    @classmethod
    def load_index(cls, path: Path) -> IndexConfig:
        """Read and validate only the ``[index]`` section."""
        document, base_dir = cls._read(path)
        return _parse_index(_section(document, "index"), base_dir)

    @staticmethod
    def _read(path: Path) -> tuple[dict[str, Any], Path]:
        """Read a configuration document and its base directory."""
        try:
            document = tomllib.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise ConfigError(f"configuration file not found: {path}") from exc
        except OSError as exc:
            raise ConfigError(
                f"cannot read configuration file {path}: {exc}"
            ) from exc
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(
                f"invalid TOML in configuration file {path}: {exc}"
            ) from exc
        if not isinstance(document, dict):
            raise ConfigError("configuration must be a TOML table")
        return document, path.resolve().parent

    @classmethod
    def write_blueprint(cls, path: Path) -> Path:
        """Create the blueprint configuration file at ``path``."""
        if path.exists():
            raise ConfigError(f"configuration file already exists: {path}")
        try:
            path.write_text(BLUEPRINT, encoding="utf-8")
        except OSError as exc:
            raise ConfigError(
                f"cannot write configuration file {path}: {exc}"
            ) from exc
        return path


def discover_config(directory: Path | None = None) -> Path | None:
    """Return the default configuration file in a directory, if present."""
    path = (directory or Path.cwd()) / CONFIG_FILENAME
    return path if path.is_file() else None


def _section(document: dict[str, Any], name: str) -> dict[str, Any]:
    """Return a named TOML table or an empty mapping."""
    value = document.get(name, {})
    if not isinstance(value, dict):
        raise ConfigError(f"[{name}] must be a TOML table")
    return value


def _parse_ingest(table: dict[str, Any], base_dir: Path) -> IngestConfig:
    """Parse the ``[ingest]`` table."""
    _reject_unknown_keys(
        table,
        {
            "archives",
            "output",
            "quality",
            "lossless",
            "compression",
            "resize",
            "overwrite",
        },
        "ingest",
    )
    archives_value = table.get("archives", [])
    if not isinstance(archives_value, list) or not all(
        isinstance(item, str) for item in archives_value
    ):
        raise ConfigError("[ingest].archives must be an array of strings")
    archives = tuple(_resolve_path(base_dir, value) for value in archives_value)
    resize_expression = _optional_string(table, "resize", "ingest")
    try:
        resize = (
            ResizeSpec.parse(resize_expression)
            if resize_expression is not None
            else None
        )
    except ResizeError as exc:
        raise ConfigError(f"[ingest].resize: {exc}") from exc
    return IngestConfig(
        archives=archives,
        output_dir=_resolve_path(
            base_dir,
            _string(table, "output", "webp", "ingest"),
        ),
        quality=_integer(table, "quality", 85, 1, 100, "ingest"),
        lossless=_boolean(table, "lossless", False, "ingest"),
        compression=_integer(table, "compression", 4, 0, 6, "ingest"),
        resize=resize,
        overwrite=_boolean(table, "overwrite", False, "ingest"),
    )


def _parse_index(table: dict[str, Any], base_dir: Path) -> IndexConfig:
    """Parse the ``[index]`` table."""
    _reject_unknown_keys(
        table,
        {
            "folder",
            "filename",
            "columns",
            "clickable",
            "window_title",
            "gallery_title",
            "footer_text",
        },
        "index",
    )
    folder_value = _optional_string(table, "folder", "index")
    return IndexConfig(
        folder=(
            _resolve_path(base_dir, folder_value)
            if folder_value is not None
            else None
        ),
        filename=_string(
            table, "filename", GalleryDefaults.filename, "index"
        ),
        columns=_integer(
            table, "columns", GalleryDefaults.columns, 1, 4, "index"
        ),
        clickable=_boolean(
            table, "clickable", GalleryDefaults.clickable, "index"
        ),
        window_title=_optional_string(table, "window_title", "index"),
        gallery_title=_optional_string(table, "gallery_title", "index"),
        footer_text=_optional_string(table, "footer_text", "index"),
    )


def _reject_unknown_keys(
    table: dict[str, Any], allowed: set[str], section: str
) -> None:
    """Reject options that microgallery would silently ignore."""
    unknown = sorted(set(table) - allowed)
    if unknown:
        joined = ", ".join(unknown)
        raise ConfigError(f"[{section}] has unknown option(s): {joined}")


def _string(
    table: dict[str, Any], key: str, default: str, section: str
) -> str:
    """Read a required string option with a default."""
    value = table.get(key, default)
    if not isinstance(value, str):
        raise ConfigError(f"[{section}].{key} must be a string")
    return value


def _optional_string(
    table: dict[str, Any], key: str, section: str
) -> str | None:
    """Read an optional string option."""
    if key not in table:
        return None
    value = table[key]
    if not isinstance(value, str):
        raise ConfigError(f"[{section}].{key} must be a string")
    return value


def _boolean(
    table: dict[str, Any], key: str, default: bool, section: str
) -> bool:
    """Read a boolean option."""
    value = table.get(key, default)
    if not isinstance(value, bool):
        raise ConfigError(f"[{section}].{key} must be a boolean")
    return value


def _integer(
    table: dict[str, Any],
    key: str,
    default: int,
    minimum: int,
    maximum: int,
    section: str,
) -> int:
    """Read a bounded integer option."""
    value = table.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"[{section}].{key} must be an integer")
    if not minimum <= value <= maximum:
        raise ConfigError(
            f"[{section}].{key} must be between {minimum} and {maximum}"
        )
    return value


def _resolve_path(base_dir: Path, value: str) -> Path:
    """Resolve a configured path relative to the configuration file."""
    path = Path(value).expanduser()
    return path if path.is_absolute() else base_dir / path
