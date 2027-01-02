"""Post-process generated gallery HTML with local feature patches."""

from __future__ import annotations

from pathlib import Path

from bs4 import BeautifulSoup

MENU_STYLE = """\
.mg-menu {
  position: fixed;
  top: 0;
  right: 0;
  z-index: 1000;
}
.mg-menu-button {
  padding: 14px 20px;
  border: 0;
  background: transparent;
  color: #333;
  font-size: 24px;
  line-height: 1;
  cursor: pointer;
}
.mg-menu-dropdown {
  position: absolute;
  top: 100%;
  right: 0;
  display: none;
  min-width: 140px;
  background: #fff;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
}
.mg-menu-dropdown.mg-open {
  display: block;
}
.mg-menu-item {
  display: block;
  width: 100%;
  padding: 10px 16px;
  border: 0;
  background: transparent;
  color: #333;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.mg-menu-item:hover {
  background: #eee;
}
.mg-modal {
  position: fixed;
  inset: 0;
  z-index: 10000;
  display: none;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  padding: 16px;
  background: rgba(0, 0, 0, 0.5);
}
.mg-modal.mg-open {
  display: flex;
}
.mg-modal-content {
  position: relative;
  box-sizing: border-box;
  width: 100%;
  max-width: 720px;
  max-height: 85vh;
  overflow: auto;
  padding: 24px;
  background: #fff;
  color: #000;
}
.mg-modal-close {
  position: absolute;
  top: 8px;
  right: 12px;
  border: 0;
  background: transparent;
  color: #333;
  font-size: 28px;
  line-height: 1;
  cursor: pointer;
}
.mg-info table {
  width: 100%;
  margin-top: 12px;
  border-collapse: collapse;
}
.mg-info th,
.mg-info td {
  padding: 6px 10px;
  border: 1px solid #ddd;
  text-align: left;
}
.mg-info code {
  padding: 1px 4px;
  background: #f2f2f2;
}"""

MENU_SCRIPT = """\
function mgSetMenu(open) {
  var dropdown = document.getElementById("mg-menu-dropdown");
  var button = document.getElementById("mg-menu-button");
  if (!dropdown || !button) {
    return;
  }
  dropdown.classList.toggle("mg-open", open);
  button.setAttribute("aria-expanded", open ? "true" : "false");
}
function mgToggleMenu() {
  var dropdown = document.getElementById("mg-menu-dropdown");
  if (!dropdown) {
    return;
  }
  mgSetMenu(!dropdown.classList.contains("mg-open"));
}
function mgShowModal(id) {
  var modal = document.getElementById(id);
  if (modal) {
    modal.classList.add("mg-open");
  }
}
function mgHideModal(id) {
  var modal = document.getElementById(id);
  if (modal) {
    modal.classList.remove("mg-open");
  }
}
function mgOpenInfo() {
  mgSetMenu(false);
  mgShowModal("mg-info-modal");
}
function mgCloseInfo() {
  mgHideModal("mg-info-modal");
}
document.addEventListener("keydown", function (event) {
  if (event.key !== "Escape") {
    return;
  }
  mgSetMenu(false);
  document.querySelectorAll(".mg-modal.mg-open").forEach(function (modal) {
    modal.classList.remove("mg-open");
  });
});
document.addEventListener("click", function (event) {
  if (event.target.closest && !event.target.closest("#mg-menu")) {
    mgSetMenu(false);
  }
});"""

MENU_HTML = """\
<div id="mg-menu" class="mg-menu">
  <button id="mg-menu-button" class="mg-menu-button" type="button" aria-label="Menu" aria-expanded="false" aria-controls="mg-menu-dropdown" onclick="mgToggleMenu()">&#9776;</button>
  <div id="mg-menu-dropdown" class="mg-menu-dropdown" role="menu">
    <button class="mg-menu-item" type="button" role="menuitem" onclick="mgOpenInfo()">Info</button>
  </div>
</div>"""

INFO_MODAL_HTML = """\
<div id="mg-info-modal" class="mg-modal" role="dialog" aria-modal="true" aria-labelledby="mg-info-title" onclick="if (event.target === this) { mgCloseInfo(); }">
  <div class="mg-modal-content">
    <button class="mg-modal-close" type="button" aria-label="Close" onclick="mgCloseInfo()">×</button>
    <h2 id="mg-info-title">Info</h2>
    <div id="mg-info-content" class="mg-info"></div>
  </div>
</div>"""

