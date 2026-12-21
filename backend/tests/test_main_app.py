# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""App lifespan, SPA fallback, and exception handlers."""

from __future__ import annotations

import asyncio
import os
import signal
from pathlib import Path
from types import FrameType
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.config import Settings, get_settings
from app.discovery.service import DiscoveryService, DiscoverySnapshot
from app.main import create_app
from app.middleware import _DEFAULT_CSP, _SWAGGER_CSP
from tests.helpers import API_BASE, API_HEADERS, wait_until


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    get_settings.cache_clear()
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    return Settings(
        discovery_cache_ttl=0,
        poll_interval=60,
        allow_non_private_ips=True,
        static_dir=str(tmp_path),
        enable_openapi=True,
        control_rate_limit_seconds=0,
    )


@pytest.mark.asyncio
async def test_lifespan_starts_and_stops(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def empty_refresh(self: DiscoveryService):
        return DiscoverySnapshot(discovered_at=1.0, method_used="mdns")

    monkeypatch.setattr(DiscoveryService, "refresh", empty_refresh)
    monkeypatch.setattr("app.main.get_settings", lambda: settings)

    app = create_app()
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=API_BASE, headers=API_HEADERS) as http:
            health = await http.get("/api/v1/healthz")
            assert health.status_code == 200
            alias = await http.get("/health", follow_redirects=False)
            assert alias.status_code == 307
            assert alias.headers["location"] == "/api/v1/healthz"
            spa = await http.get("/players/kitchen")
            assert spa.status_code == 200
            assert "ok" in spa.text
            api_miss = await http.get("/api/missing")
            assert api_miss.status_code == 404
            assert api_miss.json()["error"] == "not_found"
            asset = await http.get("/assets/app.js")
            assert asset.status_code == 200
            # The name holds a hash of the content, so a reload never has to ask again.
            assert "immutable" in asset.headers["cache-control"]
            unchanged = await http.get(
                "/assets/app.js", headers={"If-None-Match": asset.headers["etag"]}
            )
            assert unchanged.status_code == 304
            assert "immutable" in unchanged.headers["cache-control"]
            missing = await http.get("/assets/gone.js")
            assert missing.status_code == 404
            assert "cache-control" not in missing.headers
            # The page itself names the current files, so it is always checked.
            assert spa.headers["cache-control"] == "no-cache"
            assert "cache-control" not in health.headers
            icon_file = Path(settings.static_dir) / "favicon.svg"
            icon_file.write_text("<svg></svg>", encoding="utf-8")
            icon = await http.get("/favicon.svg")
            assert icon.status_code == 200
            assert icon.headers["content-type"].startswith("image/svg+xml")
            assert "<svg" in icon.text
            ico_file = Path(settings.static_dir) / "favicon.ico"
            ico_file.write_bytes(b"\x00\x00\x01\x00")
            ico = await http.get("/favicon.ico")
            assert ico.status_code == 200
            assert ico.headers["content-type"].split(";")[0] in {
                "image/x-icon",
                "image/vnd.microsoft.icon",
            }
            missing_icon = await http.get("/apple-touch-icon.png")
            assert missing_icon.status_code == 404
            assert missing_icon.json()["error"] == "not_found"
            missing_manifest = await http.get("/manifest.webmanifest")
            assert missing_manifest.status_code == 404
            manifest_file = Path(settings.static_dir) / "manifest.webmanifest"
            manifest_file.write_text('{"name": "test"}', encoding="utf-8")
            manifest = await http.get("/manifest.webmanifest")
            assert manifest.status_code == 200
            assert manifest.headers["content-type"].startswith("application/manifest+json")
            assert manifest.json() == {"name": "test"}
            docs = await http.get("/api/docs")
            assert docs.status_code == 200
            assert docs.headers["content-security-policy"] == _SWAGGER_CSP
            assert health.headers["content-security-policy"] == _DEFAULT_CSP


