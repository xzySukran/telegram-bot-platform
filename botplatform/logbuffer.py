# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Logging dengan sensor rahasia dan buffer baris terakhir untuk /logs."""

from __future__ import annotations

import logging
from collections import deque
from typing import Iterable

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


class RedactFilter(logging.Filter):
    """Ganti setiap nilai rahasia (token, session, API hash) dengan ***."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self.secrets: list[str] = []
        self.update(secrets)

    def update(self, secrets: Iterable[str]) -> None:
        # Yang panjang dulu, agar token tidak tersensor sebagian.
        self.secrets = sorted({s for s in secrets if s and len(s) >= 6}, key=len, reverse=True)

    def redact(self, text: str) -> str:
        for s in self.secrets:
            text = text.replace(s, "***")
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        message = self.redact(record.getMessage())
        record.msg, record.args = message, None
        if record.exc_info:
            formatted = logging.Formatter().formatException(record.exc_info)
            record.exc_text = self.redact(formatted)
            record.exc_info = None
            record.msg = f"{message}\n{record.exc_text}"
            record.exc_text = None
        return True


class RingBuffer(logging.Handler):
    def __init__(self, capacity: int = 500) -> None:
        super().__init__()
        self.lines: deque[str] = deque(maxlen=capacity)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.lines.append(self.format(record))
        except Exception:  # pragma: no cover - logging tidak boleh menjatuhkan program
            self.handleError(record)

    def tail(self, n: int = 50) -> list[str]:
        return list(self.lines)[-n:]


def setup(secrets: Iterable[str] = (), level: int = logging.INFO) -> tuple[RedactFilter, RingBuffer]:
    redact = RedactFilter(secrets)
    ring = RingBuffer()
    formatter = logging.Formatter(FORMAT)

    stream = logging.StreamHandler()
    for handler in (stream, ring):
        handler.setFormatter(formatter)
        handler.addFilter(redact)

    root = logging.getLogger()
    root.handlers[:] = [stream, ring]
    root.setLevel(level)
    # Library Telegram sangat cerewet di level INFO.
    logging.getLogger("hydrogram").setLevel(logging.WARNING)
    return redact, ring
