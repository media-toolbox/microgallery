"""Tests for keyboard navigation patches in generated galleries."""

from pathlib import Path

from click.testing import CliRunner
from PIL import Image

from microgallery.cli import cli


def make_webp(path: Path) -> None:
    """Write a small WebP image."""
    Image.new("RGB", (10, 8), color=(40, 80, 120)).save(path, format="WEBP")


def test_gallery_installs_keyboard_navigation(tmp_path: Path) -> None:
    """Clickable galleries get arrow-key navigation for the zoom modal."""
    make_webp(tmp_path / "photo-a.webp")
    make_webp(tmp_path / "photo-b.webp")

    result = CliRunner().invoke(cli, ["index", str(tmp_path)])

    assert result.exit_code == 0, result.output
    html = (tmp_path / "index.html").read_text()
    assert 'id="modal01"' in html
    assert 'document.addEventListener("keydown"' in html
    assert "getBoundingClientRect" in html
    for key in ("ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"):
        assert f'"{key}"' in html
    assert 'modalImage.src = image.src' in html
    assert 'modalImage.src = images[index].src' in html


def test_gallery_without_clickable_skips_keyboard_navigation(
    tmp_path: Path,
) -> None:
    """Non-clickable galleries have no zoom modal or arrow-key script."""
    make_webp(tmp_path / "photo.webp")

    result = CliRunner().invoke(
        cli, ["index", "--no-clickable", str(tmp_path)]
    )

    assert result.exit_code == 0, result.output
    html = (tmp_path / "index.html").read_text()
    assert "modal01" not in html
    assert "ArrowDown" not in html
