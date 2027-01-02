"""Tests for mgproject.toml configuration and project commands."""

import io
import zipfile
from pathlib import Path

import pytest
from click.testing import CliRunner
from PIL import Image

from microgallery.cli import cli
from microgallery.config import (
    CONFIG_FILENAME,
    ConfigError,
    ProjectConfig,
    discover_config,
)


def make_image() -> bytes:
    """Create a small JPEG in memory."""
    image = Image.new("RGB", (8, 6), color=(120, 80, 40))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


def make_archive(path: Path, members: dict[str, bytes]) -> Path:
    """Write a ZIP archive with the given members."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as bundle:
        for name, data in members.items():
            bundle.writestr(name, data)
    return path


def write_config(path: Path, content: str) -> Path:
    """Write a project configuration file."""
    path.write_text(content, encoding="utf-8")
    return path


def test_init_creates_loadable_blueprint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """microgallery init writes a blueprint that loads with defaults."""
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(cli, ["init"])

    assert result.exit_code == 0
    assert "Created mgproject.toml." in result.output
    path = tmp_path / CONFIG_FILENAME
    assert path.is_file()
    config = ProjectConfig.load(path)
    assert config.ingest.archives == (tmp_path / "*.zip",)
    assert config.ingest.output_dir == tmp_path / "webp"
    assert config.ingest.quality == 85
    assert config.index.folder == tmp_path / "webp"
    assert config.index.filename == "index.html"


def test_init_does_not_overwrite_existing_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An existing mgproject.toml is preserved."""
    monkeypatch.chdir(tmp_path)
    path = tmp_path / CONFIG_FILENAME
    path.write_text("# custom\n", encoding="utf-8")

    result = CliRunner().invoke(cli, ["init"])

    assert result.exit_code != 0
    assert "already exists" in result.output
    assert path.read_text(encoding="utf-8") == "# custom\n"


def test_project_config_parses_all_options(tmp_path: Path) -> None:
    """All ingest and index parameters are read from mgproject.toml."""
    other = tmp_path / "other.tar"
    config = write_config(
        tmp_path / "project.toml",
        f"""
[ingest]
archives = ["pics-*.zip", "{other.as_posix()}"]
output = "converted"
quality = 70
lossless = true
compression = 6
resize = "1024x"
overwrite = true

[index]
folder = "gallery"
filename = "photos.html"
columns = 2
clickable = false
window_title = "Summer"
gallery_title = "Holiday photos"
footer_text = "Custom footer"
""",
    )

    loaded = ProjectConfig.load(config)

    assert loaded.ingest.archives == (
        tmp_path / "pics-*.zip",
        other,
    )
    assert loaded.ingest.output_dir == tmp_path / "converted"
    assert loaded.ingest.quality == 70
    assert loaded.ingest.lossless is True
    assert loaded.ingest.compression == 6
    assert loaded.ingest.resize is not None
    assert loaded.ingest.resize.max_width == 1024
    assert loaded.ingest.overwrite is True
    settings = loaded.index.gallery_settings()
    assert loaded.index.folder == tmp_path / "gallery"
    assert settings.filename == "photos.html"
    assert settings.columns == 2
    assert settings.clickable is False
    assert settings.window_title == "Summer"
    assert settings.gallery_title == "Holiday photos"
    assert settings.footer_text == "Custom footer"


def test_project_config_rejects_invalid_values(tmp_path: Path) -> None:
    """Invalid option types and ranges produce clear errors."""
    config = write_config(
        tmp_path / "invalid.toml",
        "[ingest]\nquality = 101\n",
    )

    with pytest.raises(ConfigError, match=r"\[ingest\]\.quality"):
        ProjectConfig.load(config)


def test_project_config_rejects_unknown_options(tmp_path: Path) -> None:
    """Typoed configuration options are not silently ignored."""
    config = write_config(
        tmp_path / "unknown.toml",
        "[index]\ncolums = 2\n",
    )

    with pytest.raises(ConfigError, match="colums"):
        ProjectConfig.load(config)


def test_project_config_rejects_invalid_resize(tmp_path: Path) -> None:
    """Invalid resize specifications fail while loading the config."""
    config = write_config(
        tmp_path / "resize.toml",
        '[ingest]\nresize = "huge"\n',
    )

    with pytest.raises(ConfigError, match=r"\[ingest\]\.resize"):
        ProjectConfig.load(config)


def test_discover_config_finds_working_directory_file(tmp_path: Path) -> None:
    """The default config file is discovered in the given directory."""
    assert discover_config(tmp_path) is None
    path = write_config(tmp_path / CONFIG_FILENAME, "[ingest]\n")
    assert discover_config(tmp_path) == path


def test_process_runs_configured_ingest_and_index(tmp_path: Path) -> None:
    """microgallery process ingests archives and builds the gallery."""
    make_archive(
        tmp_path / "archives" / "pics-1.zip",
        {"photo.jpg": make_image()},
    )
    config = write_config(
        tmp_path / CONFIG_FILENAME,
        """
[ingest]
archives = ["archives/pics-*.zip"]
output = "webp"
quality = 70
lossless = true
resize = "4x"

[index]
folder = "webp"
columns = 2
gallery_title = "Configured gallery"
""",
    )

    result = CliRunner().invoke(cli, ["process", "--config", str(config)])

    assert result.exit_code == 0, result.output
    image_path = tmp_path / "webp" / "pics-1-photo.webp"
    assert image_path.is_file()
    assert b"VP8L" in image_path.read_bytes()
    with Image.open(image_path) as image:
        assert image.size == (4, 3)
    html = (tmp_path / "webp" / "index.html").read_text()
    assert "Configured gallery" in html
    assert "w3-half" in html


