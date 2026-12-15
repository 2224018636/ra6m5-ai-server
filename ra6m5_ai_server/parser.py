"""Telemetry payload parsing and chunked frame reassembly for MCU streams."""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass, field
from datetime import datetime, timezone
from io import BytesIO
import json
from typing import Any

from PIL import Image, UnidentifiedImageError


@dataclass(frozen=True)
class ParsedTelemetry:
    """Normalized telemetry event extracted from an MCU payload."""

    raw: str
    source: str
    device_id: str
    event_type: str
    bird_delta: int
    metrics: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        """Serialize the parsed telemetry event to a JSON-friendly dictionary."""
        return {
            "raw": self.raw,
            "source": self.source,
            "device_id": self.device_id,
            "event_type": self.event_type,
            "bird_delta": self.bird_delta,
            "metrics": dict(self.metrics),
            "timestamp": self.timestamp,
        }


def _coerce_scalar(raw_value: str) -> Any:
    """Convert numeric or boolean text tokens to native Python scalars."""
    text = raw_value.strip()
    lower = text.lower()
    if lower in {"true", "false"}:
        return lower == "true"
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def _non_negative_int(value: Any, default: int = 0) -> int:
    """Convert a numeric value to a non-negative integer."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return max(0, int(value))
    if isinstance(value, str):
        try:
            return max(0, int(float(value.strip())))
        except ValueError:
            return default
    return default


def _parse_json_payload(
    data: dict[str, Any], raw_text: str, source: str, default_device_id: str
) -> ParsedTelemetry:
    """Build a ParsedTelemetry record from a decoded JSON object."""
    device_id = str(data.get("device_id") or default_device_id).strip() or default_device_id
    event_type = str(data.get("event") or data.get("type") or "telemetry").strip()

    bird_delta = 0
    for key in ("bird_delta", "birds", "bird_count"):
        if key in data:
            bird_delta = _non_negative_int(data[key])
            break
    else:
        event_lower = event_type.lower()
        if "bird" in event_lower or "motion" in event_lower:
            bird_delta = _non_negative_int(data.get("count", 1), default=1)

    reserved = {"device_id", "event", "type"}
    metrics = {k: v for k, v in data.items() if k not in reserved}
    return ParsedTelemetry(
        raw=raw_text,
        source=source,
        device_id=device_id,
        event_type=event_type,
        bird_delta=bird_delta,
        metrics=metrics,
    )


def _parse_kv_payload(
    raw_text: str, source: str, default_device_id: str
) -> ParsedTelemetry:
    """Parse lightweight MCU text frames like ``BirdDetected:1`` or ``temp=24.5,hum=60``."""
    metrics: dict[str, Any] = {}
    bird_delta = 0
    event_type = "message"

    segments = [seg.strip() for seg in raw_text.split(",") if seg.strip()]
    for seg in segments:
        sep = ":" if ":" in seg else ("=" if "=" in seg else None)
        if sep is None:
            if "motion" in seg.lower():
                bird_delta = max(bird_delta, 1)
                event_type = "motion"
            elif "bird" in seg.lower():
                bird_delta = max(bird_delta, 1)
                event_type = "bird_detected"
            continue

        key, val = (part.strip() for part in seg.split(sep, 1))
        if not key:
            continue
        parsed_val = _coerce_scalar(val)
        metrics[key] = parsed_val
        key_lower = key.lower()
        if key_lower in {"birddetected", "bird", "birds", "bird_count"}:
            bird_delta += _non_negative_int(parsed_val, default=1)
            event_type = "bird_detected"
        elif key_lower == "motion" and _non_negative_int(parsed_val, default=1) > 0:
            bird_delta += _non_negative_int(parsed_val, default=1)
            event_type = "motion"

    if not metrics and "motion" in raw_text.lower():
        bird_delta = max(bird_delta, 1)
        event_type = "motion"
    elif metrics and event_type == "message":
        event_type = "telemetry"

    device_id = str(metrics.pop("device_id", default_device_id) or default_device_id)
    return ParsedTelemetry(
        raw=raw_text,
        source=source,
        device_id=device_id,
        event_type=event_type,
        bird_delta=bird_delta,
        metrics=metrics,
    )


def parse_payload(
    raw_payload: str | bytes | dict[str, Any],
    source: str = "http",
    default_device_id: str = "ra6m5-default",
) -> ParsedTelemetry:
    """Parse JSON, key-value MCU strings, or plain event markers into ParsedTelemetry."""
    if isinstance(raw_payload, dict):
        raw_text = json.dumps(raw_payload, ensure_ascii=False)
        return _parse_json_payload(raw_payload, raw_text, source, default_device_id)

    if isinstance(raw_payload, bytes):
        raw_text = raw_payload.decode("utf-8", errors="replace").strip()
    else:
        raw_text = str(raw_payload).strip()

    if not raw_text:
        raise ValueError("Payload must not be empty.")

    if raw_text.startswith("{"):
        try:
            decoded = json.loads(raw_text)
        except json.JSONDecodeError:
            decoded = None
        if isinstance(decoded, dict):
            return _parse_json_payload(decoded, raw_text, source, default_device_id)

    return _parse_kv_payload(raw_text, source, default_device_id)


@dataclass
class _PendingFrame:
    """In-flight chunk buffer for a single frame_id."""

    total: int
    encoding: str
    chunks: dict[int, str] = field(default_factory=dict)


@dataclass(frozen=True)
class CompletedFrame:
    """Metadata for a reassembled binary/image frame."""

    frame_id: str
    byte_length: int
    encoding: str
    image_format: str | None
    width: int | None
    height: int | None
    completed_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        """Serialize frame metadata to a JSON-friendly dictionary."""
        return {
            "frame_id": self.frame_id,
            "byte_length": self.byte_length,
            "encoding": self.encoding,
            "image_format": self.image_format,
            "width": self.width,
            "height": self.height,
            "completed_at": self.completed_at,
        }


class FrameReassembler:
    """Reassembles chunked Base64 or Hex frames sent by resource-constrained MCUs."""

    SUPPORTED_ENCODINGS = {"base64", "hex"}

    def __init__(self, max_frame_bytes: int = 2 * 1024 * 1024) -> None:
        self._max_frame_bytes = max(1024, max_frame_bytes)
        self._pending: dict[str, _PendingFrame] = {}

    def add_chunk(
        self,
        frame_id: str,
        index: int,
        total: int,
        data: str,
        encoding: str = "base64",
    ) -> CompletedFrame | None:
        """Store one frame chunk and return a CompletedFrame once all chunks arrive."""
        clean_id = frame_id.strip()
        clean_encoding = encoding.strip().lower()
        if not clean_id:
            raise ValueError("frame_id must not be empty.")
        if clean_encoding not in self.SUPPORTED_ENCODINGS:
            raise ValueError(f"Unsupported encoding: {encoding}")
        if total < 1 or index < 0 or index >= total:
            raise ValueError("Invalid chunk index or total count.")
        if not data:
            raise ValueError("Chunk data must not be empty.")

        pending = self._pending.get(clean_id)
        if pending is None or pending.total != total or pending.encoding != clean_encoding:
            pending = _PendingFrame(total=total, encoding=clean_encoding)
            self._pending[clean_id] = pending

        pending.chunks[index] = data.strip()
        if len(pending.chunks) < total:
            return None

        joined = "".join(pending.chunks[i] for i in range(total))
        self._pending.pop(clean_id, None)
        raw_bytes = self._decode_payload(joined, clean_encoding)
        if len(raw_bytes) > self._max_frame_bytes:
            raise ValueError(
                f"Frame exceeds maximum allowed size ({self._max_frame_bytes} bytes)."
            )

        image_format, width, height = self._inspect_image(raw_bytes)
        return CompletedFrame(
            frame_id=clean_id,
            byte_length=len(raw_bytes),
            encoding=clean_encoding,
            image_format=image_format,
            width=width,
            height=height,
        )

    def clear(self) -> None:
        """Discard all incomplete frames."""
        self._pending.clear()

    @property
    def pending_count(self) -> int:
        """Return the number of frames still waiting for remaining chunks."""
        return len(self._pending)

    @staticmethod
    def _decode_payload(joined: str, encoding: str) -> bytes:
        try:
            if encoding == "base64":
                return base64.b64decode(joined, validate=True)
            return bytes.fromhex(joined)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(f"Malformed {encoding} frame payload.") from exc

    @staticmethod
    def _inspect_image(raw_bytes: bytes) -> tuple[str | None, int | None, int | None]:
        try:
            with Image.open(BytesIO(raw_bytes)) as img:
                return img.format, img.width, img.height
        except (UnidentifiedImageError, OSError):
            return None, None, None
