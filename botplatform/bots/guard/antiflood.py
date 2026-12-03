# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Anti-flood: batas jumlah pesan per pengguna dalam jendela waktu, per grup."""

from __future__ import annotations

import time

from ...utils import SlidingWindow


class FloodTracker:
    def __init__(self, now=time.monotonic) -> None:
        self.now = now
        self._windows: dict[int, tuple[int, int, SlidingWindow]] = {}

    def hit(self, chat_id: int, user_id: int, limit: int, seconds: int) -> bool:
        """True jika pesan ini masih wajar; False jika pengguna sedang flood."""
        current = self._windows.get(chat_id)
        if current is None or current[:2] != (limit, seconds):
            current = (limit, seconds, SlidingWindow(limit, seconds, now=self.now))
            self._windows[chat_id] = current
        return current[2].hit(user_id)

    def reset(self, chat_id: int, user_id: int) -> None:
        current = self._windows.get(chat_id)
        if current:
            current[2].reset(user_id)
