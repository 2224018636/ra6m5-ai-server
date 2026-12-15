"""Optional UART serial bridge for locally connected Renesas RA6M5 boards."""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

from .config import ServerConfig
from .store import TelemetryStore

logger = logging.getLogger(__name__)

try:
    import serial  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional runtime dependency
    serial = None


class SerialBridge:
    """Reads newline-delimited telemetry frames from a UART serial port."""

    def __init__(
        self,
        config: ServerConfig,
        store: TelemetryStore,
        serial_factory: Callable[..., Any] | None = None,
    ) -> None:
        self._config = config
        self._store = store
        self._serial_factory = serial_factory
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._running = False
        self._last_error: str | None = None

    @property
    def status(self) -> dict[str, Any]:
        """Return current UART serial bridge status."""
        return {
            "enabled": self._config.serial_enabled,
            "available": serial is not None or self._serial_factory is not None,
            "running": self._running,
            "port": self._config.serial_port,
            "baudrate": self._config.serial_baudrate,
            "last_error": self._last_error,
        }

    def start(self) -> bool:
        """Start the background UART reader if enabled and configured."""
        if not self._config.serial_enabled:
            return False
        if not self._config.serial_port:
            self._last_error = "SERIAL_PORT is empty."
            logger.warning("Serial bridge skipped: %s", self._last_error)
            return False
        if serial is None and self._serial_factory is None:
            self._last_error = "pyserial is not installed."
            logger.warning("Serial bridge skipped: %s", self._last_error)
            return False
        if self._thread is not None and self._thread.is_alive():
            return True

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._read_loop, name="ra6m5-serial-bridge", daemon=True
        )
        self._thread.start()
        return True

    def stop(self) -> None:
        """Signal the serial reader loop to exit."""
        self._stop_event.set()
        self._running = False

    def handle_line(self, line: str | bytes) -> None:
        """Ingest one non-empty UART line into TelemetryStore."""
        text = (
            line.decode("utf-8", errors="replace").strip()
            if isinstance(line, bytes)
            else str(line).strip()
        )
        if not text:
            return
        try:
            self._store.ingest(text, source="serial", default_device_id="ra6m5-uart")
            self._last_error = None
        except ValueError as exc:
            self._last_error = str(exc)

    def _open_port(self) -> Any:
        factory = self._serial_factory if self._serial_factory is not None else serial.Serial
        return factory(
            self._config.serial_port,
            baudrate=self._config.serial_baudrate,
            timeout=1.0,
        )

    def _read_loop(self) -> None:
        try:
            with self._open_port() as port:
                self._running = True
                self._last_error = None
                while not self._stop_event.is_set():
                    raw_line = port.readline()
                    if not raw_line:
                        continue
                    self.handle_line(raw_line)
        except Exception as exc:
            self._last_error = str(exc)
            logger.error("Serial bridge stopped: %s", exc)
        finally:
            self._running = False
