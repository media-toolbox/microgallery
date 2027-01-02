"""Tests for resize specification parsing and image scaling."""

import pytest
from PIL import Image

from microgallery.resize import ResizeError, ResizeSpec


@pytest.mark.parametrize(
    ("expression", "size", "expected"),
    [
        ("25%", (400, 200), (100, 50)),
        ("50%", (401, 201), (200, 100)),
        ("240x", (1000, 500), (240, 120)),
        ("240x", (200, 100), (200, 100)),
        ("x480", (300, 960), (150, 480)),
        ("x480", (100, 200), (100, 200)),
        ("240x480", (1200, 600), (240, 120)),
        ("240x480", (600, 1200), (240, 480)),
        ("240X", (1000, 500), (240, 120)),
    ],
)
def test_resize_spec_preserves_proportions(
    expression: str, size: tuple[int, int], expected: tuple[int, int]
) -> None:
    """Percentage and pixel limits resize without changing proportions."""
    image = Image.new("RGB", size)

    resized = ResizeSpec.parse(expression).apply(image)

    assert resized.size == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("25%", "25%"),
        ("240x", "240x>"),
        ("x480", "x480>"),
        ("240x480", "240x480>"),
    ],
)
def test_resize_spec_builds_imagemagick_geometry(
    expression: str, expected: str
) -> None:
    """Resize specifications translate to ImageMagick resize geometry."""
    assert ResizeSpec.parse(expression).imagemagick_geometry() == expected


def test_resize_spec_returns_same_image_when_unchanged() -> None:
    """No-op resize specifications avoid copying the image."""
    image = Image.new("RGB", (200, 100))

    assert ResizeSpec.parse("100%").apply(image) is image
    assert ResizeSpec.parse("240x").apply(image) is image


@pytest.mark.parametrize(
    "expression",
    ["", "0%", "x", "240", "240x0", "x0", "0x240", "abc", "12.5"],
)
def test_resize_spec_rejects_invalid_expressions(expression: str) -> None:
    """Invalid resize expressions raise a descriptive error."""
    with pytest.raises(ResizeError):
        ResizeSpec.parse(expression)
