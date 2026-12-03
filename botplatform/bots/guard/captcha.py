# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Captcha anggota baru: dibisukan sampai menekan tombol; lewat batas waktu -> dikeluarkan."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass


@dataclass
class Pending:
    chat_id: int
    user_id: int
    message_id: int
    task: asyncio.Task | None = None


class CaptchaBook:
    """Daftar captcha yang menunggu jawaban."""

    def __init__(self) -> None:
        self._pending: dict[tuple[int, int], Pending] = {}

    def add(self, chat_id: int, user_id: int, message_id: int, timeout: float,
            on_timeout: Callable[[Pending], Awaitable[None]]) -> Pending:
        self.cancel(chat_id, user_id)
        pending = Pending(chat_id, user_id, message_id)

        async def wait() -> None:
            await asyncio.sleep(timeout)
            if self._pending.get((chat_id, user_id)) is pending:
                del self._pending[(chat_id, user_id)]
                await on_timeout(pending)

        pending.task = asyncio.create_task(wait())
        self._pending[(chat_id, user_id)] = pending
        return pending

    def solve(self, chat_id: int, user_id: int) -> Pending | None:
        pending = self._pending.pop((chat_id, user_id), None)
        if pending and pending.task:
            pending.task.cancel()
        return pending

    def cancel(self, chat_id: int, user_id: int) -> None:
        self.solve(chat_id, user_id)

    def cancel_all(self) -> None:
        for key in list(self._pending):
            self.cancel(*key)

    def __contains__(self, key: tuple[int, int]) -> bool:
        return key in self._pending
