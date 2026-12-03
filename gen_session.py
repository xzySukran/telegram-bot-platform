#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Buat STRING_SESSION untuk akun asisten Bot Music.

Jalankan di KOMPUTER SENDIRI, bukan di server dan bukan lewat bot/situs orang lain:

    pip install hydrogram
    python gen_session.py

Login dengan akun Telegram KEDUA (bukan akun pribadi). String session memberi
akses penuh ke akun itu: jangan dibagikan ke siapa pun.
"""

from __future__ import annotations

import asyncio
import getpass

WARNING = """\
PERINGATAN
- Pakai akun Telegram kedua khusus asisten, bukan akun pribadimu.
- String session = akses penuh ke akun itu. Jangan kirim ke siapa pun.
- Jika bocor: buka Settings > Devices di akun asisten, lalu putuskan sesi itu.
"""


async def main() -> None:
    from hydrogram import Client

    print(WARNING)
    api_id = int(input("API_ID: ").strip())
    api_hash = getpass.getpass("API_HASH (tidak ditampilkan): ").strip()

    async with Client("asisten", api_id=api_id, api_hash=api_hash, in_memory=True) as app:
        me = await app.get_me()
        session = await app.export_session_string()
        print(f"\nLogin sebagai {me.first_name} (ID {me.id}).")
        print("\nSalin baris di bawah ke STRING_SESSION:\n")
        print(session)
        print("\nSetelah disalin, bersihkan layar terminal ini.")


if __name__ == "__main__":
    asyncio.run(main())
