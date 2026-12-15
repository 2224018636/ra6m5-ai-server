"""Flask application factory and REST API endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from flask import Flask, jsonify, render_template_string, request

from .config import ServerConfig
from .mqtt_bridge import MqttBridge
from .serial_bridge import SerialBridge
from .store import TelemetryStore

_DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>RA6M5 AI Server</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; margin: 2rem auto; max-width: 820px; padding: 0 1rem; color: #1f2937; }
    .card { border: 1px solid #e5e7eb; border-radius: 10px; padding: 1rem 1.25rem; margin-bottom: 1rem; background: #fff; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 0.75rem; }
    .metric { font-size: 1.6rem; font-weight: 700; color: #111827; }
    .label { font-size: 0.85rem; color: #6b7280; }
    code { background: #f3f4f6; padding: 0.15rem 0.35rem; border-radius: 4px; }
  </style>
</head>
<body>
  <h1>Renesas RA6M5 AI Server</h1>
  <div class="card grid">
    <div><div class="label">Status</div><div class="metric" id="status">{{ summary.status }}</div></div>
    <div><div class="label">Detections (Birds/Motion)</div><div class="metric" id="birds">{{ summary.birds }}</div></div>
    <div><div class="label">Total Events</div><div class="metric" id="events">{{ summary.total_events }}</div></div>
    <div><div class="label">Active Nodes</div><div class="metric" id="devices">{{ summary.device_count }}</div></div>
  </div>
  <div class="card">
    <div class="label">Latest Raw Message</div>
    <p><code id="raw">{{ summary.raw_msg }}</code></p>
    <div class="label">API Endpoints</div>
    <ul>
      <li><code>GET /health</code> — service &amp; bridge health</li>
      <li><code>GET /api/data</code> — telemetry summary &amp; device registry</li>
      <li><code>POST /api/telemetry</code> — ingest JSON or MCU text frame</li>
      <li><code>GET /api/events</code> — recent parsed events</li>
      <li><code>POST /api/frames</code> — chunked Base64/Hex image frame upload</li>
    </ul>
  </div>
</body>
</html>
"""


def _parse_int_arg(name: str, default: int) -> int:
    raw = request.args.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def create_app(
    config: ServerConfig | None = None,
    store: TelemetryStore | None = None,
    start_bridges: bool = False,
) -> Flask:
    """Create and configure the Flask application instance."""
    cfg = config or ServerConfig.from_env()
    telemetry_store = store or TelemetryStore(
        max_events=cfg.max_events,
        max_frame_bytes=cfg.max_frame_bytes,
    )
    mqtt_bridge = MqttBridge(cfg, telemetry_store)
    serial_bridge = SerialBridge(cfg, telemetry_store)

    if start_bridges:
        mqtt_bridge.start()
        serial_bridge.start()

    app = Flask(__name__)
    started_at = datetime.now(timezone.utc)
    app.extensions["ra6m5_config"] = cfg
    app.extensions["ra6m5_store"] = telemetry_store
    app.extensions["ra6m5_mqtt"] = mqtt_bridge
    app.extensions["ra6m5_serial"] = serial_bridge

    @app.get("/")
    def index() -> Any:
        summary = telemetry_store.snapshot()
        return render_template_string(_DASHBOARD_HTML, summary=summary)

    @app.get("/health")
    def health() -> Any:
        uptime_seconds = round(
            (datetime.now(timezone.utc) - started_at).total_seconds(), 2
        )
        return jsonify(
            {
                "status": "ok",
                "uptime_seconds": uptime_seconds,
                "mqtt": mqtt_bridge.status,
                "serial": serial_bridge.status,
            }
        )

    @app.get("/api/data")
    def get_data() -> Any:
        return jsonify(telemetry_store.snapshot())

    @app.get("/api/events")
    def get_events() -> Any:
        limit = _parse_int_arg("limit", default=20)
        device_id = request.args.get("device_id")
        events = telemetry_store.list_events(limit=limit, device_id=device_id)
        return jsonify({"status": "ok", "count": len(events), "events": events})

    @app.post("/api/telemetry")
    def post_telemetry() -> Any:
        payload: Any
        if request.is_json:
            payload = request.get_json(silent=True)
            if payload is None:
                return jsonify({"status": "error", "error": "Invalid JSON body."}), 400
            if not isinstance(payload, dict):
                return (
                    jsonify({"status": "error", "error": "JSON payload must be an object."}),
                    400,
                )
        else:
            payload = request.get_data(as_text=True)

        source = request.args.get("source", "http").strip() or "http"
        device_id = request.args.get("device_id", "ra6m5-default").strip() or "ra6m5-default"
        try:
            event = telemetry_store.ingest(
                payload, source=source, default_device_id=device_id
            )
        except ValueError as exc:
            return jsonify({"status": "error", "error": str(exc)}), 400

        return jsonify({"status": "ok", "event": event.to_dict()}), 201

    @app.post("/api/frames")
    def post_frame_chunk() -> Any:
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({"status": "error", "error": "JSON object body required."}), 400

        frame_id = str(body.get("frame_id", ""))
        encoding = str(body.get("encoding", "base64"))
        data = str(body.get("data", ""))
        try:
            index = int(body.get("index", -1))
            total = int(body.get("total", 0))
            completed = telemetry_store.submit_frame_chunk(
                frame_id=frame_id,
                index=index,
                total=total,
                data=data,
                encoding=encoding,
            )
        except (TypeError, ValueError) as exc:
            return jsonify({"status": "error", "error": str(exc)}), 400

        if completed is None:
            return (
                jsonify(
                    {
                        "status": "pending",
                        "frame_id": frame_id.strip(),
                        "received_index": index,
                        "total": total,
                    }
                ),
                202,
            )

        return jsonify({"status": "completed", "frame": completed.to_dict()}), 201

    @app.post("/api/reset")
    def reset_store() -> Any:
        telemetry_store.reset()
        return jsonify({"status": "ok"})

    return app
