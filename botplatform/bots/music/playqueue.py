# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Antrean lagu per chat."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from .youtube import Track


class QueueFull(Exception):
    pass


@dataclass
class ChatQueue:
    limit: int
    current: Track | None = None
    loop: bool = False
    upcoming: deque[Track] = field(default_factory=deque)

    def add(self, track: Track) -> int:
        """Tambah lagu; kembalikan posisinya (0 = langsung diputar)."""
        if len(self.upcoming) + (1 if self.current else 0) >= self.limit:
            raise QueueFull
        if self.current is None and not self.upcoming:
            self.upcoming.append(track)
            return 0
        self.upcoming.append(track)
        return len(self.upcoming)

    def next(self, skip: bool = False) -> Track | None:
        """Lagu berikutnya. Mode loop mengulang lagu saat ini kecuali di-skip."""
        if self.loop and self.current is not None and not skip:
            return self.current
        self.current = self.upcoming.popleft() if self.upcoming else None
        return self.current

    def clear(self) -> None:
        self.current = None
        self.upcoming.clear()
        self.loop = False

    @property
    def playing(self) -> bool:
        return self.current is not None


class Queues:
    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._queues: dict[int, ChatQueue] = {}

    def get(self, chat_id: int) -> ChatQueue:
        return self._queues.setdefault(chat_id, ChatQueue(self.limit))

    def active_chats(self) -> list[int]:
        return [chat for chat, q in self._queues.items() if q.playing]

    def drop(self, chat_id: int) -> None:
        self._queues.pop(chat_id, None)
