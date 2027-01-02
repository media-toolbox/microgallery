"""Tests for the gallery information dialog and statistics report."""

import io
import zipfile
from pathlib import Path

from click.testing import CliRunner
from PIL import Image

from microgallery.cli import cli
from microgallery.reporting import IngestSummary


def make_image(color: tuple[int, int, int] = (120, 80, 40)) -> bytes:
    """Create a small JPEG in memory."""
    image = Image.new("RGB", (8, 6), color=color)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


def make_archive(path: Path) -> Path:
    """Write a ZIP archive with one JPEG member."""
    with zipfile.ZipFile(path, "w") as bundle:
        bundle.writestr("photo.jpg", make_image())
    return path


def make_webp(path: Path) -> None:
    """Write a small WebP image."""
    Image.new("RGB", (10, 8), color=(40, 80, 120)).save(path, format="WEBP")


def test_index_renders_ingest_report_in_info_dialog(tmp_path: Path) -> None:
    """Index embeds a formatted ingest report in the Info modal."""
    output = tmp_path / "webp"
    ingest = CliRunner().invoke(
        cli,
        [
            "ingest",
            "--resize",
            "50%",
            "-o",
            str(output),
            str(make_archive(tmp_path / "pics.zip")),
        ],
    )
    assert ingest.exit_code == 0, ingest.output

    result = CliRunner().invoke(cli, ["index", str(output)])

    assert result.exit_code == 0, result.output
    html = (output / "index.html").read_text()
    assert 'id="mg-menu"' in html
    assert "Info" in html
    assert 'id="mg-info-modal"' in html
    assert "Processed " in html
    assert "1 archive(s): 1 images converted, 0 skipped, 0 failed." in html
    assert "The result is " in html
    assert "The shrinking parameters were " in html
    assert "<code>--resize 50%" in html
    assert 'class="mg-report-table"' in html
    assert '<th scope="row">Count</th>' in html
    assert "Enjoy your gallery." in html


def test_index_info_dialog_has_fallback_without_metadata(
    tmp_path: Path,
) -> None:
    """The Info dialog still opens when no metadata or custom HTML exists."""
    make_webp(tmp_path / "photo.webp")

    result = CliRunner().invoke(cli, ["index", str(tmp_path)])

    assert result.exit_code == 0, result.output
    html = (tmp_path / "index.html").read_text()
    assert 'id="mg-info-modal"' in html
    assert "No information available." in html
    assert "Processed " not in html


def test_index_accepts_custom_extra_html(tmp_path: Path) -> None:
    """The generic HTML inlet supplies arbitrary Info dialog content."""
    make_webp(tmp_path / "photo.webp")

    result = CliRunner().invoke(
        cli,
        [
            "index",
            "--extra-html",
            '<p id="custom-report">Hello <strong>world</strong>.</p>',
            str(tmp_path),
        ],
    )

    assert result.exit_code == 0, result.output
    html = (tmp_path / "index.html").read_text()
    assert '<p id="custom-report">Hello <strong>world</strong>.</p>' in html
    assert "No information available." not in html


def test_index_reads_extra_html_from_config(tmp_path: Path) -> None:
    """The [index].extra_html option feeds the same generic HTML inlet."""
    output = tmp_path / "webp"
    output.mkdir()
    make_webp(output / "photo.webp")
    config = tmp_path / "mgproject.toml"
    config.write_text(
        """
[index]
folder = "webp"
extra_html = "<p class='config-report'>Configured report.</p>"
""",
        encoding="utf-8",
    )

    result = CliRunner().invoke(cli, ["index", "--config", str(config)])

    assert result.exit_code == 0, result.output
    html = (output / "index.html").read_text()
    assert '<p class="config-report">Configured report.</p>' in html


def test_render_html_escapes_report_values() -> None:
    """HTML report rendering escapes metadata and wraps parameters in code."""
    summary = IngestSummary(
        input_archives=1,
        input_size_bytes=1000,
        input_items=2,
        converted=2,
        skipped=0,
        failed=0,
        output_size_bytes=500,
        output_items=2,
        parameters="--resize <x> --lossy",
    )

    rendered = summary.render_html()

    assert "<p>Processed 1000 B in 1 archive(s): 2 images converted" in rendered
    assert (
        "<p>The shrinking parameters were "
        "<code>--resize &lt;x&gt; --lossy</code>.</p>" in rendered
    )
    assert '<table class="mg-report-table">' in rendered
    assert "<p>Enjoy your gallery.</p>" in rendered