def test_process_defaults_gallery_folder_to_ingest_output(tmp_path: Path) -> None:
    """process indexes the ingest output when [index].folder is omitted."""
    make_archive(tmp_path / "pics.zip", {"photo.jpg": make_image()})
    config = write_config(
        tmp_path / "project.toml",
        """
[ingest]
archives = ["pics.zip"]
output = "result"
""",
    )

    result = CliRunner().invoke(cli, ["process", "--config", str(config)])

    assert result.exit_code == 0, result.output
    assert (tmp_path / "result" / "index.html").is_file()


def test_ingest_reads_config_and_cli_overrides_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ingest loads defaults from mgproject.toml and CLI options win."""
    monkeypatch.chdir(tmp_path)
    make_archive(tmp_path / "configured.zip", {"photo.jpg": make_image()})
    make_archive(tmp_path / "override.zip", {"other.jpg": make_image()})
    write_config(
        tmp_path / CONFIG_FILENAME,
        """
[ingest]
archives = ["configured.zip"]
output = "from-config"
lossless = true
""",
    )
    runner = CliRunner()

    first = runner.invoke(cli, ["ingest"])
    assert first.exit_code == 0, first.output
    configured = tmp_path / "from-config" / "configured-photo.webp"
    assert configured.is_file()
    assert b"VP8L" in configured.read_bytes()

    second = runner.invoke(
        cli,
        [
            "ingest",
            "--output",
            "from-cli",
            "--lossy",
            "override.zip",
        ],
    )
    assert second.exit_code == 0, second.output
    overridden = tmp_path / "from-cli" / "override-other.webp"
    assert overridden.is_file()
    assert b"VP8 " in overridden.read_bytes()


def test_index_reads_config_and_cli_overrides_it(tmp_path: Path) -> None:
    """index loads presentation settings from mgproject.toml."""
    folder = tmp_path / "webp"
    folder.mkdir()
    Image.new("RGB", (4, 3), color=(10, 20, 30)).save(
        folder / "photo.webp", format="WEBP"
    )
    config = write_config(
        tmp_path / CONFIG_FILENAME,
        """
[index]
folder = "webp"
filename = "gallery.html"
columns = 2
clickable = false
gallery_title = "From config"
""",
    )

    result = CliRunner().invoke(cli, ["index", "--config", str(config)])

    assert result.exit_code == 0, result.output
    html = (folder / "gallery.html").read_text()
    assert "From config" in html
    assert "w3-half" in html
    assert "modal01" not in html


def test_process_requires_configuration_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """process reports a clear error when no mgproject.toml exists."""
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(cli, ["process"])

    assert result.exit_code != 0
    assert "configuration file not found" in result.output


def test_ingest_reports_invalid_config(tmp_path: Path) -> None:
    """Invalid configuration files produce a CLI error."""
    config = write_config(tmp_path / "broken.toml", "[ingest]\nquality = 0\n")

    result = CliRunner().invoke(
        cli,
        [
            "ingest",
            "--config",
            str(config),
            str(make_archive(tmp_path / "pics.zip", {"a.jpg": make_image()})),
        ],
    )

    assert result.exit_code != 0
    assert "[ingest].quality" in result.output


def test_ingest_ignores_invalid_index_section(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ingest only validates the [ingest] configuration section."""
    monkeypatch.chdir(tmp_path)
    make_archive(tmp_path / "pics.zip", {"photo.jpg": make_image()})
    write_config(
        tmp_path / CONFIG_FILENAME,
        """
[ingest]
archives = ["pics.zip"]
output = "webp"

[index]
columns = 99
""",
    )

    result = CliRunner().invoke(cli, ["ingest"])

    assert result.exit_code == 0, result.output
    assert (tmp_path / "webp" / "pics-photo.webp").is_file()


def test_index_ignores_invalid_ingest_section(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """index only validates the [index] configuration section."""
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "webp"
    folder.mkdir()
    Image.new("RGB", (4, 3), color=(10, 20, 30)).save(
        folder / "photo.webp", format="WEBP"
    )
    write_config(
        tmp_path / CONFIG_FILENAME,
        """
[ingest]
quality = 0

[index]
folder = "webp"
""",
    )

    result = CliRunner().invoke(cli, ["index"])

    assert result.exit_code == 0, result.output
    assert (folder / "index.html").is_file()


def test_process_validates_both_config_sections(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """process rejects invalid settings in either configuration section."""
    monkeypatch.chdir(tmp_path)
    make_archive(tmp_path / "pics.zip", {"photo.jpg": make_image()})
    write_config(
        tmp_path / CONFIG_FILENAME,
        """
[ingest]
archives = ["pics.zip"]
output = "webp"

[index]
columns = 99
""",
    )

    result = CliRunner().invoke(cli, ["process"])

    assert result.exit_code != 0
    assert "[index].columns" in result.output
