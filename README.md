# RA6M5 AI Server

[![CI](https://github.com/2224018636/ra6m5-ai-server/actions/workflows/ci.yml/badge.svg)](https://github.com/2224018636/ra6m5-ai-server/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Lightweight IoT and edge-AI telemetry gateway for **Renesas RA6M5** microcontrollers and companion vision nodes.

> **中文简介**：面向瑞萨 **RA6M5** 单片机与边缘视觉节点的轻量级物联网与 AI 遥测网关，支持 **HTTP REST**、**MQTT（兼容巴法云 Bemfa Cloud / 标准 Broker）** 以及 **UART 串口** 数据接入、分片图像帧重组（Base64/Hex）与多节点状态聚合。

## Features

- **Unified Telemetry Ingestion**: Accepts JSON payloads, legacy `Key:Value` MCU text frames (e.g. `BirdDetected:1,temp=25.4`), and `Motion` markers over HTTP, MQTT, or UART serial.
- **Chunked Frame Reassembly**: Reassembles out-of-order Base64 or Hex image chunks sent by memory-constrained MCUs and validates image dimensions with Pillow.
- **Thread-Safe Device Registry**: Tracks per-node last-seen timestamps, detection counters, recent events ring buffer, and sensor metrics.
- **Zero Hardcoded Secrets**: Configured cleanly via environment variables or `.env` (see `.env.example`).
- **Optional Bridges**: Enable MQTT (`paho-mqtt`) and/or local UART serial (`pyserial`) bridges independently without blocking the Flask server.

## Architecture

```text
+-------------------+       HTTP POST /api/telemetry       +------------------------+
| Renesas RA6M5 MCU | -----------------------------------> |                        |
| (Wi-Fi / Ethernet)|       MQTT (Bemfa / Broker)          |   ra6m5_ai_server      |
|                   | -----------------------------------> |  - Parser & Reassembler|
|  UART / USB-TTL   |       Serial Line Stream             |  - TelemetryStore      |
+-------------------+ -----------------------------------> |  - Flask REST + UI     |
                                                           +------------------------+
```

## Quick Start

```bash
git clone https://github.com/2224018636/ra6m5-ai-server.git
cd ra6m5-ai-server
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env
python app.py
```

By default the server listens on `http://0.0.0.0:10000`.

### Production Run (Gunicorn)

```bash
gunicorn -w 1 -b 0.0.0.0:10000 app:app
```

*(Use a single worker `-w 1` with threads when relying on the built-in in-memory store.)*

## API Reference

| Method & Path | Description |
| --- | --- |
| `GET /` | Live lightweight HTML status dashboard |
| `GET /health` | Service uptime and MQTT/Serial bridge health |
| `GET /api/data` | Summary metrics (`status`, `birds`, `raw_msg`, `devices`, `recent_frames`) |
| `POST /api/telemetry` | Ingest JSON object or raw MCU text frame |
| `GET /api/events?limit=20&device_id=...` | Query recent parsed events |
| `POST /api/frames` | Submit one chunk (`frame_id`, `index`, `total`, `data`, `encoding`) |
| `POST /api/reset` | Clear counters, buffers, and device registry |

### Example Payloads

```bash
# Legacy MCU text frame
curl -X POST http://localhost:10000/api/telemetry -d "BirdDetected:2,temp=24.8"

# Structured JSON telemetry
curl -X POST http://localhost:10000/api/telemetry \
  -H "Content-Type: application/json" \
  -d '{"device_id":"ra6m5-01","event":"bird_detected","count":1,"battery":3.85}'
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## Contributing

Contributions, bug reports, and MCU firmware payload examples are welcome! Please see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Released under the [MIT License](LICENSE).
