# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""API token, session cookie values, and the limit on guessing them."""

from __future__ import annotations

import hashlib
import hmac
import math
import secrets
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from ipaddress import IPv6Address, IPv6Network, ip_address

SESSION_COOKIE = "resonance_session"
# Lowercase: ASGI delivers header names lowercased.
REQUEST_HEADER = b"x-resonance-request"
_SESSION_LABEL = b"resonance session v1"
# Different wrong tokens one client may send in a window before it has to wait.
MAX_WRONG_TOKENS = 10
WRONG_TOKEN_WINDOW_SECONDS = 60.0
_MAX_TRACKED_CLIENTS = 1024
# One IPv6 network usually belongs to one client, which can use any address in it.
_IPV6_CLIENT_PREFIX = 64


def session_cookie_value(token: bytes) -> bytes:
    """Cookie value for a session opened with ``token``.

    Derived rather than the token itself, so cookie storage never holds the
    credential. Changing RESONANCE_API_TOKEN invalidates every cookie.
    """
    return hmac.new(token, _SESSION_LABEL, hashlib.sha256).hexdigest().encode("ascii")


@dataclass
class _WrongTokens:
    started_at: float
    seen: set[bytes] = field(default_factory=set)


class TokenGuessLimiter:
    """Makes a client that keeps sending different wrong tokens wait.

    Only different values count. A browser whose cookie stopped working repeats the
    same one on every call, and that must not stop its user from signing in again.
    While a client waits, even the right token is refused: otherwise each guess
    would still get its answer.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._clients: OrderedDict[str, _WrongTokens] = OrderedDict()
        # Credentials are kept only as keyed digests, never as they were sent.
        self._key = secrets.token_bytes(32)

    def seconds_to_wait(self, client: str) -> int:
        """Whole seconds until ``client`` may try again, or 0 when it may try now."""
        entry = self._clients.get(_client_key(client))
        if entry is None or len(entry.seen) < MAX_WRONG_TOKENS:
            return 0
        return max(0, math.ceil(entry.started_at + WRONG_TOKEN_WINDOW_SECONDS - self._clock()))

    def note_wrong(self, client: str, credentials: Iterable[bytes]) -> bool:
        """Count credentials that were refused. True when ``client`` now has to wait."""
        key = _client_key(client)
        now = self._clock()
        entry = self._clients.get(key)
        if entry is None or now - entry.started_at >= WRONG_TOKEN_WINDOW_SECONDS:
            self._clients.pop(key, None)
            entry = self._clients[key] = _WrongTokens(now)
            while len(self._clients) > _MAX_TRACKED_CLIENTS:
                self._clients.popitem(last=False)
        entry.seen.update(hmac.digest(self._key, value, "sha256") for value in credentials)
        return len(entry.seen) >= MAX_WRONG_TOKENS


def _client_key(client: str) -> str:
    try:
        address = ip_address(client)
    except ValueError:
        return client
    if not isinstance(address, IPv6Address):
        return client
    if address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    return str(IPv6Network((int(address), _IPV6_CLIENT_PREFIX), strict=False))
