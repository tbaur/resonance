# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Host, origin, request-header, request-id, and session-cookie guards on /api/."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from app import cli
from app.auth import (
    MAX_WRONG_TOKENS,
    SESSION_COOKIE,
    WRONG_TOKEN_WINDOW_SECONDS,
    TokenGuessLimiter,
    session_cookie_value,
)
from app.config import Settings, get_settings
from app.middleware import _client_ip, _host_name, _read_body, _replay
from tests.helpers import API_BASE, API_HEADERS, app_with_players


def _settings(**over: object) -> Settings:
    base: dict[str, object] = {
        "discovery_cache_ttl": 0,
        "poll_interval": 60,
        "allow_non_private_ips": True,
        "control_rate_limit_seconds": 0,
        "api_rate_limit_seconds": 0,
        "cors_origins": "http://127.0.0.1:8765",
    }
    base.update(over)
    return Settings(**base)  # type: ignore[arg-type]


@asynccontextmanager
async def _http(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, base_url: str = API_BASE
) -> AsyncIterator[AsyncClient]:
    get_settings.cache_clear()
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    monkeypatch.setattr("app.middleware.get_settings", lambda: settings)
    app, client, _, _ = await app_with_players(settings, monkeypatch)
    client.pause = AsyncMock(return_value=True)  # type: ignore[method-assign]
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url=base_url) as http:
            yield http
    finally:
        await client.aclose()
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_state_change_without_the_request_header_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A foreign page can POST without a preflight, but cannot add this header."""
    async with _http(_settings(), monkeypatch) as http:
        refused = await http.post("/api/v1/fleet/pause")
        assert refused.status_code == 403
        assert refused.json()["code"] == "missing_request_header"
        allowed = await http.post("/api/v1/fleet/pause", headers=API_HEADERS)
        assert allowed.status_code == 200
        # Reads do not need it.
        assert (await http.get("/api/v1/devices")).status_code == 200


@pytest.mark.asyncio
async def test_cross_site_origin_is_refused_on_state_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _http(_settings(), monkeypatch) as http:
        foreign = await http.post(
            "/api/v1/fleet/pause",
            headers={**API_HEADERS, "Origin": "https://evil.example.com"},
        )
        assert foreign.status_code == 403
        assert foreign.json()["code"] == "origin_not_allowed"
        same = await http.post(
            "/api/v1/fleet/pause", headers={**API_HEADERS, "Origin": "http://127.0.0.1"}
        )
        assert same.status_code == 200
        configured = await http.post(
            "/api/v1/fleet/pause", headers={**API_HEADERS, "Origin": "http://127.0.0.1:8765"}
        )
        assert configured.status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("host", "allowed"),
    [
        ("127.0.0.1:8780", True),
        ("[::1]:8780", True),
        ("192.168.1.5", True),
        ("localhost:8780", True),
        ("player-1.local", True),
        ("music.example.net", True),
        ("rebind.example.com", False),
    ],
)
async def test_host_header_is_checked_without_a_token(
    monkeypatch: pytest.MonkeyPatch, host: str, allowed: bool
) -> None:
    """A DNS-rebinding page reaches the server under its own name, which is refused."""
    settings = _settings(allowed_hosts="music.example.net")
    async with _http(settings, monkeypatch) as http:
        response = await http.get("/api/v1/devices", headers={"Host": host})
        if allowed:
            assert response.status_code == 200
        else:
            assert response.status_code == 400
            assert response.json()["code"] == "host_not_allowed"
        # Health checks answer under any name.
        assert (await http.get("/api/v1/healthz", headers={"Host": host})).status_code == 200


@pytest.mark.asyncio
async def test_host_header_is_not_checked_with_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """With a token, a rebinding page has no credential, so any name may reach the API."""
    settings = _settings(api_token="secret-token")
    async with _http(settings, monkeypatch) as http:
        response = await http.get(
            "/api/v1/devices",
            headers={"Host": "music.example.com", "Authorization": "Bearer secret-token"},
        )
        assert response.status_code == 200


@pytest.mark.asyncio
async def test_api_docs_need_the_token(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings(api_token="secret-token", enable_openapi=True)
    async with _http(settings, monkeypatch) as http:
        assert (await http.get("/api/openapi.json")).status_code == 401
        authorized = await http.get(
            "/api/openapi.json", headers={"Authorization": "Bearer secret-token"}
        )
        assert authorized.status_code == 200


@pytest.mark.asyncio
async def test_refusals_carry_request_id_and_security_headers_and_are_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    settings = _settings(api_token="secret-token")
    async with _http(settings, monkeypatch) as http:
        with caplog.at_level(logging.INFO, logger="app.middleware"):
            denied = await http.get("/api/v1/devices", headers={"X-Request-ID": "trace-42"})
    assert denied.status_code == 401
    assert denied.headers["x-request-id"] == "trace-42"
    assert denied.json()["request_id"] == "trace-42"
    assert denied.headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" in denied.headers
    logged = [r for r in caplog.records if r.getMessage() == "http_request"]
    assert logged and getattr(logged[-1], "http_status", None) == 401


@pytest.mark.asyncio
@pytest.mark.parametrize("supplied", ["x" * 65, "bad id", "line\\nbreak", ""])
async def test_unsafe_request_ids_are_replaced(
    monkeypatch: pytest.MonkeyPatch, supplied: str
) -> None:
    async with _http(_settings(), monkeypatch) as http:
        response = await http.get("/api/v1/healthz", headers={"X-Request-ID": supplied})
    echoed = response.headers["x-request-id"]
    assert echoed != supplied
    assert len(echoed) == 36


def test_forwarded_for_uses_the_address_the_proxy_saw() -> None:
    """The client writes the left of X-Forwarded-For; the proxy appends the real address."""
    scope = {"headers": [(b"x-forwarded-for", b"203.0.113.7, 198.51.100.9")]}
    assert _client_ip(scope, "127.0.0.1", {"127.0.0.1"}) == "198.51.100.9"
    chained = {"headers": [(b"x-forwarded-for", b"203.0.113.7, 198.51.100.9, 10.0.0.2")]}
    assert _client_ip(chained, "127.0.0.1", {"127.0.0.1", "10.0.0.2"}) == "198.51.100.9"
    # A proxy may add its own header after the one that the client wrote.
    separate = {
        "headers": [(b"x-forwarded-for", b"203.0.113.7"), (b"x-forwarded-for", b"198.51.100.9")]
    }
    assert _client_ip(separate, "127.0.0.1", {"127.0.0.1"}) == "198.51.100.9"


def test_the_server_leaves_forwarded_headers_to_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    """uvicorn believes them from any loopback peer, so a tunnel's caller could pick its address."""
    started: dict[str, object] = {}
    monkeypatch.setattr("app.cli.uvicorn.run", lambda *_args, **kwargs: started.update(kwargs))
    monkeypatch.setattr("app.cli.configure_logging", lambda _level: None)
    cli.main()
    assert started["proxy_headers"] is False


