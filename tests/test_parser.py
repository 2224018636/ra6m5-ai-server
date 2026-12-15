"""Unit tests for telemetry parsing and chunked frame reassembly."""

from __future__ import annotations

import base64
from io import BytesIO
import unittest

from PIL import Image

from ra6m5_ai_server.parser import FrameReassembler, parse_payload


class ParsePayloadTests(unittest.TestCase):
    def test_parses_legacy_motion_marker(self) -> None:
        parsed = parse_payload("Motion", source="mqtt")
        self.assertEqual(parsed.event_type, "motion")
        self.assertEqual(parsed.bird_delta, 1)
        self.assertEqual(parsed.source, "mqtt")

    def test_parses_key_value_bird_and_sensors(self) -> None:
        parsed = parse_payload("BirdDetected:3,temp=26.5,ok=true", source="serial")
        self.assertEqual(parsed.event_type, "bird_detected")
        self.assertEqual(parsed.bird_delta, 3)
        self.assertEqual(parsed.metrics["temp"], 26.5)
        self.assertIs(parsed.metrics["ok"], True)

    def test_parses_json_payload(self) -> None:
        parsed = parse_payload(
            '{"device_id":"node-7","event":"bird_detected","count":2,"battery":3.82}',
            source="http",
        )
        self.assertEqual(parsed.device_id, "node-7")
        self.assertEqual(parsed.event_type, "bird_detected")
        self.assertEqual(parsed.bird_delta, 2)
        self.assertEqual(parsed.metrics["battery"], 3.82)

    def test_rejects_empty_payload(self) -> None:
        with self.assertRaises(ValueError):
            parse_payload("   ")


class FrameReassemblerTests(unittest.TestCase):
    @staticmethod
    def _sample_png_bytes() -> bytes:
        buf = BytesIO()
        Image.new("RGB", (12, 8), color=(30, 144, 255)).save(buf, format="PNG")
        return buf.getvalue()

    def test_reassembles_out_of_order_base64_image(self) -> None:
        png = self._sample_png_bytes()
        encoded = base64.b64encode(png).decode("ascii")
        mid = len(encoded) // 2

        reassembler = FrameReassembler()
        self.assertIsNone(
            reassembler.add_chunk("frame-1", index=1, total=2, data=encoded[mid:])
        )
        self.assertEqual(reassembler.pending_count, 1)

        completed = reassembler.add_chunk("frame-1", index=0, total=2, data=encoded[:mid])
        self.assertIsNotNone(completed)
        assert completed is not None
        self.assertEqual(completed.frame_id, "frame-1")
        self.assertEqual(completed.byte_length, len(png))
        self.assertEqual(completed.image_format, "PNG")
        self.assertEqual((completed.width, completed.height), (12, 8))
        self.assertEqual(reassembler.pending_count, 0)

    def test_reassembles_hex_payload(self) -> None:
        raw = b"RA6M5_RAW_FRAME"
        hex_data = raw.hex()
        reassembler = FrameReassembler()
        completed = reassembler.add_chunk(
            "hex-1", index=0, total=1, data=hex_data, encoding="hex"
        )
        self.assertIsNotNone(completed)
        assert completed is not None
        self.assertEqual(completed.byte_length, len(raw))
        self.assertIsNone(completed.image_format)

    def test_rejects_oversized_frame(self) -> None:
        reassembler = FrameReassembler(max_frame_bytes=1024)
        oversized = base64.b64encode(b"x" * 2048).decode("ascii")
        with self.assertRaises(ValueError):
            reassembler.add_chunk("big", index=0, total=1, data=oversized)

    def test_rejects_invalid_chunk_index(self) -> None:
        reassembler = FrameReassembler()
        with self.assertRaises(ValueError):
            reassembler.add_chunk("bad", index=2, total=2, data="AAAA")


if __name__ == "__main__":
    unittest.main()
