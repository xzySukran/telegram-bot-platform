# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Perintah Bot File Store (Tahap 3).

Owner/sudo mengirim file ke chat pribadi bot -> bot menyalin file ke channel
gudang -> membalas link t.me/<bot>?start=<kode>. Siapa pun yang membuka link
dan menekan Start menerima salinan file tersebut.
"""

from __future__ import annotations

import logging
import time
from urllib.parse import quote

from hydrogram import Client, filters
from hydrogram.handlers import CallbackQueryHandler, MessageHandler
from hydrogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ...activation import BotSpec
from ...context import Platform
from . import autodelete, forcesub
from .codes import FileStore, extract_code

log = logging.getLogger(__name__)

BATCH_LIMIT = 100
BATCH_TIMEOUT = 1800

HELP_USER = "Aku Bot File Store. Buka link file yang dibagikan kepadamu untuk menerima filenya."
HELP_UPLOADER = """\
Aku Bot File Store. Cara pakai:

- Kirim foto, video, dokumen, audio, voice, atau GIF ke sini -> aku balas dengan link.
- /batch lalu kirim beberapa file, akhiri dengan /done -> satu link untuk semua file. /cancel untuk batal.
- /revoke <kode atau link> - matikan link.
- /stats - jumlah file dan pengambilan.
- /id - lihat ID chat."""


def register(app: Client, platform: Platform, spec: BotSpec) -> None:
    store = FileStore(platform.db, spec.key)
    channel_id = int(spec.values["FILESTORE_CHANNEL_ID"])
    force_sub = spec.values.get("FILESTORE_FORCE_SUB", "")
    auto_delete_min = int(spec.values.get("FILESTORE_AUTO_DELETE") or 0)
    public_upload = spec.values.get("FILESTORE_PUBLIC_UPLOAD", "false") == "true"
    code_length = int(platform.settings["filestore"].get("code_length", 12))
    batches: dict[int, tuple[float, list[int]]] = {}
    me_username = {"value": ""}

    async def on_started() -> None:
        await store.setup()
        me = await app.get_me()
        me_username["value"] = me.username or ""
        try:
            await app.get_chat(channel_id)
        except Exception as exc:
            raise RuntimeError(
                "bot File Store tidak bisa membuka FILESTORE_CHANNEL_ID; jadikan bot admin channel gudang"
            ) from exc
        platform.spawn(autodelete.loop(app, store))

    platform.on_started(spec.key, on_started)

    def can_upload(user_id: int | None) -> bool:
        return user_id is not None and (public_upload or platform.is_admin(user_id))

    def link_for(code: str) -> str:
        return f"https://t.me/{me_username['value']}?start={code}"

    def share_markup(link: str) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            [[InlineKeyboardButton("Bagikan", url=f"https://t.me/share/url?url={quote(link, safe='')}")]]
        )

    async def save_to_channel(message: Message) -> int:
        copied = await message.copy(channel_id)
        return copied.id

    async def reply_link(message: Message, code: str, count: int) -> None:
        link = link_for(code)
        what = "File" if count == 1 else f"{count} file"
        await message.reply_text(
            f"{what} tersimpan.\nLink: {link}\nKode: {code}", quote=True,
            reply_markup=share_markup(link), disable_web_page_preview=True,
        )
        await platform.db.log_activity(spec.key, "filestore_link", f"{code} ({count} file)")

    # ------------------------------------------------------------ simpan file
    async def incoming_file(_: Client, message: Message) -> None:
        user_id = message.from_user.id if message.from_user else None
        if not can_upload(user_id):
            await message.reply_text("Hanya owner yang bisa membuat link di bot ini.", quote=True)
            return
        try:
            saved_id = await save_to_channel(message)
        except Exception as exc:
            log.warning("gagal menyalin ke channel gudang: %s", exc)
            await message.reply_text("Gagal menyimpan: bot belum admin di channel gudang.", quote=True)
            return

        batch = batches.get(user_id)
        if batch and time.monotonic() - batch[0] <= BATCH_TIMEOUT:
            ids = batch[1]
            if len(ids) >= BATCH_LIMIT:
                await message.reply_text(f"Batch penuh ({BATCH_LIMIT} file). Kirim /done.", quote=True)
                return
            ids.append(saved_id)
            batches[user_id] = (time.monotonic(), ids)
            await message.reply_text(f"Masuk batch ({len(ids)} file). Kirim /done jika selesai.", quote=True)
            return
        batches.pop(user_id, None)
        code = await store.create(channel_id, [saved_id], user_id, code_length)
        await reply_link(message, code, 1)

    async def batch_start(_: Client, message: Message) -> None:
        user_id = message.from_user.id if message.from_user else None
        if not can_upload(user_id):
            return
        batches[user_id] = (time.monotonic(), [])
        await message.reply_text("Mode batch aktif. Kirim file-file, lalu /done. /cancel untuk batal.")

    async def batch_done(_: Client, message: Message) -> None:
        user_id = message.from_user.id if message.from_user else None
        batch = batches.pop(user_id, None)
        if not batch or not batch[1]:
            await message.reply_text("Tidak ada batch yang berjalan atau batch masih kosong.")
            return
        code = await store.create(channel_id, batch[1], user_id, code_length)
        await reply_link(message, code, len(batch[1]))

    async def batch_cancel(_: Client, message: Message) -> None:
        user_id = message.from_user.id if message.from_user else None
        if batches.pop(user_id, None):
            await message.reply_text("Batch dibatalkan. File yang sudah masuk tetap ada di channel gudang.")
        else:
            await message.reply_text("Tidak ada batch yang berjalan.")

    # ------------------------------------------------------------ ambil file
    async def deliver(client: Client, chat_id: int, user_id: int, code: str) -> str:
        """Kirim file ke pengguna. Kembalikan status: sent, invalid, join."""
        link = await store.get(code)
        if link is None or link.revoked:
            return "invalid"
        if force_sub and not platform.is_admin(user_id) and not await forcesub.is_member(client, force_sub, user_id):
            return "join"
        sent_ids: list[int] = []
        for mid in link.message_ids:
            try:
                copied = await client.copy_message(chat_id, link.channel_id, mid)
                sent_ids.append(copied.id)
            except Exception as exc:
                log.warning("file %s/%s gagal dikirim: %s", link.channel_id, mid, exc)
        if not sent_ids:
            return "invalid"
        await store.count_hit(code)
        if auto_delete_min > 0:
            note = await client.send_message(
                chat_id,
                f"File di atas akan dihapus otomatis dalam {auto_delete_min} menit. "
                "Simpan atau teruskan ke Saved Messages sekarang.",
            )
            await store.schedule_delete(chat_id, sent_ids + [note.id], int(time.time()) + auto_delete_min * 60)
        return "sent"

    async def join_prompt(client: Client, message: Message, code: str) -> None:
        url = await forcesub.invite_link(client, force_sub)
        rows = []
        if url:
            rows.append([InlineKeyboardButton("Gabung channel", url=url)])
        rows.append([InlineKeyboardButton("Coba lagi", callback_data=f"fs:retry:{code}")])
        await message.reply_text(
            "Gabung ke channel dulu untuk menerima file ini, lalu tekan Coba lagi.",
            reply_markup=InlineKeyboardMarkup(rows),
        )

    async def start(client: Client, message: Message) -> None:
        parts = (message.text or "").split(maxsplit=1)
        user_id = message.from_user.id if message.from_user else None
        if len(parts) < 2:
            await message.reply_text(HELP_UPLOADER if can_upload(user_id) else HELP_USER)
            return
        code = extract_code(parts[1])
        result = await deliver(client, message.chat.id, user_id, code) if code else "invalid"
        if result == "invalid":
            await message.reply_text("Link tidak berlaku.")
        elif result == "join":
            await join_prompt(client, message, code)

    async def retry(client: Client, query: CallbackQuery) -> None:
        code = query.data.split(":", 2)[2]
        result = await deliver(client, query.message.chat.id, query.from_user.id, code)
        if result == "join":
            await query.answer("Kamu belum bergabung ke channel.", show_alert=True)
            return
        await query.answer("Link tidak berlaku." if result == "invalid" else "Terkirim.")
        if result == "sent":
            try:
                await query.message.delete()
            except Exception:
                pass

    # ------------------------------------------------------------ owner
    async def revoke(_: Client, message: Message) -> None:
        parts = (message.text or "").split(maxsplit=1)
        code = extract_code(parts[1]) if len(parts) == 2 else None
        if not code:
            await message.reply_text("Cara pakai: /revoke <kode atau link>")
            return
        if await store.revoke(code):
            await message.reply_text(f"Link {code} dimatikan. File di channel gudang tetap ada.")
            await platform.db.log_activity(spec.key, "filestore_revoke", code)
        else:
            await message.reply_text("Kode tidak ditemukan atau sudah dimatikan.")

    async def stats(_: Client, message: Message) -> None:
        s = await store.stats()
        lines = [
            f"Link: {s['links']} (dimatikan: {s['revoked']})",
            f"File: {s['files']}",
            f"Total pengambilan: {s['hits']}",
        ]
        if s["top"]:
            lines.append("Paling sering diambil:")
            lines += [f"  {code}: {hits}x" for code, hits in s["top"]]
        await message.reply_text("\n".join(lines))

    def _admin(_, __, message: Message) -> bool:
        return bool(message.from_user) and platform.is_admin(message.from_user.id)

    admin_private = filters.private & filters.create(_admin)
    file_filter = (
        filters.photo | filters.video | filters.document | filters.audio | filters.voice
        | filters.animation | filters.video_note | filters.sticker
    )

    app.add_handler(MessageHandler(start, filters.command(["start", "help"]) & filters.private))
    app.add_handler(MessageHandler(batch_start, filters.command("batch") & filters.private))
    app.add_handler(MessageHandler(batch_done, filters.command("done") & filters.private))
    app.add_handler(MessageHandler(batch_cancel, filters.command("cancel") & filters.private))
    app.add_handler(MessageHandler(revoke, filters.command("revoke") & admin_private))
    app.add_handler(MessageHandler(stats, filters.command("stats") & admin_private))
    app.add_handler(MessageHandler(incoming_file, file_filter & filters.private))
    app.add_handler(CallbackQueryHandler(retry, filters.regex(r"^fs:retry:")))
