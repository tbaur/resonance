# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Reads the device web UI's HTML pages: diagnostics and upgrade.

A page comes from whatever answers as a player, so it may be hostile. Patterns
that search the whole page can take time that grows with a power of its size, and
that stops the event loop for every player. ``HTMLParser`` reads a page in one
pass, and the caller caps the page at ``MAX_PAGE_BYTES`` first.

There are two layouts. BluOS 4.18 lists the diagnostics in ``<dt>`` and ``<dd>`` and
puts the page's message in a ``bs-content`` element. Older firmware uses jQuery Mobile
blocks (``ui-block-a`` and ``ui-block-b``) and ``data-role="content"``.
"""

from __future__ import annotations

from html.parser import HTMLParser

# These pages are a few KB. A bigger reply is not one of them.
MAX_PAGE_BYTES = 256 * 1024

_LABEL_CLASS = "ui-block-a"
_VALUE_CLASS = "ui-block-b"
_CONTENT_CLASS = "bs-content"
# Their text is code. It is not part of what the page says.
_CODE_TAGS = frozenset({"script", "style"})
_DIAGNOSTICS_KEYS = {
    "connected to network": "network_name",
    "signal strength": "signal_strength",
    "ip address": "web_ip",
    "mac address": "web_mac",
    "bluos version": "web_fw",
    "uptime": "uptime",
    "total songs": "total_songs",
}


def _collapse(text: str) -> str:
    return " ".join(text.split())


def _block_kind(tag: str, classes: list[str]) -> str:
    """``label`` or ``value`` when this element holds one, else an empty string."""
    if tag == "dt" or (tag == "div" and _LABEL_CLASS in classes):
        return "label"
    if tag == "dd" or (tag == "div" and _VALUE_CLASS in classes):
        return "value"
    return ""


class _PageText(HTMLParser):
    """Collects the page's text, its label and value blocks, and its content element."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        # Each run of text, and whether an element was opened since the run before it.
        self.runs: list[tuple[bool, str]] = []
        self.pairs: list[tuple[str, str]] = []
        # Text of the first content element, or None on a page without one.
        self.content: list[str] | None = None
        # The content element's tag, and how many elements with that tag are open in it.
        self._content_tag = ""
        self._content_depth = 0
        self._opened = False
        self._in_code = False
        self._block = ""
        self._block_tag = ""
        self._block_text: list[str] = []
        self._label: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._opened = True
        self._in_code = tag in _CODE_TAGS
        values = dict(attrs)
        classes = (values.get("class") or "").split()
        if self._content_depth and tag == self._content_tag:
            self._content_depth += 1
        elif self.content is None and (
            values.get("data-role") == "content" or _CONTENT_CLASS in classes
        ):
            self.content = []
            self._content_tag = tag
            self._content_depth = 1
        kind = _block_kind(tag, classes)
        if kind:
            # HTML lets a page leave out </dt> and </dd>. The next one ends the last.
            self._end_block()
            self._block = kind
            self._block_tag = tag

    def handle_endtag(self, tag: str) -> None:
        self._in_code = False
        if self._content_depth and tag == self._content_tag:
            self._content_depth -= 1
        if tag == self._block_tag:
            self._end_block()

    def _end_block(self) -> None:
        text = _collapse("".join(self._block_text))
        if self._block == "label":
            self._label = text
        elif self._block == "value" and self._label is not None:
            self.pairs.append((self._label, text))
            self._label = None
        self._block = ""
        self._block_tag = ""
        self._block_text = []

    def close(self) -> None:
        super().close()
        self._end_block()

    def handle_data(self, data: str) -> None:
        if self._in_code:
            return
        if self._block:
            self._block_text.append(data)
        text = _collapse(data)
        if not text:
            return
        if self._content_depth and self.content is not None:
            self.content.append(text)
        self.runs.append((self._opened, text))
        self._opened = False


def _read(html: str) -> _PageText:
    page = _PageText()
    page.feed(html)
    page.close()
    return page


def _uptime_after_label(runs: list[tuple[bool, str]]) -> str:
    """The text after an ``Uptime:`` label on a page without the usual blocks."""
    for (_opened, label), (in_element, value) in zip(runs, runs[1:], strict=False):
        if label.lower().endswith("uptime:"):
            # Another label here means that the player left its uptime empty.
            if value.endswith(":"):
                return ""
            # Loose text may run on into other words. An element holds only the value.
            return value if in_element else value.split()[0]
    return ""


def parse_diagnostics(html: str) -> dict[str, str]:
    """The known fields of ``/diagnostics``. A field that the page lacks is left out."""
    page = _read(html)
    found: dict[str, str] = {}
    has_uptime_row = False
    for label, value in page.pairs:
        key = _DIAGNOSTICS_KEYS.get(label.removesuffix(":").rstrip().lower())
        has_uptime_row = has_uptime_row or key == "uptime"
        if key and value:
            found[key] = value
    if not has_uptime_row:
        uptime = _uptime_after_label(page.runs)
        if uptime:
            found["uptime"] = uptime
    return found


def parse_upgrade(html: str) -> tuple[bool, str]:
    """Whether ``/upgrade`` offers an update, and the message it shows."""
    page = _read(html)
    text = " ".join(run for _opened, run in page.runs)
    message = text if page.content is None else " ".join(page.content)
    # Search the whole page. A notice in the header counts as much as one in the content.
    lowered = text.lower()
    if "no update available" in lowered:
        return False, message or text
    if "update available" in lowered or "i want it now" in lowered:
        return True, message or text
    return False, message or "Upgrade status unknown."
