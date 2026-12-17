"""Validated settings for the K! Hacks Engine."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import ipaddress
import math
import os
import re

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_BROADCAST_HZ = 10.0
MAX_BROADCAST_HZ = 100.0
SCHEMA_VERSION = "0.1"
STATUS_EVERY_SECONDS = 5.0
DEFAULT_SCENARIO = "normal"
# Kept in step with simulator.SCENARIOS (a test checks they match).
SCENARIOS = ("normal", "deteriorating", "recovering")


class ConfigError(ValueError):
    """Raised when an Engine setting is invalid."""


@dataclass(frozen=True)
class EngineSettings:
    host: str
    port: int
    broadcast_hz: float
    scenario: str = DEFAULT_SCENARIO


def _valid_host(host: str) -> bool:
    """Accept an IP address or a syntactically valid DNS hostname."""
    if not host or any(character.isspace() for character in host):
        return False

    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass

    try:
        ascii_host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return False

    if ascii_host.endswith("."):
        ascii_host = ascii_host[:-1]
    if not ascii_host or len(ascii_host) > 253:
        return False

    # A dotted numeric value is intended as an IPv4 literal, not a DNS name.
    if re.fullmatch(r"[0-9.]+", ascii_host):
        return False

    labels = ascii_host.split(".")
    label_pattern = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
    return all(
        1 <= len(label) <= 63 and label_pattern.fullmatch(label) is not None
        for label in labels
    )


def load_settings(environ: Mapping[str, str] | None = None) -> EngineSettings:
    """Read and validate Engine settings from an environment mapping."""
    values = os.environ if environ is None else environ

    raw_host = values.get("ENGINE_HOST", DEFAULT_HOST)
    if not isinstance(raw_host, str):
        raise ConfigError("ENGINE_HOST must be a nonempty IP address or hostname.")
    host = raw_host
    if not _valid_host(host):
        raise ConfigError(
            "ENGINE_HOST must be a nonempty IP address or valid hostname."
        )

    raw_port = values.get("ENGINE_PORT", str(DEFAULT_PORT))
    try:
        port = int(raw_port)
    except (TypeError, ValueError):
        raise ConfigError("ENGINE_PORT must be an integer from 1 to 65535.") from None
    if not 1 <= port <= 65535:
        raise ConfigError("ENGINE_PORT must be an integer from 1 to 65535.")

    raw_hz = values.get("ENGINE_HZ", str(DEFAULT_BROADCAST_HZ))
    try:
        broadcast_hz = float(raw_hz)
    except (TypeError, ValueError):
        raise ConfigError(
            "ENGINE_HZ must be a finite number greater than 0 and no greater than 100."
        ) from None
    if not math.isfinite(broadcast_hz) or not 0 < broadcast_hz <= MAX_BROADCAST_HZ:
        raise ConfigError(
            "ENGINE_HZ must be a finite number greater than 0 and no greater than 100."
        )

    raw_scenario = values.get("ENGINE_SCENARIO", DEFAULT_SCENARIO)
    scenario = raw_scenario.strip().lower() if isinstance(raw_scenario, str) else ""
    if scenario not in SCENARIOS:
        raise ConfigError(
            f"ENGINE_SCENARIO must be one of: {', '.join(SCENARIOS)} "
            f"(got {raw_scenario!r})."
        )

    return EngineSettings(
        host=host, port=port, broadcast_hz=broadcast_hz, scenario=scenario
    )

