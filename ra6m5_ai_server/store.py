"""Thread-safe in-memory telemetry, device, and frame store."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import threading
from typing import Any

from .parser import CompletedFrame, FrameReassembler, ParsedTelemetry, parse_payload


@dataclass
class DeviceSummary:
    """Aggregated state for a single reporting MCU node."""

    device_id: str
    last_seen: str
    last_source: str
    last_event_type: str
    event_count: int = 0
    bird_count: int = 0
    last_metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the device state to a dictionary."""
        return {
            "device_id": self.device_id,
            "last_seen": self.last_seen,
            "last_source": self.last_source,
            "last_event_type": self.last_event_type,
            "event_count": self.event_count,
            "bird_count": self.bird_count,
            "last_metrics": dict(self.last_metrics),
        }


class TelemetryStore:
    """Thread-safe state container shared across HTTP, MQTT, and UART bridges."""

    def __init__(
        self,
        max_events: int = 200,
        max_frame_bytes: int = 2 * 1024 * 1024,
    ) -> None:
        self._lock = threading.Lock()
        self._events: deque[ParsedTelemetry] = deque(maxlen=max(1, max_events))
        self._frames: deque[CompletedFrame] = deque(maxlen=50)
        self._reassembler = FrameReassembler(max_frame_bytes=max_frame_bytes)
        self._devices: dict[str, DeviceSummary] = {}
        self._bird_count = 0
        self._total_events = 0
        self._latest_msg = "No Data"

    def ingest(
        self,
        raw_payload: str | bytes | dict[str, Any],
        source: str = "http",
        default_device_id: str = "ra6m5-default",
    ) -> ParsedTelemetry:
        """Parse and record an incoming telemetry payload."""
        parsed = parse_payload(
            raw_payload, source=source, default_device_id=default_device_id
        )
        with self._lock:
            self._events.appendleft(parsed)
            self._total_events += 1
            self._bird_count += parsed.bird_delta
            self._latest_msg = parsed.raw

            device = self._devices.get(parsed.device_id)
            if device is None:
                device = DeviceSummary(
                    device_id=parsed.device_id,
                    last_seen=parsed.timestamp,
                    last_source=parsed.source,
                    last_event_type=parsed.event_type,
                )
                self._devices[parsed.device_id] = device

            device.last_seen = parsed.timestamp
            device.last_source = parsed.source
            device.last_event_type = parsed.event_type
            device.event_count += 1
            device.bird_count += parsed.bird_delta
            if parsed.metrics:
                device.last_metrics.update(parsed.metrics)

        return parsed

    def submit_frame_chunk(
        self,
        frame_id: str,
        index: int,
        total: int,
        data: str,
        encoding: str = "base64",
    ) -> CompletedFrame | None:
        """Append one chunk to the frame reassembler under lock."""
        with self._lock:
            completed = self._reassembler.add_chunk(
                frame_id=frame_id,
                index=index,
                total=total,
                data=data,
                encoding=encoding,
            )
            if completed is not None:
                self._frames.appendleft(completed)
            return completed

    def snapshot(self) -> dict[str, Any]:
        """Return a summary compatible with ``/api/data`` plus device metrics."""
        with self._lock:
            return {
                "status": "ok",
                "birds": self._bird_count,
                "raw_msg": self._latest_msg,
                "total_events": self._total_events,
                "device_count": len(self._devices),
                "devices": {
                    dev_id: summary.to_dict()
                    for dev_id, summary in self._devices.items()
                },
                "recent_frames": [frame.to_dict() for frame in list(self._frames)[:10]],
            }

    def list_events(
        self, limit: int = 20, device_id: str | None = None
    ) -> list[dict[str, Any]]:
        """Return recent parsed events, optionally filtered by ``device_id``."""
        bounded = max(1, min(limit, 200))
        with self._lock:
            events = list(self._events)
        if device_id:
            events = [evt for evt in events if evt.device_id == device_id]
        return [evt.to_dict() for evt in events[:bounded]]

    def reset(self) -> None:
        """Clear all recorded counters, events, devices, and partial frames."""
        with self._lock:
            self._events.clear()
            self._frames.clear()
            self._reassembler.clear()
            self._devices.clear()
            self._bird_count = 0
            self._total_events = 0
            self._latest_msg = "No Data"
