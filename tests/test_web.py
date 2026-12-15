"""Integration tests for Flask REST API routes."""

from __future__ import annotations

import base64
from io import BytesIO
import unittest

from PIL import Image

from ra6m5_ai_server import ServerConfig, create_app


class WebApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app(config=ServerConfig(), start_bridges=False)
        self.client = self.app.test_client()

    def test_health_and_initial_data(self) -> None:
        health_resp = self.client.get("/health")
        self.assertEqual(health_resp.status_code, 200)
        health_json = health_resp.get_json()
        self.assertEqual(health_json["status"], "ok")
        self.assertFalse(health_json["mqtt"]["enabled"])

        data_resp = self.client.get("/api/data")
        self.assertEqual(data_resp.status_code, 200)
        self.assertEqual(data_resp.get_json()["birds"], 0)

    def test_post_telemetry_text_and_json(self) -> None:
        r1 = self.client.post("/api/telemetry", data="BirdDetected:2")
        self.assertEqual(r1.status_code, 201)

        r2 = self.client.post(
            "/api/telemetry",
            json={"device_id": "ra6m5-02", "event": "telemetry", "humidity": 58},
        )
        self.assertEqual(r2.status_code, 201)

        summary = self.client.get("/api/data").get_json()
        self.assertEqual(summary["birds"], 2)
        self.assertEqual(summary["total_events"], 2)
        self.assertIn("ra6m5-02", summary["devices"])

        events = self.client.get("/api/events?device_id=ra6m5-02").get_json()
        self.assertEqual(events["count"], 1)

    def test_post_chunked_frame_and_reset(self) -> None:
        buf = BytesIO()
        Image.new("RGB", (6, 4), color=(0, 200, 120)).save(buf, format="PNG")
        encoded = base64.b64encode(buf.getvalue()).decode("ascii")
        half = len(encoded) // 2

        pending = self.client.post(
            "/api/frames",
            json={"frame_id": "cam-1", "index": 0, "total": 2, "data": encoded[:half]},
        )
        self.assertEqual(pending.status_code, 202)
        self.assertEqual(pending.get_json()["status"], "pending")

        done = self.client.post(
            "/api/frames",
            json={"frame_id": "cam-1", "index": 1, "total": 2, "data": encoded[half:]},
        )
        self.assertEqual(done.status_code, 201)
        frame = done.get_json()["frame"]
        self.assertEqual(frame["image_format"], "PNG")
        self.assertEqual((frame["width"], frame["height"]), (6, 4))

        reset_resp = self.client.post("/api/reset")
        self.assertEqual(reset_resp.status_code, 200)
        self.assertEqual(self.client.get("/api/data").get_json()["total_events"], 0)

    def test_rejects_empty_telemetry(self) -> None:
        resp = self.client.post("/api/telemetry", data="")
        self.assertEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main()
