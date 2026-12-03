# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Handler yang ada di semua bot: pencatat chat dan /id."""

from __future__ import annotations

import logging

from hydrogram import Client, filters
from hydrogram.handlers import MessageHandler
from hydrogram.types import Message

from ..context import Platform

log = logging.getLogger(__name__)

TRACK_GROUP = -1  # dijalankan sebelum handler lain


def _forward_source_id(message: Message) -> int | None:
    """ID chat asal pesan terusan (berguna untuk mencari ID channel)."""
    chat = getattr(message, "forward_from_chat", None)
    if chat is not None:
        return chat.id
    origin = getattr(message, "forward_origin", None)
    for attr in ("chat", "sender_chat"):
        chat = getattr(origin, attr, None)
        if chat is not None:
            return chat.id
    return None


def register(app: Client, platform: Platform, bot_key: str) -> None:
    async def track(_: Client, message: Message) -> None:
        if message.chat is None:
            return
        marker = (bot_key, message.chat.id)
        if marker in platform.seen_chats:
            return
        platform.seen_chats.add(marker)
        try:
            await platform.db.touch_chat(bot_key, message.chat.id)
        except Exception:
            log.exception("gagal mencatat chat untuk %s", bot_key)

    async def show_id(_: Client, message: Message) -> None:
        lines = [f"Chat ID: {message.chat.id}"]
        if message.from_user:
            lines.append(f"User ID kamu: {message.from_user.id}")
        replied = message.reply_to_message
        if replied and replied.from_user:
            lines.append(f"User ID pesan yang di-reply: {replied.from_user.id}")
        source = _forward_source_id(replied) if replied else _forward_source_id(message)
        if source is not None:
            lines.append(f"ID chat asal pesan terusan: {source}")
        await message.reply_text("\n".join(lines), quote=True)

    app.add_handler(MessageHandler(track), group=TRACK_GROUP)
    app.add_handler(MessageHandler(show_id, filters.command("id")))
