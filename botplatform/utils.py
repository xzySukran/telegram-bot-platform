# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Fungsi kecil yang dipakai banyak bot."""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from collections.abc import Hashable

_DURATION_RE = re.compile(r"^\s*(\d+)\s*([smhdw]?)\s*$", re.IGNORECASE)
_UNITS = {"": 60, "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def parse_duration(text: str | int | float) -> int:
    """'30s', '10m', '2h', '1d', '1w' -> detik. Angka tanpa satuan dianggap menit."""
    if isinstance(text, (int, float)):
        return int(text)
    m = _DURATION_RE.match(str(text))
    if not m:
        raise ValueError(f"durasi tidak dikenali: {text!r} (contoh: 30s, 10m, 2h, 1d)")
    return int(m.group(1)) * _UNITS[m.group(2).lower()]


def human_duration(seconds: int) -> str:
    seconds = int(seconds)
    if seconds <= 0:
        return "0 detik"
    parts = []
    for unit, size in (("hari", 86400), ("jam", 3600), ("menit", 60), ("detik", 1)):
        value, seconds = divmod(seconds, size)
        if value:
            parts.append(f"{value} {unit}")
    return " ".join(parts[:2])


def clock(seconds: int | float | None) -> str:
    """Durasi lagu: 3:07 atau 1:02:03."""
    if not seconds:
        return "?"
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class SlidingWindow:
    """Hitung kejadian per kunci dalam jendela waktu (rate limit, anti-flood)."""

    def __init__(self, limit: int, window_seconds: float, now=time.monotonic) -> None:
        self.limit = limit
        self.window = window_seconds
        self.now = now
        self._events: dict[Hashable, deque[float]] = defaultdict(deque)

    def hit(self, key: Hashable) -> bool:
        """Catat satu kejadian. True jika masih dalam batas, False jika melewati batas."""
        t = self.now()
        events = self._events[key]
        while events and t - events[0] > self.window:
            events.popleft()
        events.append(t)
        return len(events) <= self.limit

    def reset(self, key: Hashable) -> None:
        self._events.pop(key, None)

    def retry_after(self, key: Hashable) -> float:
        events = self._events.get(key)
        if not events:
            return 0.0
        return max(0.0, self.window - (self.now() - events[0]))