MICROGALLERY_URL = "https://github.com/media-toolbox/microgallery"
MICROGALLERY_DOCS_URL = "https://microgallery.readthedocs.io/"

ABOUT_MENU_ITEM_HTML = """\
<button class="mg-menu-item" type="button" role="menuitem" onclick="mgOpenAbout()">About</button>"""

ABOUT_MODAL_HTML = f"""\
<div id="mg-about-modal" class="mg-modal" role="dialog" aria-modal="true" aria-labelledby="mg-about-title" onclick="if (event.target === this) {{ mgCloseAbout(); }}">
  <div class="mg-modal-content">
    <button class="mg-modal-close" type="button" aria-label="Close" onclick="mgCloseAbout()">×</button>
    <h2 id="mg-about-title">About</h2>
    <div id="mg-about-content" class="mg-about">
      <p><strong>microgallery</strong> turns camera archives into a compact, self-contained WebP photo gallery with a single static <code>index.html</code>.</p>
      <p>Find the project resources online:</p>
      <ul>
        <li><a href="{MICROGALLERY_URL}" target="_blank" rel="noopener noreferrer">GitHub repository</a></li>
        <li><a href="{MICROGALLERY_URL}/issues" target="_blank" rel="noopener noreferrer">Issue tracker</a></li>
        <li><a href="{MICROGALLERY_DOCS_URL}" target="_blank" rel="noopener noreferrer">Read the Docs</a></li>
      </ul>
      <p>Licensed under the GNU Affero General Public License v3.0 or later.</p>
    </div>
  </div>
</div>"""

ABOUT_SCRIPT = """\
function mgOpenAbout() {
  mgSetMenu(false);
  mgShowModal("mg-about-modal");
}
function mgCloseAbout() {
  mgHideModal("mg-about-modal");
}"""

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


def patch_gallery(target: Path, *, extra_html: str | None = None) -> Path:
    """Apply local HTML patches to a generated gallery file."""
    soup = BeautifulSoup(target.read_text(encoding="utf-8"), "html.parser")
    patch_keyboard_navigation(soup)
    patch_menu(soup, extra_html=extra_html)
    patch_about(soup)
    target.write_text(str(soup), encoding="utf-8")
    return target


def _append_script(soup: BeautifulSoup, script: str) -> None:
    """Append an inline script element to the document."""
    element = soup.new_tag("script")
    element.string = script
    (soup.body or soup).append(element)


def _append_style(soup: BeautifulSoup, style: str) -> None:
    """Append an inline style element to the document head."""
    element = soup.new_tag("style")
    element.string = style
    head = soup.head
    if head is None:
        head = soup.new_tag("head")
        if soup.html is not None:
            soup.html.insert(0, head)
        else:
            soup.insert(0, head)
    head.append(element)


def _append_fragment(soup: BeautifulSoup, parent, markup: str) -> None:
    """Parse an HTML fragment and append its nodes to a parent element."""
    fragment = BeautifulSoup(markup, "html.parser")
    while fragment.contents:
        parent.append(fragment.contents[0].extract())


def patch_menu(soup: BeautifulSoup, *, extra_html: str | None = None) -> None:
    """Add the hamburger menu and information dialog to the gallery."""
    if soup.find(id="mg-menu") is not None:
        return
    body = soup.body or soup
    _append_style(soup, MENU_STYLE)
    _append_fragment(soup, body, MENU_HTML)
    modal = BeautifulSoup(INFO_MODAL_HTML, "html.parser")
    content = modal.find(id="mg-info-content")
    fallback = extra_html if extra_html else "<p>No information available.</p>"
    _append_fragment(soup, content, fallback)
    while modal.contents:
        body.append(modal.contents[0].extract())
    _append_script(soup, MENU_SCRIPT)


def patch_about(soup: BeautifulSoup) -> None:
    """Add the About menu item and project information dialog."""
    dropdown = soup.find(id="mg-menu-dropdown")
    if dropdown is None or soup.find(id="mg-about-modal") is not None:
        return
    _append_fragment(soup, dropdown, ABOUT_MENU_ITEM_HTML)
    _append_fragment(soup, soup.body or soup, ABOUT_MODAL_HTML)
    _append_script(soup, ABOUT_SCRIPT)


def patch_keyboard_navigation(soup: BeautifulSoup) -> None:
    """Open, close, and step through the zoom modal with arrow keys."""
    if soup.find(id="modal01") is None or soup.find(id="img01") is None:
        return
    _append_script(soup, KEYBOARD_NAVIGATION_SCRIPT)
