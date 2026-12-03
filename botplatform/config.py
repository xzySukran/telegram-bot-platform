# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Daftar Config Vars, validasinya, dan pembacaan dari environment.

Satu sumber kebenaran untuk: wizard setup, .env.example, /setvar, dan launcher.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Mapping

COMMON = "common"

# Kategori bot dan nama tampilannya.
CATEGORIES: dict[str, str] = {
    "guard": "Guard",
    "sticker": "Stiker",
    "music": "Music",
    "filestore": "File Store",
}

TOKEN_RE = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,}$")
API_HASH_RE = re.compile(r"^[0-9a-fA-F]{32}$")


class ConfigError(ValueError):
    """Nilai Config Var tidak valid."""


# ---------------------------------------------------------------- validator


def _positive_int(value: str) -> str:
    if not value.isdigit() or int(value) <= 0:
        raise ConfigError("harus angka positif")
    return value


def _api_hash(value: str) -> str:
    if not API_HASH_RE.match(value):
        raise ConfigError("harus 32 karakter heksadesimal dari my.telegram.org")
    return value


def _token(value: str) -> str:
    if not TOKEN_RE.match(value):
        raise ConfigError("format token tidak dikenali; salin ulang dari @BotFather")
    return value


def _chat_id(value: str) -> str:
    if not re.fullmatch(r"-\d+", value):
        raise ConfigError("harus ID grup/channel negatif, contoh -1001234567890")
    return value


def _channel_id(value: str) -> str:
    if not re.fullmatch(r"-100\d+", value):
        raise ConfigError("harus ID channel yang diawali -100")
    return value


def _session(value: str) -> str:
    if len(value) < 100 or " " in value:
        raise ConfigError("string session terlalu pendek atau berisi spasi; buat ulang dengan gen_session.py")
    return value


def _id_list(value: str) -> str:
    parts = value.split()
    if not all(p.isdigit() for p in parts):
        raise ConfigError("isi dengan user ID angka, dipisah spasi")
    return " ".join(parts)


def _non_negative_int(value: str) -> str:
    if not value.isdigit():
        raise ConfigError("harus angka 0 atau lebih")
    return value


def _bool(value: str) -> str:
    v = value.strip().lower()
    if v not in {"true", "false"}:
        raise ConfigError("isi true atau false")
    return v


def _channel_ref(value: str) -> str:
    if not (re.fullmatch(r"@[A-Za-z0-9_]{4,}", value) or re.fullmatch(r"-100\d+", value)):
        raise ConfigError("isi @username channel atau ID channel -100...")
    return value


def _proxy(value: str) -> str:
    if not re.match(r"^(https?|socks5h?)://", value):
        raise ConfigError("harus diawali http://, https://, socks5:// atau socks5h://")
    return value


def _any(value: str) -> str:
    return value


# ---------------------------------------------------------------- spesifikasi


@dataclass(frozen=True)
class VarSpec:
    name: str
    category: str  # COMMON atau salah satu kunci CATEGORIES
    required: bool  # wajib untuk kategorinya (COMMON: wajib selalu)
    secret: bool
    description: str
    example: str
    validator: Callable[[str], str] = field(default=_any, repr=False)
    default: str = ""
    numbered: bool = False  # ikut digandakan untuk bot ke-2, ke-3 (plan berbayar)

    def validate(self, value: str) -> str:
        return self.validator(value.strip())


