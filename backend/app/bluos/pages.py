# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Reads the device web UI's HTML pages: diagnostics and upgrade.

A page comes from whatever answers as a player, so it may be hostile. Patterns
that search the whole page can take time that grows with a power of its size, and
that stops the event loop for every player. ``HTMLParser`` reads a page in one
pass, and the caller caps the page at ``MAX_PAGE_BYTES`` first.
"""

from __future__ import annotations

from html.parser import HTMLParser

# These pages are a few KB. A bigger reply is not one of them.
MAX_PAGE_BYTES = 256 * 1024

_LABEL_CLASS = "ui-block-a"
_VALUE_CLASS = "ui-block-b"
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


class _PageText(HTMLParser):
    """Collects the page's text, its label and value blocks, and its content block."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        # Each run of text, and whether an element was opened since the run before it.
        self.runs: list[tuple[bool, str]] = []
        self.pairs: list[tuple[str, str]] = []
        # Text of the first ``data-role="content"`` element, or None without one.
        self.content: list[str] | None = None
        self._in_content = False
        self._opened = False
        self._block = ""
        self._block_text: list[str] = []
        self._label: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._opened = True
        values = dict(attrs)
        if self.content is None and values.get("data-role") == "content":
            self.content = []
            self._in_content = True
        if tag != "div":
            return
        classes = (values.get("class") or "").split()
        for name in (_LABEL_CLASS, _VALUE_CLASS):
            if name in classes:
                self._block = name
                self._block_text = []

    def handle_endtag(self, tag: str) -> None:
        if tag != "div":
            return
        self._in_content = False
        text = _collapse("".join(self._block_text))
        if self._block == _LABEL_CLASS:
            self._label = text
        elif self._block == _VALUE_CLASS and self._label is not None:
            self.pairs.append((self._label, text))
            self._label = None
        self._block = ""

    def handle_data(self, data: str) -> None:
        if self._block:
            self._block_text.append(data)
        text = _collapse(data)
        if not text:
            return
        if self._in_content and self.content is not None:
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
    chunks = page.content if page.content is not None else [text for _opened, text in page.runs]
    message = " ".join(chunks)
    lowered = message.lower()
    if "no update available" in lowered:
        return False, message
    if "update available" in lowered or "i want it now" in lowered:
        return True, message
    return False, message or "Upgrade status unknown."
