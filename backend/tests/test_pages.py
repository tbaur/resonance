# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""The device web UI pages: what is read from them, and how long a hostile one takes."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import httpx
import pytest
import respx

from app.bluos.client import BluOSClient
from app.bluos.pages import MAX_PAGE_BYTES, parse_diagnostics, parse_upgrade
from app.config import Settings

_BACKEND = Path(__file__).resolve().parents[1]

# Each page made one of the old patterns take minutes or longer at this size.
_HOSTILE_PAGES = {
    "spaces after a label": "'<div class=\"ui-block-a\">' + ' ' * n",
    "spaces after uptime": "'Uptime:</div><div>' + ' ' * n",
    "open brackets": "'<' * n",
    "content blocks": "'data-role=\"content\">' * (n // 20)",
}


@pytest.mark.parametrize("page", _HOSTILE_PAGES.values(), ids=_HOSTILE_PAGES.keys())
def test_a_hostile_page_is_read_quickly(page: str) -> None:
    """A page of a few hundred bytes used to stop the whole server for seconds.

    Runs in its own process, because a pattern that backtracks cannot be interrupted
    from inside. The limit is far above the few milliseconds that this takes.
    """
    code = (
        "from app.bluos.pages import MAX_PAGE_BYTES as n, parse_diagnostics, parse_upgrade\n"
        f"page = {page}\n"
        "parse_diagnostics(page)\n"
        "parse_upgrade(page)\n"
    )
    subprocess.run([sys.executable, "-c", code], cwd=_BACKEND, check=True, timeout=30)


def test_diagnostics_reads_nested_markup_and_entities() -> None:
    parsed = parse_diagnostics(
        '<div class="ui-block-a"> Connected to\n Network : </div>'
        '<div class="ui-block-b"><b>Zone</b> &amp; One</div>'
        '<div class="ui-block-a">Signal Strength:</div><div class="ui-block-b"> </div>'
        '<div class="ui-block-a">Unknown:</div><div class="ui-block-b">1</div>'
    )
    assert parsed == {"network_name": "Zone & One"}


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<div>Uptime:</div><div>1d 2h</div>", "1d 2h"),
        ("<p>Uptime: </p> 9d4h since the last start", "9d4h"),
        ("<p>Uptime:</p>", None),
        ("<html>no uptime here</html>", None),
        # An empty uptime must not show what follows it on the page.
        ("<div>Uptime:</div><div></div><div>Total Songs:</div><div>0</div>", None),
        (
            '<div class="ui-block-a">Uptime:</div><div class="ui-block-b"></div><a>Reboot</a>',
            None,
        ),
    ],
)
def test_uptime_outside_the_usual_blocks(html: str, expected: str | None) -> None:
    assert parse_diagnostics(html).get("uptime") == expected


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        (
            '<p>menu</p><div data-role="content"><p>No update\n available.</p></div><p>foot</p>',
            (False, "No update available."),
        ),
        (
            '<div data-role="content"><p>Update available.</p><a>I want it now</a></div>',
            (True, "Update available. I want it now"),
        ),
        ("<p>Update available</p>", (True, "Update available")),
        ('<div data-role="content"><p>Checking</p></div>', (False, "Checking")),
        ('<div data-role="content"></div>', (False, "Upgrade status unknown.")),
    ],
)
def test_upgrade_message(html: str, expected: tuple[bool, str]) -> None:
    assert parse_upgrade(html) == expected


@pytest.mark.asyncio
@respx.mock
async def test_an_oversized_page_is_refused() -> None:
    """The page limit is lower than the XML limit, which a device page never needs."""
    settings = Settings(control_rate_limit_seconds=0)
    assert settings.max_xml_size > MAX_PAGE_BYTES
    respx.get("http://192.168.1.20/diagnostics").mock(
        return_value=httpx.Response(200, content=b"x" * (MAX_PAGE_BYTES + 1))
    )
    client = BluOSClient(settings)
    try:
        assert await client.get_diagnostics("192.168.1.20") is None
    finally:
        await client.aclose()
