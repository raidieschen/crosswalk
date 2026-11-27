# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Logging: rotierende Logdatei + Ringpuffer für die GUI-Ansicht."""
from __future__ import annotations

import logging
import logging.handlers
import threading
from collections import deque
from pathlib import Path

from .config import DATA_DIR, LOG_FILE

_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
_DATEFMT = "%Y-%m-%d %H:%M:%S"


class RingBufferHandler(logging.Handler):
    """Hält die letzten N Logzeilen im Speicher für die Log-Ansicht."""

    def __init__(self, capacity: int = 2000):
        super().__init__()
        self.records: deque[str] = deque(maxlen=capacity)
        self._lock = threading.Lock()
        self._listeners: list = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record)
        except Exception:  # noqa: BLE001 – Logging darf nie crashen
            return
        with self._lock:
            self.records.append(line)
            listeners = list(self._listeners)
        for callback in listeners:
            try:
                callback(line)
            except Exception:  # noqa: BLE001
                pass

    def lines(self) -> list[str]:
        with self._lock:
            return list(self.records)

    def add_listener(self, callback) -> None:
        with self._lock:
            self._listeners.append(callback)


ring_handler = RingBufferHandler()


def setup_logging(verbose: bool = False) -> logging.Logger:
    logger = logging.getLogger("crosswalk")
    if logger.handlers:  # schon eingerichtet
        return logger
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    formatter = logging.Formatter(_FORMAT, datefmt=_DATEFMT)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    file_handler = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    ring_handler.setFormatter(formatter)
    logger.addHandler(ring_handler)

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    console.setLevel(logging.DEBUG if verbose else logging.WARNING)
    logger.addHandler(console)
    return logger


def log_file_path() -> Path:
    return LOG_FILE
