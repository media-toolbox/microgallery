"""Post-process generated gallery HTML with local feature patches."""

from __future__ import annotations

from pathlib import Path

from bs4 import BeautifulSoup

KEYBOARD_NAVIGATION_SCRIPT = """\
(function () {
  var modal = document.getElementById("modal01");
  var modalImage = document.getElementById("img01");
  if (!modal || !modalImage) {
    return;
  }

  function galleryImages() {
    return Array.from(
      document.querySelectorAll(".w3-main .w3-row-padding img")
    ).filter(function (image) {
      return image.id !== "modal01" && image.id !== "img01";
    });
  }

  function modalIsOpen() {
    return window.getComputedStyle(modal).display !== "none";
  }

  function openModal(image) {
    if (!image) {
      return;
    }
    modalImage.src = image.src;
    modal.style.display = "block";
  }

  function closeModal() {
    modal.style.display = "none";
  }

  function stepImage(delta) {
    var images = galleryImages();
    if (!images.length) {
      return;
    }
    var index = images.findIndex(function (image) {
      return image.src === modalImage.src;
    });
    if (index < 0) {
      index = 0;
    }
    index = (index + delta + images.length) % images.length;
    modalImage.src = images[index].src;
  }

  function firstVisibleImage() {
    var viewportHeight =
      window.innerHeight || document.documentElement.clientHeight;
    var visible = galleryImages().filter(function (image) {
      var rect = image.getBoundingClientRect();
      return rect.bottom > 0 && rect.top < viewportHeight;
    });
    visible.sort(function (a, b) {
      var rectA = a.getBoundingClientRect();
      var rectB = b.getBoundingClientRect();
      return rectA.top - rectB.top || rectA.left - rectB.left;
    });
    return visible[0] || null;
  }

  document.addEventListener("keydown", function (event) {
    var target = event.target;
    if (
      target &&
      (target.isContentEditable ||
        /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))
    ) {
      return;
    }
    if (event.key === "ArrowDown") {
      if (!modalIsOpen()) {
        var image = firstVisibleImage();
        if (image) {
          openModal(image);
          event.preventDefault();
        }
      }
    } else if (event.key === "ArrowUp") {
      if (modalIsOpen()) {
        closeModal();
        event.preventDefault();
      }
    } else if (event.key === "ArrowLeft") {
      if (modalIsOpen()) {
        stepImage(-1);
        event.preventDefault();
      }
    } else if (event.key === "ArrowRight") {
      if (modalIsOpen()) {
        stepImage(1);
        event.preventDefault();
      }
    }
  });
})();"""


def patch_gallery(target: Path) -> Path:
    """Apply local HTML patches to a generated gallery file."""
    soup = BeautifulSoup(target.read_text(encoding="utf-8"), "html.parser")
    patch_keyboard_navigation(soup)
    target.write_text(str(soup), encoding="utf-8")
    return target


def _append_script(soup: BeautifulSoup, script: str) -> None:
    """Append an inline script element to the document."""
    element = soup.new_tag("script")
    element.string = script
    (soup.body or soup).append(element)


def patch_keyboard_navigation(soup: BeautifulSoup) -> None:
    """Open, close, and step through the zoom modal with arrow keys."""
    if soup.find(id="modal01") is None or soup.find(id="img01") is None:
        return
    _append_script(soup, KEYBOARD_NAVIGATION_SCRIPT)
