# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2022 FreeCAD Project Association
# SPDX-FileNotice: Part of the AddonManager.

################################################################################
#                                                                              #
#   This addon is free software: you can redistribute it and/or modify         #
#   it under the terms of the GNU Lesser General Public License as             #
#   published by the Free Software Foundation, either version 2.1              #
#   of the License, or (at your option) any later version.                     #
#                                                                              #
#   This addon is distributed in the hope that it will be useful,              #
#   but WITHOUT ANY WARRANTY; without even the implied warranty                #
#   of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.                    #
#   See the GNU Lesser General Public License for more details.                #
#                                                                              #
#   You should have received a copy of the GNU Lesser General Public           #
#   License along with this addon. If not, see https://www.gnu.org/licenses    #
#                                                                              #
################################################################################

import html
import re

import addonmanager_freecad_interface as fci

from PySideWrapper import QtCore, QtGui, QtWidgets

from typing import Optional

# Qt silently drops any image that has no alt text
DEFAULT_ALT_TEXT = "Image"

IMAGE_TAG = re.compile(r"""<img\b(?:"[^"]*"|'[^']*'|[^>"'])*>""", re.IGNORECASE)
LINKED_IMAGE = re.compile(
    r"(?P<link><a\b[^>]*>)\s*(?P<image>!\[[^\]]*\]\([^)]*\))\s*</a\s*>", re.IGNORECASE
)
HTML_BLOCK = re.compile(
    r"<(?P<tag>p|div|center|span|h[1-6])\b[^>]*>"
    r"(?P<contents>(?:(?!</?(?P=tag)\b).)*)"
    r"</(?P=tag)\s*>",
    re.IGNORECASE | re.DOTALL,
)

# Code must be displayed exactly as written, and Qt displays the images in an HTML table by itself
PROTECTED = re.compile(
    r"^[ \t]*(?P<fence>`{3,}|~{3,}).*?(?:^[ \t]*(?P=fence)[`~]*[ \t]*$|\Z)"
    r"|(?<!`)(?P<ticks>`+)(?!`)(?:(?!\n\s*\n).)+?(?<!`)(?P=ticks)(?!`)"
    r"|(?P<table><table\b.*?</table\s*>)"
    r"|(?:\A|(?<=\n\n))(?P<indented>(?: {4}|\t)[ \t]*(?![<!\[`~\s])[^\n]*(?:\n(?: {4}|\t)[^\n]*)*)",
    re.IGNORECASE | re.DOTALL | re.MULTILINE,
)
# Qt discards everything after one of these unless it is explicitly closed
VOID_TAG = re.compile(
    r"""<(?P<contents>(?:img|br|hr)\b(?:"[^"]*"|'[^']*'|[^>"'])*?)\s*/?>""", re.IGNORECASE
)
LIST_ITEM = re.compile(r"(?:[-*+]|\d+[.)])\s")