@pytest.mark.asyncio
async def test_stop_signal_closes_the_event_bus_while_the_app_runs(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def empty_refresh(self: DiscoveryService):
        return DiscoverySnapshot(discovered_at=1.0, method_used="mdns")

    monkeypatch.setattr(DiscoveryService, "refresh", empty_refresh)
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    server_stops: list[int] = []

    def server_handler(signum: int, frame: FrameType | None) -> None:
        server_stops.append(signum)

    saved = signal.signal(signal.SIGTERM, server_handler)
    try:
        app = create_app()
        async with app.router.lifespan_context(app):
            chained = signal.getsignal(signal.SIGTERM)
            assert callable(chained)
            chained(signal.SIGTERM, None)
            await asyncio.sleep(0)
            _queue, initial = await app.state.app_state.events.subscribe_with_snapshot(
                "fleet", dict
            )
            assert initial is None
            assert server_stops == [signal.SIGTERM]
        assert signal.getsignal(signal.SIGTERM) is server_handler
    finally:
        signal.signal(signal.SIGTERM, saved)


@pytest.mark.asyncio
async def test_lifespan_survives_initial_discovery_failure(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def boom(self: DiscoveryService):
        raise RuntimeError("discovery down")

    monkeypatch.setattr(DiscoveryService, "refresh", boom)
    monkeypatch.setattr("app.main.get_settings", lambda: settings)

    app = create_app()
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=API_BASE, headers=API_HEADERS) as http:
            assert (await http.get("/api/v1/healthz")).status_code == 200


@pytest.mark.asyncio
async def test_exception_handlers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    # Nonexistent static_dir → no SPA catch-all stealing /__test/*
    missing = tmp_path / "no-ui"
    settings = Settings(
        discovery_cache_ttl=0,
        poll_interval=60,
        static_dir=str(missing),
        enable_openapi=False,
    )
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    monkeypatch.setattr(
        DiscoveryService,
        "refresh",
        AsyncMock(return_value=DiscoverySnapshot()),
    )
    app = create_app()

    @app.get("/__test/http")
    async def raise_http() -> None:
        raise HTTPException(status_code=418, detail="teapot")

    @app.get("/__test/http-dict")
    async def raise_http_dict() -> None:
        raise HTTPException(
            status_code=409,
            detail={"error": "conflict", "message": "nope", "code": "conflict", "request_id": "r1"},
        )

    @app.get("/__test/boom")
    async def raise_boom() -> None:
        raise RuntimeError("unexpected")

    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url=API_BASE, headers=API_HEADERS) as http:
            http_err = await http.get("/__test/http")
            assert http_err.status_code == 418
            assert http_err.json()["code"] == "http_error"

            dict_err = await http.get("/__test/http-dict")
            assert dict_err.status_code == 409
            assert dict_err.json()["code"] == "conflict"

            boom = await http.get("/__test/boom")
            assert boom.status_code == 500
            assert boom.json()["code"] == "internal_error"


@pytest.mark.asyncio
async def test_root_serves_api_home_when_spa_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    settings = Settings(
        static_dir=str(tmp_path),
        poll_interval=60,
        discovery_cache_ttl=0,
        enable_openapi=True,
        cors_origins="http://127.0.0.1:8765",
    )
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    monkeypatch.setattr(
        DiscoveryService,
        "refresh",
        AsyncMock(return_value=DiscoverySnapshot()),
    )
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=API_BASE, headers=API_HEADERS) as http:
            home = await http.get("/")
            assert home.status_code == 200
            assert "text/html" in home.headers["content-type"]
            assert 'class="brand"' in home.text
            assert "<title>Resonance</title>" in home.text
            assert '<h1 class="brand">Resonance</h1>' in home.text
            assert "Open Resonance" in home.text
            assert "--font-display" in home.text
            assert "http://127.0.0.1:8765/" in home.text
            assert "/api/docs" in home.text

            # Deep links still report that the SPA was not built.
            deep = await http.get("/players/kitchen")
            assert deep.status_code == 404
            assert deep.json()["error"] == "ui_not_built"


@pytest.mark.asyncio
async def test_root_serves_spa_index_when_built(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        DiscoveryService,
        "refresh",
        AsyncMock(return_value=DiscoverySnapshot()),
    )
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=API_BASE, headers=API_HEADERS) as http:
            response = await http.get("/")
            assert response.status_code == 200
            assert "ok" in response.text


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/", "/index.html", "/players/player-a"])
async def test_the_page_is_checked_on_every_visit(
    path: str,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """After an upgrade a visit must load the new page, which names the new scripts."""
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    index = Path(settings.static_dir) / "index.html"
    index.write_text("<html>old</html>", encoding="utf-8")
    os.utime(index, (1_000_000_000, 1_000_000_000))
    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url=API_BASE, headers=API_HEADERS) as http:
        first = await http.get(path)
        assert first.status_code == 200
        assert first.headers["cache-control"] == "no-cache"

        for check in (
            {"If-None-Match": first.headers["etag"]},
            {"If-Modified-Since": first.headers["last-modified"]},
        ):
            unchanged = await http.get(path, headers=check)
            assert unchanged.status_code == 304
            assert unchanged.content == b""
            assert unchanged.headers["cache-control"] == "no-cache"
            assert unchanged.headers["etag"] == first.headers["etag"]
            assert unchanged.headers["content-security-policy"] == _DEFAULT_CSP

        # Script names are hashes of a fixed length, so a new page has the same size.
        index.write_text("<html>new</html>", encoding="utf-8")
        os.utime(index, (1_000_000_060, 1_000_000_060))
        upgraded = await http.get(path, headers={"If-None-Match": first.headers["etag"]})
        assert upgraded.status_code == 200
        assert upgraded.text == "<html>new</html>"
        assert upgraded.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize(
    ("host", "token", "expected"),
    [
        ("127.0.0.1", "", False),
        ("localhost", "", False),
        ("::1", "", False),
        ("0.0.0.0", "shared-secret", False),
        ("0.0.0.0", "", True),
        ("192.168.1.50", "", True),
        ("0.0.0.0", "   ", True),
    ],
)
def test_warn_if_open_to_network(host: str, token: str, expected: bool) -> None:
    from app.main import warn_if_open_to_network

    get_settings.cache_clear()
    assert warn_if_open_to_network(Settings(host=host, api_token=token)) is expected


