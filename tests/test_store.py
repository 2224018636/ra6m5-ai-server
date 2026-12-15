"""Unit tests for TelemetryStore aggregation and device tracking."""

from __future__ import annotations

import unittest

from ra6m5_ai_server.store import TelemetryStore


class TelemetryStoreTests(unittest.TestCase):
    def test_tracks_counts_devices_and_history(self) -> None:
        store = TelemetryStore(max_events=2)
        store.ingest({"device_id": "ra6m5-a", "event": "Motion", "temp": 22.1})
        store.ingest({"device_id": "ra6m5-b", "event": "telemetry", "temp": 24.0})
        store.ingest({"device_id": "ra6m5-a", "event": "BirdDetected", "birds": 4})

        snap = store.snapshot()
        self.assertEqual(snap["birds"], 5)
        self.assertEqual(snap["total_events"], 3)
        self.assertEqual(snap["device_count"], 2)
        self.assertEqual(snap["devices"]["ra6m5-a"]["event_count"], 2)
        self.assertEqual(snap["devices"]["ra6m5-a"]["bird_count"], 5)
        self.assertEqual(snap["devices"]["ra6m5-a"]["last_metrics"]["temp"], 22.1)

        # Ring buffer capacity was set to 2.
        recent = store.list_events(limit=10)
        self.assertEqual(len(recent), 2)
        self.assertEqual(recent[0]["device_id"], "ra6m5-a")
        self.assertEqual(len(store.list_events(limit=10, device_id="ra6m5-b")), 1)

    def test_reset_clears_state(self) -> None:
        store = TelemetryStore()
        store.ingest("Motion")
        store.reset()
        snap = store.snapshot()
        self.assertEqual(snap["birds"], 0)
        self.assertEqual(snap["total_events"], 0)
        self.assertEqual(snap["raw_msg"], "No Data")
        self.assertEqual(snap["device_count"], 0)


if __name__ == "__main__":
    unittest.main()
