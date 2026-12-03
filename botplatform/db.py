# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Database SQLite untuk plan gratis.

Memakai sqlite3 bawaan Python yang dijalankan di thread terpisah, agar tidak
memblokir event loop. Dukungan PostgreSQL (plan berbayar) menyusul.
"""

from __future__ import annotations

import asyncio
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sudo_users (
    user_id  INTEGER PRIMARY KEY,
    added_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS chats (
    bot_key  TEXT NOT NULL,
    chat_id  INTEGER NOT NULL,
    seen_at  INTEGER NOT NULL,
    PRIMARY KEY (bot_key, chat_id)
);
CREATE TABLE IF NOT EXISTS activity (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      INTEGER NOT NULL,
    bot_key TEXT NOT NULL,
    kind    TEXT NOT NULL,
    detail  TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS activity_ts ON activity (ts);
"""

ACTIVITY_KEEP = 5000


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._conn: sqlite3.Connection | None = None
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)

        def _open() -> sqlite3.Connection:
            conn = sqlite3.connect(self.path, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            conn.commit()
            return conn

        self._conn = await asyncio.to_thread(_open)

    async def close(self) -> None:
        if self._conn is not None:
            conn, self._conn = self._conn, None
            await asyncio.to_thread(conn.close)

    async def ensure_schema(self, sql: str) -> None:
        """Dipakai modul bot untuk membuat tabelnya sendiri."""
        if self._conn is None:
            raise RuntimeError("database belum terhubung")
        conn = self._conn
        async with self._lock:
            await asyncio.to_thread(conn.executescript, sql)

    async def execute(self, sql: str, params: tuple = ()) -> int:
        """Jalankan perintah tulis; kembalikan jumlah baris terpengaruh."""
        if self._conn is None:
            raise RuntimeError("database belum terhubung")
        conn = self._conn

        def _do() -> int:
            cur = conn.execute(sql, params)
            conn.commit()
            return cur.rowcount

        async with self._lock:
            return await asyncio.to_thread(_do)

    async def fetch(self, sql: str, params: tuple = ()) -> list[tuple]:
        return [tuple(r) for r in await self._run(sql, params, fetch=True)]

    async def fetchone(self, sql: str, params: tuple = ()) -> tuple | None:
        rows = await self.fetch(sql, params)
        return rows[0] if rows else None

    async def _run(self, sql: str, params: tuple = (), *, fetch: bool = False):
        if self._conn is None:
            raise RuntimeError("database belum terhubung")
        conn = self._conn

        def _do():
            cur = conn.execute(sql, params)
            rows = cur.fetchall() if fetch else None
            conn.commit()
            return rows

        async with self._lock:
            return await asyncio.to_thread(_do)

    # ---- kv
    async def get(self, key: str, default: str | None = None) -> str | None:
        rows = await self._run("SELECT value FROM kv WHERE key = ?", (key,), fetch=True)
        return rows[0][0] if rows else default

    async def set(self, key: str, value: str) -> None:
        await self._run(
            "INSERT INTO kv (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    # ---- sudo
    async def add_sudo(self, user_id: int) -> None:
        await self._run(
            "INSERT OR IGNORE INTO sudo_users (user_id, added_at) VALUES (?, ?)",
            (user_id, int(time.time())),
        )

    async def remove_sudo(self, user_id: int) -> bool:
        before = await self.list_sudo()
        await self._run("DELETE FROM sudo_users WHERE user_id = ?", (user_id,))
        return user_id in before

    async def list_sudo(self) -> list[int]:
        rows = await self._run("SELECT user_id FROM sudo_users ORDER BY added_at", fetch=True)
        return [r[0] for r in rows]

    # ---- chats yang pernah dilayani bot (untuk /broadcast)
    async def touch_chat(self, bot_key: str, chat_id: int) -> None:
        await self._run(
            "INSERT INTO chats (bot_key, chat_id, seen_at) VALUES (?, ?, ?) "
            "ON CONFLICT(bot_key, chat_id) DO UPDATE SET seen_at = excluded.seen_at",
            (bot_key, chat_id, int(time.time())),
        )

    async def chats_of(self, bot_key: str) -> list[int]:
        rows = await self._run(
            "SELECT chat_id FROM chats WHERE bot_key = ? ORDER BY seen_at DESC", (bot_key,), fetch=True
        )
        return [r[0] for r in rows]

    async def forget_chat(self, bot_key: str, chat_id: int) -> None:
        await self._run("DELETE FROM chats WHERE bot_key = ? AND chat_id = ?", (bot_key, chat_id))

    # ---- aktivitas
    async def log_activity(self, bot_key: str, kind: str, detail: str = "") -> None:
        await self._run(
            "INSERT INTO activity (ts, bot_key, kind, detail) VALUES (?, ?, ?, ?)",
            (int(time.time()), bot_key, kind, detail[:500]),
        )
        await self._run(
            "DELETE FROM activity WHERE id <= (SELECT MAX(id) FROM activity) - ?", (ACTIVITY_KEEP,)
        )

    async def recent_activity(self, limit: int = 20) -> list[tuple[int, str, str, str]]:
        rows = await self._run(
            "SELECT ts, bot_key, kind, detail FROM activity ORDER BY id DESC LIMIT ?",
            (limit,),
            fetch=True,
        )
        return [tuple(r) for r in rows]
