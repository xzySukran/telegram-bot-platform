# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Pack stiker pribadi pengguna (/kang, /mypack).

Nama pack: u<userid>_by_<username_bot>, lanjutan u<userid>_2_by_<username_bot>.
Satu pack menampung maksimal 120 stiker.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ...botapi import BotAPI, BotAPIError
from ...db import Database

PACK_LIMIT = 120

SCHEMA = """
CREATE TABLE IF NOT EXISTS sticker_packs (
    name    TEXT PRIMARY KEY,
    bot_key TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    number  INTEGER NOT NULL,
    count   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS sticker_packs_user ON sticker_packs (bot_key, user_id);
"""


class PackError(Exception):
    """Pesan aman untuk pengguna."""


@dataclass(frozen=True)
class PackResult:
    name: str
    created: bool

    @property
    def link(self) -> str:
        return f"https://t.me/addstickers/{self.name}"


def pack_name(user_id: int, bot_username: str, number: int) -> str:
    middle = "" if number == 1 else f"_{number}"
    return f"u{user_id}{middle}_by_{bot_username}"


def pack_title(first_name: str, number: int) -> str:
    base = f"Stiker {first_name or 'aku'}"[:56]
    return base if number == 1 else f"{base} #{number}"


def _friendly(exc: BotAPIError) -> str:
    text = exc.description.upper()
    if "PEER_ID_INVALID" in text or "USER_NOT_FOUND" in text or "CHAT NOT FOUND" in text:
        return "Buka chat pribadi dengan bot ini dan tekan Start dulu, lalu ulangi /kang."
    if "STICKER_PNG_DIMENSIONS" in text or "DIMENSIONS" in text or "STICKER_VIDEO" in text:
        return "Telegram menolak ukuran stiker ini. Coba file lain."
    if "TOO MANY REQUESTS" in text or "FLOOD" in text:
        return "Terlalu sering. Coba lagi beberapa menit lagi."
    return f"Telegram menolak: {exc.description}"


async def ensure_schema(db: Database) -> None:
    await db.ensure_schema(SCHEMA)


async def user_packs(db: Database, bot_key: str, user_id: int) -> list[tuple[str, int]]:
    return await db.fetch(
        "SELECT name, count FROM sticker_packs WHERE bot_key = ? AND user_id = ? ORDER BY number",
        (bot_key, user_id),
    )


async def add_to_user_pack(
    api: BotAPI, db: Database, *, bot_key: str, bot_username: str, user_id: int, first_name: str,
    file: Path, fmt: str, emoji: str,
) -> PackResult:
    row = await db.fetchone(
        "SELECT name, number, count FROM sticker_packs WHERE bot_key = ? AND user_id = ? "
        "ORDER BY number DESC LIMIT 1",
        (bot_key, user_id),
    )
    number = row[1] if row else 1
    count = row[2] if row else 0
    if row and count >= PACK_LIMIT:
        number, count, row = number + 1, 0, None

    for _ in range(3):  # pack penuh di sisi Telegram -> lanjut ke pack berikutnya
        name = pack_name(user_id, bot_username, number)
        try:
            if row is None and await api.get_sticker_set(name) is None:
                await api.create_sticker_set(user_id, name, pack_title(first_name, number), file, fmt, emoji)
                created = True
            else:
                await api.add_sticker(user_id, name, file, fmt, emoji)
                created = False
        except BotAPIError as exc:
            if "STICKERS_TOO_MUCH" in exc.description.upper():
                await _save(db, name, bot_key, user_id, number, PACK_LIMIT)
                number, row = number + 1, None
                continue
            raise PackError(_friendly(exc)) from exc
        await _save(db, name, bot_key, user_id, number, (0 if created else count) + 1)
        return PackResult(name, created)
    raise PackError("Pack stikermu sudah penuh. Hubungi owner bot.")


async def _save(db: Database, name: str, bot_key: str, user_id: int, number: int, count: int) -> None:
    await db.execute(
        "INSERT INTO sticker_packs (name, bot_key, user_id, number, count) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(name) DO UPDATE SET count = excluded.count",
        (name, bot_key, user_id, number, count),
    )