def test_host_name_strips_port_and_brackets() -> None:
    assert _host_name("Example.COM:8780") == "example.com"
    assert _host_name("[::1]:8780") == "::1"
    assert _host_name("::1") == "::1"
    assert _host_name("player-1.local.") == "player-1.local"


def test_rate_path_cap() -> None:
    from app.middleware import _RATE_OVERFLOW_PATH, _RATE_PATHS_PER_CLIENT, RequestContextMiddleware

    async def app(_scope: object, _receive: object, _send: object) -> None:
        return None

    middleware = RequestContextMiddleware(app)  # type: ignore[arg-type]
    paths = [middleware._rate_path("198.51.100.1", f"/p{i}") for i in range(80)]
    assert paths[:_RATE_PATHS_PER_CLIENT] == [f"/p{i}" for i in range(_RATE_PATHS_PER_CLIENT)]
    assert set(paths[_RATE_PATHS_PER_CLIENT:]) == {_RATE_OVERFLOW_PATH}
    # A path seen before keeps its own bucket.
    assert middleware._rate_path("198.51.100.1", "/p3") == "/p3"
    # Another client has its own allowance.
    assert middleware._rate_path("198.51.100.2", "/p70") == "/p70"


@pytest.mark.asyncio
async def test_session_accepts_a_non_ascii_token(monkeypatch: pytest.MonkeyPatch) -> None:
    token = "sésame-token"
    settings = _settings(api_token=token)
    async with _http(settings, monkeypatch) as http:
        # httpx sends str headers as ASCII only, so pass the UTF-8 bytes directly.
        response = await http.post(
            "/api/v1/session",
            headers=[(b"authorization", b"Bearer " + token.encode()), *_raw(API_HEADERS)],
        )
    assert response.status_code == 204
    assert SESSION_COOKIE in response.cookies


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("trusted", "proto", "secure"),
    [("127.0.0.1", "https", True), ("", "https", False), ("127.0.0.1", "http", False)],
)
async def test_session_cookie_is_secure_behind_a_trusted_tls_proxy(
    monkeypatch: pytest.MonkeyPatch, trusted: str, proto: str, secure: bool
) -> None:
    settings = _settings(api_token="secret-token", trusted_proxies=trusted)
    async with _http(settings, monkeypatch) as http:
        response = await http.post(
            "/api/v1/session",
            headers={
                **API_HEADERS,
                "Authorization": "Bearer secret-token",
                "X-Forwarded-Proto": proto,
            },
        )
    assert response.status_code == 204
    cookie = response.headers["set-cookie"].lower()
    assert ("secure" in cookie) is secure


