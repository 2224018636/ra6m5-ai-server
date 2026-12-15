"""Optional MQTT / Bemfa Cloud bridge feeding TelemetryStore."""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

from .config import ServerConfig
from .store import TelemetryStore

logger = logging.getLogger(__name__)

try:
    import paho.mqtt.client as mqtt  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional runtime dependency
    mqtt = None


class MqttBridge:
    """Manages an optional background MQTT subscriber for RA6M5 edge nodes."""

    def __init__(
        self,
        config: ServerConfig,
        store: TelemetryStore,
        client_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self._config = config
        self._store = store
        self._client_factory = client_factory
        self._thread: threading.Thread | None = None
        self._client: Any = None
        self._connected = False
        self._last_error: str | None = None

    @property
    def status(self) -> dict[str, Any]:
        """Return current MQTT bridge status without exposing secrets."""
        return {
            "enabled": self._config.mqtt_enabled,
            "available": mqtt is not None or self._client_factory is not None,
            "connected": self._connected,
            "broker": self._config.mqtt_broker,
            "port": self._config.mqtt_port,
            "topic": self._config.mqtt_topic,
            "last_error": self._last_error,
        }

    def start(self) -> bool:
        """Start the MQTT background loop if configured and available."""
        if not self._config.mqtt_enabled:
            return False
        if not self._config.mqtt_client_id:
            self._last_error = "MQTT_CLIENT_ID is empty."
            logger.warning("MQTT bridge skipped: %s", self._last_error)
            return False
        if mqtt is None and self._client_factory is None:
            self._last_error = "paho-mqtt is not installed."
            logger.warning("MQTT bridge skipped: %s", self._last_error)
            return False
        if self._thread is not None and self._thread.is_alive():
            return True

        client = self._build_client()
        self._client = client
        self._thread = threading.Thread(
            target=self._run_loop, name="ra6m5-mqtt-bridge", daemon=True
        )
        self._thread.start()
        return True

    def stop(self) -> None:
        """Disconnect the MQTT client if running."""
        if self._client is not None:
            try:
                self._client.disconnect()
            except Exception:  # pragma: no cover - best effort shutdown
                pass
        self._connected = False

    def handle_payload(self, payload: str | bytes, topic: str | None = None) -> None:
        """Parse and ingest a single MQTT message payload into the store."""
        default_device = f"mqtt-{topic}" if topic else "ra6m5-mqtt"
        try:
            self._store.ingest(
                payload, source="mqtt", default_device_id=default_device
            )
            self._last_error = None
        except ValueError as exc:
            self._last_error = str(exc)
            logger.warning("Ignored invalid MQTT payload: %s", exc)

    def _build_client(self) -> Any:
        if self._client_factory is not None:
            client = self._client_factory(self._config.mqtt_client_id)
        else:
            client = mqtt.Client(client_id=self._config.mqtt_client_id)

        if self._config.mqtt_username:
            client.username_pw_set(
                self._config.mqtt_username, self._config.mqtt_password or None
            )

        def on_connect(_client: Any, _userdata: Any, _flags: Any, rc: int) -> None:
            self._connected = rc == 0
            if rc == 0:
                self._last_error = None
                _client.subscribe(self._config.mqtt_topic)
                logger.info(
                    "Connected to MQTT broker %s:%s (topic=%s)",
                    self._config.mqtt_broker,
                    self._config.mqtt_port,
                    self._config.mqtt_topic,
                )
            else:
                self._last_error = f"MQTT connection refused (rc={rc})"
                logger.error(self._last_error)

        def on_disconnect(_client: Any, _userdata: Any, _rc: int) -> None:
            self._connected = False

        def on_message(_client: Any, _userdata: Any, msg: Any) -> None:
            self.handle_payload(msg.payload, getattr(msg, "topic", None))

        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        client.on_message = on_message
        return client

    def _run_loop(self) -> None:
        try:
            self._client.connect(self._config.mqtt_broker, self._config.mqtt_port, 60)
            self._client.loop_forever()
        except Exception as exc:
            self._connected = False
            self._last_error = str(exc)
            logger.error("MQTT loop stopped: %s", exc)