VARS: list[VarSpec] = [
    # ---- umum
    VarSpec("API_ID", COMMON, True, False,
            "Buka my.telegram.org, login dengan nomor owner, pilih API development tools, salin App api_id",
            "1234567", _positive_int),
    VarSpec("API_HASH", COMMON, True, True,
            "Dari halaman yang sama, salin App api_hash",
            "0123456789abcdef0123456789abcdef", _api_hash),
    VarSpec("OWNER_ID", COMMON, True, False,
            "User ID Telegram owner (angka). Kirim /id ke bot mana pun dari platform ini",
            "123456789", _positive_int),
    VarSpec("BOTLOG_CHATID", COMMON, True, False,
            "Buat grup Telegram PRIVAT, masukkan semua bot yang akan diaktifkan sebagai admin, "
            "ketik /id di grup itu, masukkan ID grupnya",
            "-1001473548000", _chat_id),
    VarSpec("SUDO_USERS", COMMON, False, False,
            "User ID admin bantu, dipisah spasi", "11111111 22222222", _id_list),
    VarSpec("DATABASE_URL", COMMON, False, True,
            "Kosongkan untuk SQLite di server (plan gratis)", "", _any),
    VarSpec("HEROKU_API_KEY", COMMON, False, True,
            "Hanya untuk plan berbayar di Heroku", "", _any),
    VarSpec("HEROKU_APP_NAME", COMMON, False, False,
            "Hanya untuk plan berbayar di Heroku", "", _any),
    # ---- guard
    VarSpec("GUARD_BOT_TOKEN", "guard", True, True,
            "Chat @BotFather, kirim /newbot, salin token", "7000000000:AAH...", _token, numbered=True),
    # ---- stiker
    VarSpec("STICKER_BOT_TOKEN", "sticker", True, True,
            "Buat bot baru di @BotFather, salin token", "7000000001:AAF...", _token, numbered=True),
    # ---- music
    VarSpec("MUSIC_BOT_TOKEN", "music", True, True,
            "Buat bot baru di @BotFather, salin token", "7000000002:AAE...", _token, numbered=True),
    VarSpec("STRING_SESSION", "music", True, True,
            "String session akun asisten (akun Telegram kedua, bukan akun pribadi). "
            "Buat dengan python gen_session.py di komputer sendiri", "BQA...", _session, numbered=True),
    VarSpec("YT_PROXY", "music", False, True,
            "Proxy khusus untuk permintaan ke YouTube jika IP server diblokir",
            "socks5://user:pass@host:1080", _proxy),
    # ---- file store
    VarSpec("FILESTORE_BOT_TOKEN", "filestore", True, True,
            "Buat bot baru di @BotFather, salin token", "7000000003:AAG...", _token, numbered=True),
    VarSpec("FILESTORE_CHANNEL_ID", "filestore", True, False,
            "Buat channel PRIVAT sebagai gudang file, jadikan bot File Store admin, kirim /id di channel itu",
            "-1009876543000", _channel_id, numbered=True),
    VarSpec("FILESTORE_FORCE_SUB", "filestore", False, False,
            "Channel yang wajib diikuti sebelum bisa mengambil file", "@channelku", _channel_ref),
    VarSpec("FILESTORE_AUTO_DELETE", "filestore", False, False,
            "Menit sampai file yang dikirim ke pengguna dihapus; 0 = tidak dihapus", "30",
            _non_negative_int, default="0"),
    VarSpec("FILESTORE_PUBLIC_UPLOAD", "filestore", False, False,
            "false = hanya owner/sudo yang bisa membuat link; true = semua orang", "false",
            _bool, default="false"),
]

VARS_BY_NAME: dict[str, VarSpec] = {v.name: v for v in VARS}


def spec_for(name: str) -> VarSpec | None:
    """Cari spesifikasi, termasuk nama bernomor seperti GUARD_BOT_TOKEN_2."""
    if name in VARS_BY_NAME:
        return VARS_BY_NAME[name]
    m = re.fullmatch(r"(.+)_(\d+)", name)
    if m and int(m.group(2)) >= 2:
        base = VARS_BY_NAME.get(m.group(1))
        if base and base.numbered:
            return base
    return None


def common_vars(required_only: bool = False) -> list[VarSpec]:
    return [v for v in VARS if v.category == COMMON and (v.required or not required_only)]


def category_vars(category: str) -> list[VarSpec]:
    return [v for v in VARS if v.category == category]


def required_vars(category: str) -> list[VarSpec]:
    return [v for v in VARS if v.category == category and v.required]


def suffixed(name: str, index: int) -> str:
    """Nama variabel untuk bot ke-index. Bot pertama tanpa akhiran."""
    return name if index == 1 else f"{name}_{index}"


def get(env: Mapping[str, str], name: str) -> str:
    """Ambil nilai yang sudah di-strip; kosong jika tidak ada."""
    return (env.get(name) or "").strip()


def secret_values(env: Mapping[str, str]) -> list[str]:
    """Semua nilai rahasia yang sedang terisi, untuk disensor dari log."""
    out: list[str] = []
    for key, value in env.items():
        spec = spec_for(key)
        value = (value or "").strip()
        if spec and spec.secret and len(value) >= 6:
            out.append(value)
    return out
