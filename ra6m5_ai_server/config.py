"""Environment-driven server configuration."""

from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Mapping


def _parse_bool(value: str | None, default: bool = False) -> bool:
    """Parse common boolean strings from environment variables."""
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int, minimum: int = 1) -> int:
    """Parse a positive integer from environment variables with fallback."""
    if value is None or not value.strip():
        return default
    try:
        parsed = int(value.strip())
    except ValueError:
        return default
    return max(minimum, parsed)


@dataclass(frozen=True)
class ServerConfig:
    """Runtime settings for the RA6M5 telemetry gateway."""

    host: str = "0.0.0.0"
    port: int = 10000
    max_events: int = 200
    max_frame_bytes: int = 2 * 1024 * 1024
    mqtt_enabled: bool = False
    mqtt_broker: str = "bemfa.com"
    mqtt_port: int = 9501
    mqtt_client_id: str = ""
    mqtt_topic: str = "water"
    mqtt_username: str = ""
    mqtt_password: str = ""
    serial_enabled: bool = False
    serial_port: str = ""
    serial_baudrate: int = 115200

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "ServerConfig":
        """Load configuration from environment variables (defaults to ``os.environ``)."""
        source = os.environ if env is None else env
        client_id = source.get("MQTT_CLIENT_ID", "").strip()
        mqtt_enabled = _parse_bool(source.get("MQTT_ENABLED"), default=bool(client_id))
        serial_port = source.get("SERIAL_PORT", "").strip()
        serial_enabled = _parse_bool(source.get("SERIAL_ENABLED"), default=bool(serial_port))

        return cls(
            host=source.get("HOST", "0.0.0.0").strip() or "0.0.0.0",
            port=_parse_int(source.get("PORT"), default=10000),
            max_events=_parse_int(source.get("MAX_EVENTS"), default=200),
            max_frame_bytes=_parse_int(source.get("MAX_FRAME_BYTES"), default=2 * 1024 * 1024),
            mqtt_enabled=mqtt_enabled,
            mqtt_broker=source.get("MQTT_BROKER", "bemfa.com").strip() or "bemfa.com",
            mqtt_port=_parse_int(source.get("MQTT_PORT"), default=9501),
            mqtt_client_id=client_id,
            mqtt_topic=source.get("MQTT_TOPIC", "water").strip() or "water",
            mqtt_username=source.get("MQTT_USERNAME", "").strip(),
            mqtt_password=source.get("MQTT_PASSWORD", ""),
            serial_enabled=serial_enabled,
            serial_port=serial_port,
            serial_baudrate=_parse_int(source.get("SERIAL_BAUDRATE"), default=115200),
        )
