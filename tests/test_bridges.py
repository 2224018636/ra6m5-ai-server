"""Unit tests for MQTT and UART serial bridges using lightweight mocks."""

from __future__ import annotations

import types
import unittest

from ra6m5_ai_server.config import ServerConfig
from ra6m5_ai_server.mqtt_bridge import MqttBridge
from ra6m5_ai_server.serial_bridge import SerialBridge
from ra6m5_ai_server.store import TelemetryStore


class _FakeMqttClient:
    def __init__(self, client_id: str) -> None:
        self.client_id = client_id
        self.subscribed: list[str] = []
        self.on_connect = None
        self.on_disconnect = None
        self.on_message = None

    def username_pw_set(self, username: str, password: str | None = None) -> None:
        self.auth = (username, password)

    def subscribe(self, topic: str) -> None:
        self.subscribed.append(topic)

    def connect(self, *_args, **_kwargs) -> None:
        if self.on_connect:
            self.on_connect(self, None, None, 0)

    def loop_forever(self) -> None:
        return

    def disconnect(self) -> None:
        return


class BridgeTests(unittest.TestCase):
    def test_mqtt_bridge_ingests_messages(self) -> None:
        cfg = ServerConfig(
            mqtt_enabled=True, mqtt_client_id="uid-123", mqtt_topic="water"
        )
        store = TelemetryStore()
        bridge = MqttBridge(cfg, store, client_factory=_FakeMqttClient)
        client = bridge._build_client()
        client.connect("bemfa.com", 9501, 60)

        msg = types.SimpleNamespace(payload=b"BirdDetected:2", topic="water")
        client.on_message(client, None, msg)

        self.assertTrue(bridge.status["connected"])
        self.assertEqual(client.subscribed, ["water"])
        self.assertEqual(store.snapshot()["birds"], 2)

    def test_serial_bridge_ingests_lines(self) -> None:
        cfg = ServerConfig(serial_enabled=True, serial_port="COM3")
        store = TelemetryStore()
        bridge = SerialBridge(cfg, store)

        bridge.handle_line(b"   \r\n")
        bridge.handle_line(b'{"device_id":"ra6m5-uart","event":"Motion"}\n')

        snap = store.snapshot()
        self.assertEqual(snap["birds"], 1)
        self.assertEqual(snap["devices"]["ra6m5-uart"]["last_source"], "serial")


if __name__ == "__main__":
    unittest.main()
