# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Aturan Bot Guard: pengaturan per grup, deteksi link, kata terlarang, warn, gban."""

from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field, fields

from ...db import Database
from ...utils import parse_duration

LINK_RE = re.compile(
    r"(https?://|www\.|t\.me/|telegram\.(?:me|dog)/|tg://"
    r"|\b[a-z0-9][a-z0-9-]{1,62}\."
    r"(?:com|net|org|id|io|me|xyz|co|info|biz|site|online|link|ly|gg|app|top|shop|store|click|vip)\b)",
    re.IGNORECASE,
)
LINK_ENTITY_TYPES = {"url", "text_link"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS guard_settings (
    bot_key TEXT NOT NULL,
    chat_id INTEGER NOT NULL,
    data    TEXT NOT NULL,
    PRIMARY KEY (bot_key, chat_id)
);
CREATE TABLE IF NOT EXISTS guard_warns (
    bot_key TEXT NOT NULL,
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    count   INTEGER NOT NULL,
    PRIMARY KEY (bot_key, chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS guard_gbans (
    user_id   INTEGER PRIMARY KEY,
    reason    TEXT NOT NULL DEFAULT '',
    banned_by INTEGER NOT NULL,
    banned_at INTEGER NOT NULL
);
"""

TOGGLES = {
    "captcha": "Captcha anggota baru",
    "antiflood": "Anti-flood",
    "antilink": "Anti-link",
    "antiforward": "Anti-forward channel",
}


@dataclass
class GroupSettings:
    captcha: bool = True
    captcha_timeout: int = 120
    captcha_action: str = "kick"
    antiflood: bool = True
    flood_messages: int = 6
    flood_seconds: int = 10
    flood_action: str = "mute"
    flood_duration: int = 600
    antilink: bool = True
    antiforward: bool = False
    warn_limit: int = 3
    blacklist: list[str] = field(default_factory=list)

    @classmethod
    def from_defaults(cls, cfg: dict) -> GroupSettings:
        flood = cfg.get("antiflood", {})
        captcha = cfg.get("captcha", {})
        return cls(
            captcha_timeout=parse_duration(captcha.get("timeout", "120s")),
            captcha_action=str(captcha.get("action", "kick")),
            flood_messages=int(flood.get("messages", 6)),
            flood_seconds=_seconds(flood.get("seconds", 10)),
            flood_action=str(flood.get("action", "mute")),
            flood_duration=parse_duration(flood.get("duration", "10m")),
            warn_limit=int(cfg.get("warn_limit", 3)),
        )

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    def merged(self, data: str) -> GroupSettings:
        known = {f.name for f in fields(self)}
        values = {k: v for k, v in json.loads(data).items() if k in known}
        return GroupSettings(**{**asdict(self), **values})


def _seconds(value) -> int:
    """Angka polos di kolom 'seconds' berarti detik (bukan menit seperti parse_duration)."""
    return int(value) if str(value).strip().isdigit() else parse_duration(value)


def contains_link(text: str, entity_types: list[str] | None = None) -> bool:
    if entity_types and LINK_ENTITY_TYPES & {t.lower() for t in entity_types}:
        return True
    return bool(LINK_RE.search(text or ""))


def blacklist_hit(text: str, words: list[str]) -> str | None:
    lowered = (text or "").lower()
    for word in words:
        w = word.lower().strip()
        if not w:
            continue
        if " " in w:
            if w in lowered:
                return word
        elif re.search(rf"(?<!\w){re.escape(w)}(?!\w)", lowered):
            return word
    return None


class GuardStore:
    def __init__(self, db: Database, bot_key: str, defaults: GroupSettings) -> None:
        self.db = db
        self.bot_key = bot_key
        self.defaults = defaults
        self._cache: dict[int, GroupSettings] = {}

    async def setup(self) -> None:
        await self.db.ensure_schema(SCHEMA)

    async def settings(self, chat_id: int) -> GroupSettings:
        if chat_id in self._cache:
            return self._cache[chat_id]
        row = await self.db.fetchone(
            "SELECT data FROM guard_settings WHERE bot_key = ? AND chat_id = ?", (self.bot_key, chat_id)
        )
        value = self.defaults.merged(row[0]) if row else GroupSettings(**asdict(self.defaults))
        self._cache[chat_id] = value
        return value

    async def save(self, chat_id: int, value: GroupSettings) -> None:
        self._cache[chat_id] = value
        await self.db.execute(
            "INSERT INTO guard_settings (bot_key, chat_id, data) VALUES (?, ?, ?) "
            "ON CONFLICT(bot_key, chat_id) DO UPDATE SET data = excluded.data",
            (self.bot_key, chat_id, value.to_json()),
        )

    # ---- warn
    async def add_warn(self, chat_id: int, user_id: int) -> int:
        await self.db.execute(
            "INSERT INTO guard_warns (bot_key, chat_id, user_id, count) VALUES (?, ?, ?, 1) "
            "ON CONFLICT(bot_key, chat_id, user_id) DO UPDATE SET count = count + 1",
            (self.bot_key, chat_id, user_id),
        )
        return await self.warns(chat_id, user_id)

    async def remove_warn(self, chat_id: int, user_id: int) -> int:
        await self.db.execute(
            "UPDATE guard_warns SET count = MAX(count - 1, 0) WHERE bot_key = ? AND chat_id = ? AND user_id = ?",
            (self.bot_key, chat_id, user_id),
        )
        return await self.warns(chat_id, user_id)

    async def reset_warns(self, chat_id: int, user_id: int) -> None:
        await self.db.execute(
            "DELETE FROM guard_warns WHERE bot_key = ? AND chat_id = ? AND user_id = ?",
            (self.bot_key, chat_id, user_id),
        )

    async def warns(self, chat_id: int, user_id: int) -> int:
        row = await self.db.fetchone(
            "SELECT count FROM guard_warns WHERE bot_key = ? AND chat_id = ? AND user_id = ?",
            (self.bot_key, chat_id, user_id),
        )
        return row[0] if row else 0

    # ---- gban (berlaku di semua grup yang dijaga)
    async def gban(self, user_id: int, reason: str, by: int) -> None:
        await self.db.execute(
            "INSERT OR REPLACE INTO guard_gbans (user_id, reason, banned_by, banned_at) VALUES (?, ?, ?, ?)",
            (user_id, reason, by, int(time.time())),
        )

    async def ungban(self, user_id: int) -> bool:
        return await self.db.execute("DELETE FROM guard_gbans WHERE user_id = ?", (user_id,)) > 0

    async def is_gbanned(self, user_id: int) -> str | None:
        row = await self.db.fetchone("SELECT reason FROM guard_gbans WHERE user_id = ?", (user_id,))
        return None if row is None else (row[0] or "tanpa alasan")
