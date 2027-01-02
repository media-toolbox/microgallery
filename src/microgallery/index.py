"""Generate an HTML gallery index from a folder of images."""

from __future__ import annotations

import html
import os
from dataclasses import dataclass
from pathlib import Path

import galmak

from .patches import patch_gallery
from .timestamps import TimestampDetector, TimestampHumanizer

SUPPORTED_EXTENSIONS = frozenset({".gif", ".jpeg", ".jpg", ".png", ".webp"})
GITHUB_REPOSITORY_URL = "https://github.com/media-toolbox/microgallery"


class GalleryBuildError(Exception):
    """Raised when a gallery cannot be generated."""


class GalleryDefaults:
    """Single source of truth for default gallery presentation."""

    filename = "index.html"
    columns = 4
    clickable = True
    footer_text = (
        'Made with <a href="https://github.com/vedranaa/gallery_maker">'
        "gallery-maker</a> and "
        f'<a href="{GITHUB_REPOSITORY_URL}">microgallery</a>.'
    )

    def __init__(
        self,
        timestamp_detector: TimestampDetector | None = None,
        timestamp_humanizer: TimestampHumanizer | None = None,
    ) -> None:
        self._timestamp_detector = timestamp_detector or TimestampDetector()
        self._timestamp_humanizer = timestamp_humanizer or TimestampHumanizer()

    def title_for(self, folder: Path) -> str:
        """Return the default gallery title for a photo folder."""
        if not folder.name:
            return "Gallery"
        title = f"Gallery for {folder.name}"
        texts = [folder.name]
        texts.extend(
            entry.name
            for entry in folder.iterdir()
            if entry.is_file() and entry.suffix.lower() in SUPPORTED_EXTENSIONS
        )
        average = self._timestamp_detector.average(texts)
        if average is not None:
            title += f" » {self._timestamp_humanizer.month_year(average)}"
        return html.escape(title)


@dataclass(frozen=True)
class GallerySettings:
    """Options passed to gallery-maker."""

    filename: str = GalleryDefaults.filename
    columns: int = GalleryDefaults.columns
    clickable: bool = GalleryDefaults.clickable
    window_title: str | None = None
    gallery_title: str | None = None
    footer_text: str | None = None
    extra_html: str | None = None


def build_gallery(folder: Path, settings: GallerySettings | None = None) -> Path:
    """Generate an HTML gallery for images in a folder and return its path."""
    options = settings or GallerySettings()
    defaults = GalleryDefaults()
    photos_folder = folder.resolve()
    if not photos_folder.is_dir():
        raise GalleryBuildError(f"photo folder does not exist: {folder}")
    if not _contains_image(photos_folder):
        raise GalleryBuildError(f"no supported images found in {folder}")
    default_title = defaults.title_for(photos_folder)
    window_title = (
        options.window_title
        if options.window_title is not None
        else default_title
    )
    gallery_title = (
        options.gallery_title
        if options.gallery_title is not None
        else default_title
    )
    footer_text = (
        options.footer_text
        if options.footer_text is not None
        else defaults.footer_text
    )

    # A trailing separator makes gallery-maker write the HTML into this folder.
    galmak.make_gallery(
        f"{photos_folder}{os.sep}",
        nr_columns=options.columns,
        clickable=options.clickable,
        filename=options.filename,
        window_title=window_title,
        gallery_title=gallery_title,
        footer_text=footer_text,
    )
    target = photos_folder / options.filename
    if not target.is_file():
        raise GalleryBuildError(f"gallery-maker did not create {target}")
    return patch_gallery(target, extra_html=options.extra_html)


def _contains_image(folder: Path) -> bool:
    """Return whether a folder directly contains a supported image."""
    return any(
        entry.is_file() and entry.suffix.lower() in SUPPORTED_EXTENSIONS
        for entry in folder.iterdir()
    )
