# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Keadaan bersama seluruh platform selama program berjalan."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any

from . import config
from .activation import Activation, BotSpec
from .db import Database
from .logbuffer import RedactFilter, RingBuffer
from .plan import PlanResult
from .report import BotStatus


@dataclass
class Platform:
    env: dict[str, str]
    env_path: Path
    data_dir: Path
    settings: dict[str, Any]
    plan: PlanResult
    activation: Activation
    db: Database
    redact: RedactFilter
    ring: RingBuffer

    statuses: dict[str, BotStatus] = field(default_factory=dict)
    clients: dict[str, Any] = field(default_factory=dict)  # key -> hydrogram.Client (bot)
    assistants: dict[str, Any] = field(default_factory=dict)  # key -> hydrogram.Client (akun user)
    specs: dict[str, BotSpec] = field(default_factory=dict)
    sudo_ids: set[int] = field(default_factory=set)
    seen_chats: set[tuple[str, int]] = field(default_factory=set)
    stop_event: asyncio.Event = field(default_factory=asyncio.Event)
    restart_requested: bool = False
    startup_hooks: dict[str, list[Callable[[], Awaitable[None]]]] = field(default_factory=dict)
    shutdown_hooks: list[Callable[[], Awaitable[None]]] = field(default_factory=list)
    background: list[asyncio.Task] = field(default_factory=list)

    def on_started(self, bot_key: str, hook: Callable[[], Awaitable[None]]) -> None:
        """Jalankan hook setelah bot ini berhasil login (mis. buat tabel, mulai tugas latar)."""
        self.startup_hooks.setdefault(bot_key, []).append(hook)

    def on_shutdown(self, hook: Callable[[], Awaitable[None]]) -> None:
        self.shutdown_hooks.append(hook)

    def spawn(self, coro: Coroutine) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self.background.append(task)
        return task

    @property
    def owner_id(self) -> int:
        return int(config.get(self.env, "OWNER_ID"))

    @property
    def log_chat(self) -> int:
        return int(config.get(self.env, "BOTLOG_CHATID"))

    def is_owner(self, user_id: int | None) -> bool:
        return user_id is not None and user_id == self.owner_id

    def is_admin(self, user_id: int | None) -> bool:
        return user_id is not None and (user_id == self.owner_id or user_id in self.sudo_ids)

    async def load_sudo(self) -> None:
        from_env = {int(x) for x in config.get(self.env, "SUDO_USERS").split() if x.isdigit()}
        self.sudo_ids = from_env | set(await self.db.list_sudo())

    def request_restart(self) -> None:
        self.restart_requested = True
        self.stop_event.set()
