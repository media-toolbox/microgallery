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
# Archive files, folders, or glob patterns, relative to this file.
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
# Sweep inputs and report what would be processed without converting.
dry_run = false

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
# Optional HTML content displayed in the Info dialog.
# extra_html = "<p>Custom gallery information.</p>"
"""


class ConfigError(Exception):
    """Raised when a project configuration file is invalid."""


class ConfigTable:
    """Typed access to one TOML table relative to a configuration folder."""

    def __init__(
        self, values: dict[str, Any], section: str, base_dir: Path
    ) -> None:
        self.values = values
        self.section = section
        self.base_dir = base_dir

    @classmethod
    def from_document(
        cls, document: dict[str, Any], name: str, base_dir: Path
    ) -> ConfigTable:
        """Return the named TOML table or an empty table when absent."""
        value = document.get(name, {})
        if not isinstance(value, dict):
            raise ConfigError(f"[{name}] must be a TOML table")
        return cls(value, name, base_dir)

    def reject_unknown(self, allowed: set[str]) -> None:
        """Reject options that microgallery would silently ignore."""
        unknown = sorted(set(self.values) - allowed)
        if unknown:
            joined = ", ".join(unknown)
            raise ConfigError(
                f"[{self.section}] has unknown option(s): {joined}"
            )

    def string(self, key: str, default: str) -> str:
        """Read a string option with a default."""
        value = self.values.get(key, default)
        if not isinstance(value, str):
            raise ConfigError(f"[{self.section}].{key} must be a string")
        return value

    def optional_string(self, key: str) -> str | None:
        """Read an optional string option."""
        if key not in self.values:
            return None
        value = self.values[key]
        if not isinstance(value, str):
            raise ConfigError(f"[{self.section}].{key} must be a string")
        return value

    def boolean(self, key: str, default: bool) -> bool:
        """Read a boolean option."""
        value = self.values.get(key, default)
        if not isinstance(value, bool):
            raise ConfigError(f"[{self.section}].{key} must be a boolean")
        return value

    def integer(
        self, key: str, default: int, minimum: int, maximum: int
    ) -> int:
        """Read a bounded integer option."""
        value = self.values.get(key, default)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ConfigError(f"[{self.section}].{key} must be an integer")
        if not minimum <= value <= maximum:
            raise ConfigError(
                f"[{self.section}].{key} must be between {minimum} and "
                f"{maximum}"
            )
        return value

    def paths(self, key: str) -> tuple[Path, ...]:
        """Read an optional array of string paths."""
        values = self.values.get(key, [])
        if not isinstance(values, list) or not all(
            isinstance(item, str) for item in values
        ):
            raise ConfigError(
                f"[{self.section}].{key} must be an array of strings"
            )
        return tuple(self.resolve_path(item) for item in values)

    def path(self, key: str, default: str) -> Path:
        """Read a path option resolved relative to the configuration file."""
        return self.resolve_path(self.string(key, default))

    def resolve_path(self, value: str) -> Path:
        """Resolve a configured path relative to the configuration file."""
        path = Path(value).expanduser()
        return path if path.is_absolute() else self.base_dir / path


class ConfigFile:
    """A read TOML project configuration document."""

    def __init__(self, path: Path, document: dict[str, Any]) -> None:
        self.path = path
        self.document = document
        self.base_dir = path.resolve().parent

    @classmethod
    def read(cls, path: Path) -> ConfigFile:
        """Read and parse a project configuration file."""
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
        return cls(path, document)

    def table(self, name: str) -> ConfigTable:
        """Return a typed table for one configuration section."""
        return ConfigTable.from_document(
            self.document, name, self.base_dir
        )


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
    dry_run: bool = False

    @classmethod
    def from_table(cls, table: ConfigTable) -> IngestConfig:
        """Build ingest settings from an ``[ingest]`` configuration table."""
        table.reject_unknown(
            {
                "archives",
                "output",
                "quality",
                "lossless",
                "compression",
                "resize",
                "overwrite",
                "dry_run",
            }
        )
        resize_expression = table.optional_string("resize")
        try:
            resize = (
                ResizeSpec.parse(resize_expression)
                if resize_expression is not None
                else None
            )
        except ResizeError as exc:
            raise ConfigError(f"[{table.section}].resize: {exc}") from exc
        return cls(
            archives=table.paths("archives"),
            output_dir=table.path("output", "webp"),
            quality=table.integer("quality", 85, 1, 100),
            lossless=table.boolean("lossless", False),
            compression=table.integer("compression", 4, 0, 6),
            resize=resize,
            overwrite=table.boolean("overwrite", False),
            dry_run=table.boolean("dry_run", False),
        )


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
    extra_html: str | None = None

    @classmethod
    def from_table(cls, table: ConfigTable) -> IndexConfig:
        """Build index settings from an ``[index]`` configuration table."""
        table.reject_unknown(
            {
                "folder",
                "filename",
                "columns",
                "clickable",
                "window_title",
                "gallery_title",
                "footer_text",
                "extra_html",
            }
        )
        folder = table.optional_string("folder")
        return cls(
            folder=table.resolve_path(folder) if folder is not None else None,
            filename=table.string("filename", GalleryDefaults.filename),
            columns=table.integer(
                "columns", GalleryDefaults.columns, 1, 4
            ),
            clickable=table.boolean("clickable", GalleryDefaults.clickable),
            window_title=table.optional_string("window_title"),
            gallery_title=table.optional_string("gallery_title"),
            footer_text=table.optional_string("footer_text"),
            extra_html=table.optional_string("extra_html"),
        )

    def gallery_settings(self) -> GallerySettings:
        """Convert this configuration to gallery-maker settings."""
        return GallerySettings(
            filename=self.filename,
            columns=self.columns,
            clickable=self.clickable,
            window_title=self.window_title,
            gallery_title=self.gallery_title,
            footer_text=self.footer_text,
            extra_html=self.extra_html,
        )


@dataclass(frozen=True)
class ProjectConfig:
    """Complete project configuration from an ``mgproject.toml`` file."""

    ingest: IngestConfig
    index: IndexConfig

    @classmethod
    def load(cls, path: Path) -> ProjectConfig:
        """Read and validate both sections of a project configuration file."""
        config_file = ConfigFile.read(path)
        return cls(
            ingest=IngestConfig.from_table(config_file.table("ingest")),
            index=IndexConfig.from_table(config_file.table("index")),
        )

    @classmethod
    def load_ingest(cls, path: Path) -> IngestConfig:
        """Read and validate only the ``[ingest]`` section."""
        config_file = ConfigFile.read(path)
        return IngestConfig.from_table(config_file.table("ingest"))

    @classmethod
    def load_index(cls, path: Path) -> IndexConfig:
        """Read and validate only the ``[index]`` section."""
        config_file = ConfigFile.read(path)
        return IndexConfig.from_table(config_file.table("index"))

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
