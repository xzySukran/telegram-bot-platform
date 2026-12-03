# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Kode link File Store dan penyimpanannya.

Kode berisi karakter acak (huruf, angka, _ dan -), sesuai karakter yang
diterima parameter start Telegram, dan tidak dibuat dari ID pesan agar link
file lain tidak bisa ditebak. Database hanya menyimpan kode, ID pesan di
channel gudang, pengunggah, waktu, dan jumlah pengambilan.
"""

from __future__ import annotations

import re
import secrets
import string
import time
from dataclasses import dataclass

from ...db import Database

ALPHABET = string.ascii_letters + string.digits + "_-"
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
LINK_RE = re.compile(r"(?:start=|/start\s+)([A-Za-z0-9_-]{4,64})")

SCHEMA = """
CREATE TABLE IF NOT EXISTS filestore_links (
    code        TEXT PRIMARY KEY,
    bot_key     TEXT NOT NULL,
    channel_id  INTEGER NOT NULL,
    message_ids TEXT NOT NULL,
    uploader    INTEGER NOT NULL,
    created_at  INTEGER NOT NULL,
    revoked     INTEGER NOT NULL DEFAULT 0,
    hits        INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS filestore_links_bot ON filestore_links (bot_key);
CREATE TABLE IF NOT EXISTS filestore_deletes (
    chat_id    INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    delete_at  INTEGER NOT NULL,
    PRIMARY KEY (chat_id, message_id)
);
"""


def new_code(length: int = 12) -> str:
    length = max(8, min(int(length), 64))
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def extract_code(text: str) -> str | None:
    """Ambil kode dari '/start KODE', link t.me/...?start=KODE, atau kode polos."""
    text = (text or "").strip()
    m = LINK_RE.search(text)
    if m:
        return m.group(1)
    return text if CODE_RE.match(text) else None


@dataclass(frozen=True)
class Link:
    code: str
    channel_id: int
    message_ids: list[int]
    uploader: int
    revoked: bool
    hits: int


class FileStore:
    def __init__(self, db: Database, bot_key: str) -> None:
        self.db = db
        self.bot_key = bot_key

    async def setup(self) -> None:
        await self.db.ensure_schema(SCHEMA)

    async def create(self, channel_id: int, message_ids: list[int], uploader: int, length: int = 12) -> str:
        if not message_ids:
            raise ValueError("tidak ada file")
        ids = ",".join(str(i) for i in message_ids)
        for _ in range(10):
            code = new_code(length)
            exists = await self.db.fetchone("SELECT 1 FROM filestore_links WHERE code = ?", (code,))
            if exists:
                continue
            await self.db.execute(
                "INSERT INTO filestore_links (code, bot_key, channel_id, message_ids, uploader, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (code, self.bot_key, channel_id, ids, uploader, int(time.time())),
            )
            return code
        raise RuntimeError("gagal membuat kode unik")

    async def get(self, code: str) -> Link | None:
        row = await self.db.fetchone(
            "SELECT code, channel_id, message_ids, uploader, revoked, hits FROM filestore_links "
            "WHERE code = ? AND bot_key = ?",
            (code, self.bot_key),
        )
        if row is None:
            return None
        return Link(row[0], row[1], [int(x) for x in row[2].split(",") if x], row[3], bool(row[4]), row[5])

    async def revoke(self, code: str) -> bool:
        changed = await self.db.execute(
            "UPDATE filestore_links SET revoked = 1 WHERE code = ? AND bot_key = ? AND revoked = 0",
            (code, self.bot_key),
        )
        return changed > 0

    async def count_hit(self, code: str) -> None:
        await self.db.execute(
            "UPDATE filestore_links SET hits = hits + 1 WHERE code = ? AND bot_key = ?", (code, self.bot_key)
        )

    async def stats(self) -> dict:
        row = await self.db.fetchone(
            "SELECT COUNT(*), COALESCE(SUM(LENGTH(message_ids) - LENGTH(REPLACE(message_ids, ',', '')) + 1), 0), "
            "COALESCE(SUM(hits), 0), COALESCE(SUM(revoked), 0) FROM filestore_links WHERE bot_key = ?",
            (self.bot_key,),
        )
        top = await self.db.fetch(
            "SELECT code, hits FROM filestore_links WHERE bot_key = ? AND revoked = 0 "
            "ORDER BY hits DESC, created_at DESC LIMIT 5",
            (self.bot_key,),
        )
        return {"links": row[0], "files": row[1], "hits": row[2], "revoked": row[3], "top": top}

    # ---- auto-delete
    async def schedule_delete(self, chat_id: int, message_ids: list[int], delete_at: int) -> None:
        for mid in message_ids:
            await self.db.execute(
                "INSERT OR REPLACE INTO filestore_deletes (chat_id, message_id, delete_at) VALUES (?, ?, ?)",
                (chat_id, mid, delete_at),
            )

    async def due_deletes(self, now: int) -> dict[int, list[int]]:
        rows = await self.db.fetch(
            "SELECT chat_id, message_id FROM filestore_deletes WHERE delete_at <= ? ORDER BY chat_id", (now,)
        )
        grouped: dict[int, list[int]] = {}
        for chat_id, mid in rows:
            grouped.setdefault(chat_id, []).append(mid)
        return grouped

    async def forget_deletes(self, chat_id: int, message_ids: list[int]) -> None:
        for mid in message_ids:
            await self.db.execute(
                "DELETE FROM filestore_deletes WHERE chat_id = ? AND message_id = ?", (chat_id, mid)
            )
