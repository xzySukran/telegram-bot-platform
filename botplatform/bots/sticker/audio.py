# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Sesi /addstiker: pasangkan gambar dan audio yang dikirim terpisah.

Sesi terikat pada bot + user ID, berlaku 10 menit, memakai gambar dan audio
terakhir yang belum dipakai, dan media yang sudah dipakai tidak dipakai lagi.
Stiker Telegram tidak bisa berisi audio, jadi hasilnya dua pesan berurutan.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

SESSION_SECONDS = 600


@dataclass
class _Slot:
    message: Any
    at: float


@dataclass
class _Session:
    image: _Slot | None = None
    audio: _Slot | None = None
    touched: float = field(default_factory=time.monotonic)


class PairSessions:
    def __init__(self, ttl: float = SESSION_SECONDS, now=time.monotonic) -> None:
        self.ttl = ttl
        self.now = now
        self._sessions: dict[tuple[str, int], _Session] = {}

    def _fresh(self, slot: _Slot | None) -> bool:
        return slot is not None and self.now() - slot.at <= self.ttl

    def remember(self, bot_key: str, user_id: int, kind: str, message: Any) -> None:
        if kind not in {"image", "audio"}:
            raise ValueError(kind)
        self.cleanup()
        session = self._sessions.setdefault((bot_key, user_id), _Session())
        setattr(session, kind, _Slot(message, self.now()))
        session.touched = self.now()

    def take(self, bot_key: str, user_id: int) -> tuple[Any | None, Any | None]:
        """Ambil pasangan. Jika lengkap, keduanya ditandai terpakai (dihapus dari sesi)."""
        session = self._sessions.get((bot_key, user_id))
        if session is None:
            return None, None
        image = session.image.message if self._fresh(session.image) else None
        audio = session.audio.message if self._fresh(session.audio) else None
        if image is not None and audio is not None:
            del self._sessions[(bot_key, user_id)]
        return image, audio

    def cleanup(self) -> None:
        expired = [
            key for key, s in self._sessions.items()
            if not self._fresh(s.image) and not self._fresh(s.audio)
        ]
        for key in expired:
            del self._sessions[key]

    def __len__(self) -> int:
        return len(self._sessions)