def test_no_static_dir_means_an_api_only_server() -> None:
    """The development API must not serve whatever build is left in frontend/dist."""
    from app.main import _resolve_static_dir

    assert _resolve_static_dir(Settings(static_dir="")) is None
    assert _resolve_static_dir(Settings(static_dir="/srv/ui")) == Path("/srv/ui")


def test_api_home_escapes_the_ui_origin() -> None:
    from app.main import _api_home_html

    html = _api_home_html(Settings(cors_origins='http://127.0.0.1:8765/"><script>x</script>'))
    assert "<script>x</script>" not in html
    assert "&lt;script&gt;" in html


@pytest.mark.asyncio
async def test_startup_discovers_once_before_the_poller_starts(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    async def refresh(self: DiscoveryService) -> DiscoverySnapshot:
        calls.append("refresh")
        self._snapshot = DiscoverySnapshot(discovered_at=__import__("time").time())
        return self._snapshot

    monkeypatch.setattr(DiscoveryService, "refresh", refresh)
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    app = create_app()
    async with app.router.lifespan_context(app):
        poller = app.state.app_state.poller
        assert poller.running is True
        # One full reconcile pass is where a stale cache would browse again.
        await wait_until(lambda: poller.last_poll_at is not None)
        assert calls == ["refresh"]


@pytest.mark.asyncio
async def test_unknown_routes_answer_with_the_error_envelope(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(DiscoveryService, "refresh", AsyncMock(return_value=DiscoverySnapshot()))
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    app = create_app()
    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url=API_BASE, headers=API_HEADERS
        ) as http:
            missing = await http.get("/api/v1/nothing-here")
            missing_file = await http.get("/favicon.svg")
    for response in (missing, missing_file):
        assert response.status_code == 404
        body = response.json()
        assert set(body) == {"error", "message", "code", "request_id"}
        assert body["request_id"] != "-"


@pytest.mark.asyncio
async def test_api_only_server_answers_router_errors_with_the_envelope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With no UI to serve, the router's own 404 and 405 must still use the envelope."""
    get_settings.cache_clear()
    api_only = Settings(static_dir="", poll_interval=60, discovery_cache_ttl=0)
    monkeypatch.setattr("app.main.get_settings", lambda: api_only)
    monkeypatch.setattr("app.middleware.get_settings", lambda: api_only)
    monkeypatch.setattr(DiscoveryService, "refresh", AsyncMock(return_value=DiscoverySnapshot()))
    app = create_app()
    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url=API_BASE, headers=API_HEADERS
        ) as http:
            missing = await http.get("/api/v1/nothing-here")
            wrong_method = await http.put("/api/v1/devices")
    assert missing.status_code == 404
    assert missing.json()["code"] == "not_found"
    assert wrong_method.status_code == 405
    assert wrong_method.json()["code"] == "method_not_allowed"
    assert "GET" in wrong_method.headers["allow"]
    for response in (missing, wrong_method):
        assert set(response.json()) == {"error", "message", "code", "request_id"}


@pytest.mark.asyncio
async def test_api_docs_declare_the_write_header(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Swagger's Try it out sends declared headers; without this every POST is a 403."""
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    app = create_app()
    schema = app.openapi()
    play = schema["paths"]["/api/v1/devices/{device_id}/play"]["post"]
    header = next(p for p in play["parameters"] if p["in"] == "header")
    assert header["name"].lower() == "x-resonance-request"
    assert header["required"] is True
    assert header["schema"]["default"] == "1"
    listing = schema["paths"]["/api/v1/devices"]["get"]
    assert all(p["in"] != "header" for p in listing.get("parameters", []))
