# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Settings validation and derived values."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_config_validators() -> None:
    assert Settings(host="0.0.0.0").host == "0.0.0.0"
    assert Settings(log_level="debug").log_level == "DEBUG"
    with pytest.raises(ValidationError):
        Settings(host="")
    with pytest.raises(ValidationError):
        Settings(host="not a host!!")
    with pytest.raises(ValidationError):
        Settings(log_level="VERBOSE")
    s = Settings(host="127.0.0.1", enable_openapi=None)
    assert s.openapi_enabled() is True
    s2 = Settings(host="0.0.0.0", enable_openapi=None)
    assert s2.openapi_enabled() is False
    s3 = Settings(enable_openapi=True, host="0.0.0.0")
    assert s3.openapi_enabled() is True
    assert Settings(cors_origins="a, b ,").cors_origin_list() == ["a", "b"]
    assert Settings(allow_non_private_ips=True).is_allowed_device_ip("8.8.8.8") is True
    assert Settings().is_allowed_device_ip("not-ip") is False
    assert Settings().is_allowed_device_ip("::1") is False


def test_valence_url_must_be_a_web_address() -> None:
    assert Settings(valence_url=" https://valence.example.com ").valence_url == (
        "https://valence.example.com"
    )
    assert Settings(valence_url="").valence_url == ""
    for bad in ("javascript:alert(1)", "valence.example.com", "https://", "https://a b.example"):
        with pytest.raises(ValidationError):
            Settings(valence_url=bad)


def test_settings_read_resonance_prefixed_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESONANCE_PORT", "9123")
    monkeypatch.setenv("RESONANCE_LOG_LEVEL", "debug")
    monkeypatch.setenv("HOST", "0.0.0.0")
    monkeypatch.delenv("RESONANCE_HOST", raising=False)
    settings = Settings(_env_file=None)
    assert settings.port == 9123
    assert settings.log_level == "DEBUG"
    assert settings.host == "127.0.0.1"


def test_bluos_port_matches_the_endpoint_validator() -> None:
    """validate_bluos_port() refuses ports below 1024, so the setting must too."""
    with pytest.raises(ValidationError):
        Settings(bluos_port=80)
    assert Settings(bluos_port=1024).bluos_port == 1024


def test_allowed_hosts_parse_lowercase() -> None:
    assert Settings(allowed_hosts=" Music.Example.NET , ").allowed_host_set() == {
        "music.example.net"
    }


@pytest.mark.parametrize(
    ("ip", "default", "non_private"),
    [
        ("192.168.1.20", True, True),
        ("10.0.0.20", True, True),
        ("203.0.113.9", True, True),
        ("8.8.8.8", False, True),
        ("169.254.169.254", False, True),
        ("0.0.0.0", False, False),
        ("0.0.0.1", False, False),
        ("127.0.0.1", False, False),
        ("127.1.2.3", False, False),
        ("224.0.0.251", False, False),
        ("240.0.0.1", False, False),
        ("255.255.255.255", False, False),
    ],
)
def test_which_addresses_may_be_a_player(ip: str, default: bool, non_private: bool) -> None:
    """0.0.0.0 counts as private in Python, and connecting to it reaches this machine."""
    assert Settings().is_allowed_device_ip(ip) is default
    assert Settings(allow_non_private_ips=True).is_allowed_device_ip(ip) is non_private


def test_a_short_api_token_stops_the_start_without_being_printed() -> None:
    with pytest.raises(ValidationError) as caught:
        Settings(api_token=" hunter2 ")
    assert "at least 12 characters" in str(caught.value)
    assert "hunter2" not in str(caught.value)
    assert Settings(api_token=" secret-token ").api_token == "secret-token"
    # No token at all is still allowed.
    assert Settings(api_token="  ").api_token == ""
