"""Resize specifications for image conversion."""

from __future__ import annotations

import re
from dataclasses import dataclass

from PIL import Image


class ResizeError(ValueError):
    """Raised when a resize specification is invalid."""


@dataclass(frozen=True)
class ResizeSpec:
    """A parsed resize specification that preserves image proportions."""

    percent: float | None = None
    max_width: int | None = None
    max_height: int | None = None

    @classmethod
    def parse(cls, expression: str) -> ResizeSpec:
        """Parse expressions like 25%, 240x, x480, or 240x480."""
        value = expression.strip().lower()
        percent_match = re.fullmatch(r"(\d+(?:\.\d+)?)%", value)
        if percent_match:
            percent = float(percent_match.group(1))
            if percent <= 0:
                raise ResizeError("percentage must be greater than zero")
            return cls(percent=percent)

        dimensions_match = re.fullmatch(r"(\d*)x(\d*)", value)
        if dimensions_match:
            width_text, height_text = dimensions_match.groups()
            if not width_text and not height_text:
                raise ResizeError("resize dimensions cannot be empty")
            width = int(width_text) if width_text else None
            height = int(height_text) if height_text else None
            if (width is not None and width <= 0) or (
                height is not None and height <= 0
            ):
                raise ResizeError("dimensions must be greater than zero")
            return cls(max_width=width, max_height=height)

        raise ResizeError("expected PERCENT%, WIDTHx, xHEIGHT, or WIDTHxHEIGHT")

    def apply(self, image: Image.Image) -> Image.Image:
        """Return a proportionally resized copy of the image."""
        width, height = image.size
        if self.percent is not None:
            scale = self.percent / 100
            target = (
                max(1, round(width * scale)),
                max(1, round(height * scale)),
            )
        else:
            scale = 1.0
            if self.max_width is not None and width > self.max_width:
                scale = min(scale, self.max_width / width)
            if self.max_height is not None and height > self.max_height:
                scale = min(scale, self.max_height / height)
            if scale >= 1.0:
                return image.copy()
            target = (
                max(1, round(width * scale)),
                max(1, round(height * scale)),
            )

        if target == (width, height):
            return image.copy()
        return image.resize(target, Image.Resampling.LANCZOS)