class WidgetReadmeBrowser(QtWidgets.QTextBrowser):
    """A QTextBrowser widget that emits signals for each requested image resource, allowing an external controller
    to load and re-deliver those images. Once all resources have been re-delivered, the original data is redisplayed
    with the images in-line. Call setUrl prior to calling setMarkdown or setHtml to ensure URLs are resolved
    correctly."""

    load_resource = QtCore.Signal(str)  # Str is a URL to a resource
    follow_link = QtCore.Signal(str)  # Str is a URL to another page

    def __init__(self, parent: QtWidgets.QWidget = None):
        super().__init__(parent)
        self.image_map = {}
        self.url = ""
        self.stop = False
        self.setOpenExternalLinks(True)

    def setUrl(self, url: str):
        """Set the base URL of the page. Used to resolve relative URLs in the page source."""
        self.url = url

    def setMarkdown(self, md: str):
        """Provides an optional fallback to the markdown library for older versions of Qt (prior to 5.15) that did not
        have native markdown support. Lacking that, plaintext is displayed."""
        geometry = self.geometry()
        if hasattr(super(), "setMarkdown"):

            super().setMarkdown(self._clean_markdown(md))
        else:
            try:
                import markdown

                self.setHtml(markdown.markdown(md))
            except ImportError:
                self.setText(md)
                fci.Console.Warning(
                    "Qt < 5.15 and no `import markdown` -- falling back to plain text display\n"
                )
        self.setGeometry(geometry)

    def _clean_markdown(self, md: str) -> str:
        """Rewrite the HTML that Qt's Markdown renderer cannot display as the equivalent Markdown."""
        protected = []

        def protect(match: re.Match) -> str:
            if match.group("indented") and self._is_in_list(match):
                return match.group()
            text = match.group()
            protected.append(VOID_TAG.sub(r"<\g<contents> />", text) if match["table"] else text)
            return f"\0{len(protected) - 1}\0"

        cleaned = md.replace("\0", "").replace("\r\n", "\n")
        cleaned = re.sub(r"<!--.*?-->", "", cleaned, flags=re.DOTALL)
        cleaned = PROTECTED.sub(protect, cleaned)
        cleaned = re.sub(r"<br\s*/?>", r"\n", cleaned, flags=re.IGNORECASE)
        cleaned = self._unwrap_html_images(cleaned)
        cleaned = IMAGE_TAG.sub(self._image_tag_to_markdown, cleaned)
        cleaned = LINKED_IMAGE.sub(self._linked_image_to_markdown, cleaned)
        cleaned = re.sub(r"!\[\s*\]\(", f"![{DEFAULT_ALT_TEXT}](", cleaned)
        return re.sub(r"\0(\d+)\0", lambda match: protected[int(match.group(1))], cleaned)

    @staticmethod
    def _is_in_list(match: re.Match) -> bool:
        """Whether indented text continues a list item, which means that it is not code."""
        for line in reversed(match.string[: match.start()].splitlines()):
            if LIST_ITEM.match(line.lstrip()):
                return True
            if line and not line[0].isspace():
                return False
        return False

    @staticmethod
    def _unwrap_html_images(md: str) -> str:
        """Remove the HTML elements that surround images, since Markdown is not interpreted inside
        of an HTML block. Works from the innermost element outward."""

        def unwrap(match: re.Match) -> str:
            contents = match.group("contents")
            if not IMAGE_TAG.search(contents) and "![" not in contents:
                return match.group()
            lines = [line.strip() for line in contents.strip().splitlines()]
            text_before = match.string[: match.start()].rpartition("\n")[2]
            if text_before.strip():
                return " ".join(lines)
            return "\n\n" + "\n".join(lines) + "\n\n"

        previous = None
        while md != previous:
            previous = md
            md = HTML_BLOCK.sub(unwrap, md)
        return md

    @staticmethod
    def _attribute(tag: str, name: str) -> str:
        """The value of an attribute of an HTML tag, or an empty string if it has none."""
        match = re.search(
            rf"""(?<![\w-]){name}\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", tag, re.IGNORECASE
        )
        return html.unescape(next(filter(None, match.groups()), "")).strip() if match else ""

    @classmethod
    def _image_tag_to_markdown(cls, match: re.Match) -> str:
        source = cls._attribute(match.group(), "src")
        if not source:
            return match.group()
        alt_text = re.sub(r"[\[\]\\\s]+", " ", cls._attribute(match.group(), "alt")).strip()
        return f"![{alt_text}]({cls._escape_url(source)})"

    @classmethod
    def _linked_image_to_markdown(cls, match: re.Match) -> str:
        target = cls._attribute(match.group("link"), "href")
        image = match.group("image")
        return f"[{image}]({cls._escape_url(target)})" if target else image

    @staticmethod
    def _escape_url(url: str) -> str:
        return url.replace(" ", "%20").replace("(", "%28").replace(")", "%29")

    def set_resource(self, resource_url: str, image: Optional[QtGui.QImage]):
        """Once a resource has been fetched (or the fetch has failed), this method should be used to inform the widget
        that the resource has been loaded. Note that the incoming image is scaled to 97% of the widget width if it is
        larger than that."""
        self.image_map[resource_url] = self._ensure_appropriate_width(image)

    def loadResource(self, resource_type: int, name: QtCore.QUrl) -> object:
        """Callback for resource loading. Called automatically by underlying Qt
        code when external resources are needed for rendering. In particular,
        here it is used to download and cache (in RAM) the images needed for the
        README and Wiki pages."""
        if resource_type == QtGui.QTextDocument.ImageResource and not self.stop:
            full_url = self._create_full_url(name.toString())
            if full_url not in self.image_map:
                self.load_resource.emit(full_url)
                self.image_map[full_url] = None
            return self.image_map[full_url]
        elif resource_type == QtGui.QTextDocument.MarkdownResource:
            self.follow_link.emit(name.toString())
            return self.toMarkdown()
        elif resource_type == QtGui.QTextDocument.HtmlResource:
            self.follow_link.emit(name.toString())
            return self.toHtml()
        return super().loadResource(resource_type, name)

    def _ensure_appropriate_width(self, image: QtGui.QImage) -> QtGui.QImage:
        """Shrink an image that is too wide for the widget, keeping enough pixels for it to be sharp
        on a high-resolution screen."""
        available_width = int(self.width() * 0.97)
        if available_width <= 0 or image.width() <= available_width:
            return image
        pixel_width = min(image.width(), int(available_width * self.devicePixelRatioF()))
        scaled = image.scaledToWidth(pixel_width, QtCore.Qt.SmoothTransformation)
        scaled.setDevicePixelRatio(pixel_width / available_width)
        return scaled

    def _create_full_url(self, url: str) -> str:
        if url.startswith("http"):
            return url
        if not self.url:
            return url
        lhs, slash, _ = self.url.rpartition("/")
        return lhs + slash + url
