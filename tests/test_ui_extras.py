"""Tests for the gallery About dialog patch."""

from pathlib import Path

from click.testing import CliRunner
from PIL import Image

from microgallery.cli import cli


def make_webp(path: Path) -> None:
    """Write a small WebP image."""
    Image.new("RGB", (10, 8), color=(40, 80, 120)).save(path, format="WEBP")


def test_gallery_includes_about_menu_item_and_dialog(tmp_path: Path) -> None:
    """The hamburger menu offers an About dialog with project resources."""
    make_webp(tmp_path / "photo.webp")

    result = CliRunner().invoke(cli, ["index", str(tmp_path)])

    assert result.exit_code == 0, result.output
    html = (tmp_path / "index.html").read_text()
    assert ">Info</button>" in html
    assert ">About</button>" in html
    assert html.index(">Info</button>") < html.index(">About</button>")
    assert 'id="mg-about-modal"' in html
    assert "microgallery</strong> turns camera archives" in html
    assert (
        'href="https://github.com/media-toolbox/microgallery"' in html
    )
    assert (
        'href="https://github.com/media-toolbox/microgallery/issues"' in html
    )
    assert 'href="https://microgallery.readthedocs.io/"' in html
    assert "Read the Docs" in html
    assert "function mgOpenAbout()" in html
    assert "function mgCloseAbout()" in html


def test_gallery_about_dialog_keeps_info_dialog(tmp_path: Path) -> None:
    """Adding the About patch does not remove the Info dialog."""
    make_webp(tmp_path / "photo.webp")

    result = CliRunner().invoke(cli, ["index", str(tmp_path)])

    assert result.exit_code == 0, result.output
    html = (tmp_path / "index.html").read_text()
    assert 'id="mg-info-modal"' in html
    assert 'id="mg-info-content"' in html
