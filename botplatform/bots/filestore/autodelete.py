# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Hapus file dari chat pengguna setelah FILESTORE_AUTO_DELETE menit.

Jadwal disimpan di database, jadi tetap berjalan setelah restart.
"""

from __future__ import annotations

import asyncio
import logging
import time

from .codes import FileStore

log = logging.getLogger(__name__)

CHECK_EVERY_SECONDS = 30


async def run_once(client, store: FileStore, now: int | None = None) -> int:
    due = await store.due_deletes(now if now is not None else int(time.time()))
    deleted = 0
    for chat_id, ids in due.items():
        try:
            await client.delete_messages(chat_id, ids)
            deleted += len(ids)
        except Exception as exc:  # pesan sudah dihapus pengguna, chat diblokir, dll.
            log.info("auto-delete di %s gagal: %s", chat_id, exc)
        await store.forget_deletes(chat_id, ids)
    return deleted


async def loop(client, store: FileStore) -> None:
    while True:
        await asyncio.sleep(CHECK_EVERY_SECONDS)
        try:
            await run_once(client, store)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("auto-delete gagal")
