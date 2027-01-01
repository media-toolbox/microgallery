"""Tests for the microgallery command-line interface."""

from click.testing import CliRunner

from microgallery import __version__
from microgallery.cli import cli


def test_version() -> None:
    """The CLI reports the package version."""
    result = CliRunner().invoke(cli, ["--version"])

    assert result.exit_code == 0
    assert __version__ in result.output


def test_help() -> None:
    """The CLI displays its description."""
    result = CliRunner().invoke(cli, ["--help"])

    assert result.exit_code == 0
    assert "Create a compact WebP photo gallery." in result.output