def _raw(headers: dict[str, str]) -> list[tuple[bytes, bytes]]:
    return [(key.lower().encode(), value.encode()) for key, value in headers.items()]


def _preflight(origin: str) -> dict[str, str]:
    return {
        "Origin": origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,x-resonance-request",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("token", ["", "secret-token"])
async def test_preflight_from_a_configured_origin_needs_no_token(
    monkeypatch: pytest.MonkeyPatch, token: str
) -> None:
    """A browser never puts credentials on a preflight, so a 401 there blocks every call."""
    async with _http(_settings(api_token=token), monkeypatch) as http:
        allowed = await http.options(
            "/api/v1/fleet/pause", headers=_preflight("http://127.0.0.1:8765")
        )
        assert allowed.status_code == 200
        assert allowed.headers["access-control-allow-origin"] == "http://127.0.0.1:8765"
        assert "authorization" in allowed.headers["access-control-allow-headers"]
        foreign = await http.options(
            "/api/v1/fleet/pause", headers=_preflight("https://evil.example.com")
        )
        assert foreign.status_code == 400
        assert "access-control-allow-origin" not in foreign.headers


@pytest.mark.asyncio
async def test_a_refusal_is_readable_from_a_configured_origin_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without the CORS header a page sees a network error, not the 401 and its message."""
    async with _http(_settings(api_token="secret-token"), monkeypatch) as http:
        ours = await http.get("/api/v1/devices", headers={"Origin": "http://127.0.0.1:8765"})
        assert ours.status_code == 401
        assert ours.headers["access-control-allow-origin"] == "http://127.0.0.1:8765"
        foreign = await http.get("/api/v1/devices", headers={"Origin": "https://evil.example.com"})
        assert foreign.status_code == 401
        assert "access-control-allow-origin" not in foreign.headers
        # An OPTIONS that is not a preflight still needs the token.
        assert (await http.options("/api/v1/devices")).status_code == 401


def _bearer(token: str) -> dict[str, str]:
    return {**API_HEADERS, "Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_a_client_that_guesses_tokens_has_to_wait(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    now = [1000.0]
    monkeypatch.setattr(
        "app.middleware.TokenGuessLimiter", lambda: TokenGuessLimiter(lambda: now[0])
    )
    settings = _settings(api_token="secret-token", trusted_proxies="127.0.0.1")
    async with _http(settings, monkeypatch) as http:
        for attempt in range(MAX_WRONG_TOKENS):
            wrong = await http.post("/api/v1/session", headers=_bearer(f"wrong-token-{attempt}"))
            assert wrong.status_code == 401
        assert "wrong_tokens_paused" in caplog.text
        assert "wrong-token" not in caplog.text

        # Even the right token waits. An answer would tell a guess from a hit.
        now[0] += 20
        paused = await http.post("/api/v1/session", headers=_bearer("secret-token"))
        assert paused.status_code == 429
        assert paused.json()["code"] == "too_many_wrong_tokens"
        assert paused.headers["retry-after"] == "40"
        cookie = {"Cookie": f"{SESSION_COOKIE}={session_cookie_value(b'secret-token').decode()}"}
        assert (await http.get("/api/v1/devices", headers=cookie)).status_code == 429
        # A page that has not signed in still gets the token form, and health still answers.
        assert (await http.get("/api/v1/devices")).status_code == 401
        assert (await http.get("/api/v1/healthz")).status_code == 200
        # Another client is not affected.
        other = {**_bearer("secret-token"), "X-Forwarded-For": "198.51.100.9"}
        assert (await http.get("/api/v1/devices", headers=other)).status_code == 200

        now[0] += WRONG_TOKEN_WINDOW_SECONDS
        assert (await http.get("/api/v1/devices", headers=_bearer("secret-token"))).is_success


@pytest.mark.asyncio
async def test_an_unlisted_proxy_is_named_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Its callers all count as one client, which nobody would guess from the outside."""
    forwarded = {"X-Forwarded-For": "198.51.100.9"}
    async with _http(_settings(), monkeypatch) as http:
        await http.get("/api/v1/devices")
        assert "forwarded_headers_ignored" not in caplog.text
        for _ in range(3):
            await http.get("/api/v1/devices", headers=forwarded)
    assert caplog.text.count("forwarded_headers_ignored peer=127.0.0.1") == 1
    caplog.clear()
    async with _http(_settings(trusted_proxies="127.0.0.1"), monkeypatch) as http:
        await http.get("/api/v1/devices", headers=forwarded)
    assert "forwarded_headers_ignored" not in caplog.text


@pytest.mark.asyncio
async def test_a_stale_cookie_does_not_block_signing_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """After the token changes, an open page repeats its old cookie on every call."""
    async with _http(_settings(api_token="secret-token"), monkeypatch) as http:
        stale = {"Cookie": f"{SESSION_COOKIE}=old"}
        for _ in range(3 * MAX_WRONG_TOKENS):
            assert (await http.get("/api/v1/devices", headers=stale)).status_code == 401
        signed_in = await http.post("/api/v1/session", headers={**_bearer("secret-token"), **stale})
        assert signed_in.status_code == 204


def test_guesses_are_counted_per_client() -> None:
    now = [0.0]
    limiter = TokenGuessLimiter(lambda: now[0])
    for attempt in range(MAX_WRONG_TOKENS):
        # One IPv6 network is one client. Every guess comes from another address in it.
        limiter.note_wrong(f"2001:db8::{attempt + 1:x}", [f"guess-{attempt}".encode()])
    assert limiter.seconds_to_wait("2001:db8::ffff") == WRONG_TOKEN_WINDOW_SECONDS
    assert limiter.seconds_to_wait("2001:db8:0:1::1") == 0
    # All credentials of one request count, and a mapped address is its IPv4 address.
    limiter.note_wrong("::ffff:192.0.2.1", [str(i).encode() for i in range(MAX_WRONG_TOKENS)])
    assert limiter.seconds_to_wait("192.0.2.1") == WRONG_TOKEN_WINDOW_SECONDS
    assert limiter.seconds_to_wait("unknown") == 0
    now[0] = WRONG_TOKEN_WINDOW_SECONDS
    assert limiter.seconds_to_wait("192.0.2.1") == 0
    assert limiter.note_wrong("192.0.2.1", [b"again"]) is False


def test_tracked_clients_are_bounded() -> None:
    limiter = TokenGuessLimiter()
    for host in range(5000):
        limiter.note_wrong(f"client-{host}", [b"guess"])
    assert len(limiter._clients) == 1024


@pytest.mark.asyncio
async def test_an_oversized_body_is_refused_without_reading_it_all(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent = 0

    async def endless() -> AsyncIterator[bytes]:
        nonlocal sent
        while True:
            sent += 1024
            yield b" " * 1024

    headers = {**API_HEADERS, "Content-Type": "application/json"}
    async with _http(_settings(), monkeypatch) as http:
        # Chunked, so nothing declares the length. Reading to the end would never return.
        chunked = await http.post("/api/v1/fleet/volume", content=endless(), headers=headers)
        assert chunked.status_code == 413
        assert chunked.json()["code"] == "body_too_large"
        assert sent <= 66 * 1024
        declared = await http.post(
            "/api/v1/fleet/volume", content=b" " * (64 * 1024 + 1), headers=headers
        )
        assert declared.status_code == 413
        # Other refusals come first, so a body is never read for a request that has no right.
        foreign = await http.post("/api/v1/fleet/volume", content=endless())
        assert foreign.status_code == 403


@pytest.mark.asyncio
async def test_the_longest_valid_body_still_works(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = ["x" * 128] * 255 + ["player-zone-m"]
    async with _http(_settings(), monkeypatch) as http:
        set_volume = AsyncMock(return_value=True)
        monkeypatch.setattr("app.bluos.client.BluOSClient.set_volume", set_volume)
        response = await http.post(
            "/api/v1/fleet/volume", json={"level": 20, "device_ids": ids}, headers=API_HEADERS
        )
    assert response.status_code == 200
    assert response.json()["succeeded"] == 1


@pytest.mark.asyncio
async def test_a_body_in_tiny_chunks_is_kept_as_one_message() -> None:
    chunks = iter(
        [{"type": "http.request", "body": b"x", "more_body": True}] * 1000
        + [{"type": "http.request", "body": b"", "more_body": False}]
    )

    async def receive() -> dict[str, object]:
        return next(chunks)

    body = await _read_body({"headers": []}, receive)
    assert body == [{"type": "http.request", "body": b"x" * 1000, "more_body": False}]


@pytest.mark.asyncio
async def test_a_client_that_leaves_while_sending_ends_the_request() -> None:
    """The disconnect is passed on, so the route sees it instead of waiting for more."""
    messages = [
        {"type": "http.request", "body": b"{", "more_body": True},
        {"type": "http.disconnect"},
    ]
    source = iter(messages)

    async def receive() -> dict[str, object]:
        return next(source)

    body = await _read_body({"headers": []}, receive)
    assert body == messages
    replay = _replay(body, receive)
    assert [await replay(), await replay()] == messages


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/", "/api/docs", "/api/v1/devices"])
async def test_every_page_limits_where_injected_markup_can_point(
    monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    async with _http(_settings(enable_openapi=True), monkeypatch) as http:
        response = await http.get(path)
    assert response.status_code == 200
    policy = response.headers["content-security-policy"].split("; ")
    for rule in (
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ):
        assert policy.count(rule) == 1
