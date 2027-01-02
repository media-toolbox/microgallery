"""Tests for HTML gallery generation."""

from pathlib import Path

from click.testing import CliRunner
from PIL import Image

from microgallery.cli import cli
from microgallery.index import GalleryDefaults, GallerySettings


def make_webp(path: Path) -> None:
    """Write a small WebP image."""
    Image.new("RGB", (10, 8), color=(40, 80, 120)).save(path, format="WEBP")


def test_gallery_settings_share_defaults() -> None:
    """GallerySettings uses the central GalleryDefaults values."""
    settings = GallerySettings()

    assert settings.filename == GalleryDefaults.filename
    assert settings.columns == GalleryDefaults.columns
    assert settings.clickable == GalleryDefaults.clickable


def test_index_generates_html_for_webp_folder(tmp_path: Path) -> None:
    """The index subcommand creates index.html inside the photo folder."""
    make_webp(tmp_path / "photo-a.webp")
    make_webp(tmp_path / "photo-b.webp")

    result = CliRunner().invoke(cli, ["index", str(tmp_path)])

    assert result.exit_code == 0
    target = tmp_path / "index.html"
    assert target.is_file()
    html = target.read_text()
    assert "<!DOCTYPE html>" in html
    assert 'src="photo-a.webp"' in html
    assert 'src="photo-b.webp"' in html
    expected_title = f"Gallery for {tmp_path.name}"
    assert f"<title>{expected_title}</title>" in html
    assert f">{expected_title}</span>" in html
    assert (
        'Made with '
        '<a href="https://github.com/vedranaa/gallery_maker">gallery-maker</a>'
        ' and <a href="https://github.com/media-toolbox/microgallery">'
        "microgallery</a>." in html
    )


def test_index_applies_custom_settings(tmp_path: Path) -> None:
    """Gallery options are passed through to gallery-maker."""
    make_webp(tmp_path / "photo.webp")

    result = CliRunner().invoke(
        cli,
        [
            "index",
            "--filename",
            "gallery.html",
            "--columns",
            "2",
            "--no-clickable",
            "--window-title",
            "Summer",
            "--gallery-title",
            "Holiday photos",
            str(tmp_path),
        ],
    )

    assert result.exit_code == 0
    html = (tmp_path / "gallery.html").read_text()
    assert "<title>Summer</title>" in html
    assert "Holiday photos" in html
    assert "w3-half" in html
    assert "modal01" not in html


def test_index_overrides_single_default_title(tmp_path: Path) -> None:
    """Explicit title options only override their respective slot."""
    folder = tmp_path / "Summer Photos"
    folder.mkdir()
    make_webp(folder / "photo.webp")

    result = CliRunner().invoke(
        cli,
        ["index", "--gallery-title", "Holiday photos", str(folder)],
    )

    assert result.exit_code == 0
    html = (folder / "index.html").read_text()
    assert "<title>Gallery for Summer Photos</title>" in html
    assert ">Holiday photos</span>" in html


def test_index_escapes_derived_folder_title(tmp_path: Path) -> None:
    """Special characters in the folder name are escaped in default titles."""
    folder = tmp_path / "Photos & Fun"
    folder.mkdir()
    make_webp(folder / "photo.webp")

    result = CliRunner().invoke(cli, ["index", str(folder)])

    assert result.exit_code == 0
    html = (folder / "index.html").read_text()
    assert "<title>Gallery for Photos &amp; Fun</title>" in html


def test_index_default_title_uses_folder_timestamp(tmp_path: Path) -> None:
    """A timestamp in the folder name is included in default titles."""
    folder = tmp_path / "2006-04"
    folder.mkdir()
    make_webp(folder / "photo.webp")

    result = CliRunner().invoke(cli, ["index", str(folder)])

    assert result.exit_code == 0
    html = (folder / "index.html").read_text()
    expected_title = "Gallery for 2006-04 » April 2006"
    assert f"<title>{expected_title}</title>" in html
    assert f">{expected_title}</span>" in html


def test_index_default_title_uses_image_timestamps(tmp_path: Path) -> None:
    """Average timestamp from image filenames enriches the default title."""
    folder = tmp_path / "Grace"
    folder.mkdir()
    make_webp(folder / "Grace pics-20270101T000000Z-1-001-A.webp")
    make_webp(folder / "Grace pics-20270103T000000Z-1-002-B.webp")

    result = CliRunner().invoke(cli, ["index", str(folder)])

    assert result.exit_code == 0
    html = (folder / "index.html").read_text()
    expected_title = "Gallery for Grace » January 2027"
    assert f"<title>{expected_title}</title>" in html
    assert f">{expected_title}</span>" in html


def test_index_help_describes_default_footer() -> None:
    """The index help text mentions both credited projects."""
    result = CliRunner().invoke(cli, ["index", "--help"])

    assert result.exit_code == 0
    output = " ".join(result.output.split())
    assert "gallery-maker and microgallery credit" in output


def test_index_rejects_empty_folder(tmp_path: Path) -> None:
    """A folder without supported images produces a clear error."""
    result = CliRunner().invoke(cli, ["index", str(tmp_path)])

    assert result.exit_code != 0
    assert "no supported images found" in result.output
