# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Bentuk teks file .env (dan .env.example) dari daftar Config Vars."""

from __future__ import annotations

import textwrap
from typing import Mapping

from . import config
from .envfile import _quote

SECTIONS: list[tuple[str, list[str]]] = [
    ("WAJIB UNTUK SEMUA", ["API_ID", "API_HASH", "OWNER_ID", "BOTLOG_CHATID"]),
    ("OPSIONAL", ["SUDO_USERS"]),
    ("BOT GUARD (kosongkan jika tidak dipakai)", ["GUARD_BOT_TOKEN"]),
    ("BOT STIKER (kosongkan jika tidak dipakai)", ["STICKER_BOT_TOKEN"]),
    ("BOT MUSIC (isi token dan session, atau kosongkan keduanya)",
     ["MUSIC_BOT_TOKEN", "STRING_SESSION", "YT_PROXY"]),
    ("BOT FILE STORE (isi token dan channel, atau kosongkan keduanya)",
     ["FILESTORE_BOT_TOKEN", "FILESTORE_CHANNEL_ID", "FILESTORE_FORCE_SUB",
      "FILESTORE_AUTO_DELETE", "FILESTORE_PUBLIC_UPLOAD"]),
    ("PLAN BERBAYAR HEROKU (belum dipakai di plan gratis)",
     ["DATABASE_URL", "HEROKU_API_KEY", "HEROKU_APP_NAME"]),
]

HEADER = """\
# Config Vars platform bot Telegram.
# Bot menyala jika SEMUA variabel wajibnya terisi. Kosongkan bagian bot yang
# tidak ingin dipakai. Plan gratis: maksimal 1 bot per kategori.
# JANGAN commit file .env ke GitHub.
"""


def _comment(spec: config.VarSpec) -> str:
    tag = "WAJIB" if spec.required else "opsional"
    if spec.category != config.COMMON and spec.required:
        tag = f"wajib untuk {config.CATEGORIES[spec.category]}"
    text = f"[{tag}] {spec.description}."
    if spec.example and not spec.secret:
        text += f" Contoh: {spec.example}"
    return "\n".join("# " + line for line in textwrap.wrap(text, 76))


def render(values: Mapping[str, str] | None = None) -> str:
    values = values or {}
    covered = {name for _, names in SECTIONS for name in names}
    missing = [v.name for v in config.VARS if v.name not in covered]
    if missing:  # dijaga oleh tes agar daftar selalu lengkap
        raise RuntimeError(f"variabel belum masuk SECTIONS: {missing}")

    parts = [HEADER]
    for title, names in SECTIONS:
        parts.append(f"# ===== {title} =====")
        for name in names:
            spec = config.VARS_BY_NAME[name]
            value = values.get(name, spec.default)
            parts.append(_comment(spec))
            parts.append(f"{name}={_quote(value)}")
        parts.append("")

    extras = [k for k in values if k not in covered]
    if extras:
        parts.append("# ===== LAINNYA (dipertahankan dari .env lama) =====")
        parts.extend(f"{k}={_quote(values[k])}" for k in extras)
        parts.append("")
    return "\n".join(parts)
