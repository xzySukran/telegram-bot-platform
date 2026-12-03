# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Panel dan perintah owner. Hanya di chat pribadi dengan bot mana pun."""

from __future__ import annotations

import asyncio
import io
import logging
from pathlib import Path

from hydrogram import Client, filters
from hydrogram.handlers import CallbackQueryHandler, MessageHandler
from hydrogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from .. import config, envfile, report
from ..context import Platform
from ..plan import Plan

log = logging.getLogger(__name__)

MAX_TEXT = 3900


def _usage(text: str) -> str:
    return f"Cara pakai: {text}"


def register(app: Client, platform: Platform, bot_key: str) -> None:
    def _is_owner(_, __, message: Message) -> bool:
        return bool(message.from_user) and platform.is_owner(message.from_user.id)

    def _is_admin(_, __, message: Message) -> bool:
        return bool(message.from_user) and platform.is_admin(message.from_user.id)

    owner_only = filters.private & filters.create(_is_owner)
    admin_only = filters.private & filters.create(_is_admin)

    # ------------------------------------------------------------ /bots
    def _panel_keyboard() -> InlineKeyboardMarkup:
        locked = platform.plan.plan is Plan.FREE
        rows = []
        for category, title in config.CATEGORIES.items():
            label = f"\U0001F512 Tambah bot {title} (plan berbayar)" if locked else f"➕ Tambah bot {title}"
            rows.append([InlineKeyboardButton(label, callback_data=f"addbot:{category}")])
        return InlineKeyboardMarkup(rows)

    async def bots(_: Client, message: Message) -> None:
        text = report.bots_panel(platform.plan, platform.activation, list(platform.statuses.values()))
        await message.reply_text(text, reply_markup=_panel_keyboard())

    async def add_bot(_: Client, query: CallbackQuery) -> None:
        if not platform.is_owner(query.from_user.id if query.from_user else None):
            await query.answer("Hanya owner yang bisa menambah bot.", show_alert=True)
            return
        if platform.plan.plan is Plan.FREE:
            await query.answer("Plan gratis hanya bisa 1 bot per kategori.", show_alert=True)
        else:
            await query.answer("Tambah bot untuk plan berbayar belum tersedia di versi ini.", show_alert=True)

    # ------------------------------------------------------------ /setvar
    async def setvar(_: Client, message: Message) -> None:
        parts = (message.text or "").split(maxsplit=2)
        if len(parts) < 3:
            await message.reply_text(_usage("/setvar NAMA nilai"))
            return
        name, value = parts[1].upper(), parts[2].strip()
        await _save_var(message, name, value)

    async def unsetvar(_: Client, message: Message) -> None:
        parts = (message.text or "").split()
        if len(parts) != 2:
            await message.reply_text(_usage("/unsetvar NAMA"))
            return
        await _save_var(message, parts[1].upper(), "")

    async def _save_var(message: Message, name: str, value: str) -> None:
        spec = config.spec_for(name)
        if spec is None:
            await message.reply_text(f"{name} bukan Config Var yang dikenal.")
            return
        if name != spec.name and platform.plan.plan is Plan.FREE:
            await message.reply_text(
                f"{name} adalah variabel bot tambahan. Plan gratis hanya bisa 1 bot per kategori."
            )
            return
        if spec.secret:
            # Pesan berisi token/session jangan dibiarkan di riwayat chat.
            try:
                await message.delete()
            except Exception:
                log.warning("tidak bisa menghapus pesan /setvar berisi nilai rahasia")
        if value:
            try:
                value = spec.validate(value)
            except config.ConfigError as exc:
                await message.reply_text(f"{name} tidak disimpan: {exc}")
                return
        try:
            envfile.set_var(platform.env_path, name, value)
        except (OSError, ValueError) as exc:
            await message.reply_text(f"Gagal menyimpan {name}: {exc}")
            return
        if spec.secret and value:
            platform.redact.update(platform.redact.secrets + [value])
        shown = "(disembunyikan)" if spec.secret else (value or "(kosong)")
        await platform.db.log_activity(bot_key, "setvar", name)
        await message.reply_text(f"{name} disimpan: {shown}.\nKirim /restart agar berlaku.")

    # ------------------------------------------------------------ /logs
    async def logs(client: Client, message: Message) -> None:
        text = platform.redact.redact("\n".join(platform.ring.tail(50))) or "(log kosong)"
        if len(text) <= MAX_TEXT:
            await message.reply_text(text)
            return
        doc = io.BytesIO(text.encode("utf-8"))
        doc.name = "logs.txt"
        await client.send_document(message.chat.id, doc, caption="50 baris log terakhir")

    # ------------------------------------------------------------ /sudo
    async def sudo(_: Client, message: Message) -> None:
        parts = (message.text or "").split()
        if len(parts) == 1:
            ids = sorted(platform.sudo_ids)
            await message.reply_text("Sudo: " + (", ".join(map(str, ids)) if ids else "belum ada"))
            return
        if len(parts) != 3 or parts[1] not in {"add", "del"} or not parts[2].isdigit():
            await message.reply_text(_usage("/sudo add <user_id> atau /sudo del <user_id>"))
            return
        user_id = int(parts[2])
        if parts[1] == "add":
            await platform.db.add_sudo(user_id)
            await platform.load_sudo()
            await message.reply_text(f"{user_id} ditambahkan sebagai sudo.")
        else:
            removed = await platform.db.remove_sudo(user_id)
            await platform.load_sudo()
            note = ""
            if user_id in platform.sudo_ids:
                note = " Masih aktif karena tercantum di SUDO_USERS; hapus dengan /setvar."
            await message.reply_text(
                (f"{user_id} dihapus dari sudo." if removed else f"{user_id} tidak ada di daftar sudo.") + note
            )

    # ------------------------------------------------------------ /broadcast
    async def broadcast(_: Client, message: Message) -> None:
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) < 2:
            await message.reply_text(_usage("/broadcast pesan"))
            return
        text = parts[1]
        sent = failed = 0
        for key, client in platform.clients.items():
            for chat_id in await platform.db.chats_of(key):
                try:
                    await client.send_message(chat_id, text)
                    sent += 1
                except Exception:
                    failed += 1
                    await platform.db.forget_chat(key, chat_id)
                await asyncio.sleep(0.1)
        await message.reply_text(f"Broadcast selesai: {sent} terkirim, {failed} gagal.")

    # ------------------------------------------------------------ /restart, /update
    async def restart(_: Client, message: Message) -> None:
        await message.reply_text("Restart...")
        await platform.db.log_activity(bot_key, "restart")
        platform.request_restart()

    async def update(_: Client, message: Message) -> None:
        if not Path(".git").exists():
            # Di Docker kode ada di dalam image. Server dari tombol deploy punya
            # layanan update yang memantau file ini, lalu git checkout rilis
            # terbaru dan membangun ulang container.
            flag = platform.data_dir / "update-request"
            try:
                flag.write_text(str(message.from_user.id if message.from_user else ""), encoding="utf-8")
            except OSError as exc:
                await message.reply_text(f"Gagal meminta update: {exc}")
                return
            await message.reply_text(
                "Permintaan update dikirim ke server. Jika server dipasang lewat tombol Deploy to Oracle Cloud, "
                "rilis terbaru dipasang dalam beberapa menit dan bot menyala ulang sendiri.\n"
                "Jika dipasang manual, jalankan di server: git pull && docker compose up -d --build"
            )
            await platform.db.log_activity(bot_key, "update_request")
            return
        proc = await asyncio.create_subprocess_exec(
            "git", "pull", "--ff-only",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await proc.communicate()
        output = platform.redact.redact(out.decode(errors="replace").strip())[-MAX_TEXT:]
        if proc.returncode != 0:
            await message.reply_text(f"git pull gagal:\n{output}")
            return
        if "Already up to date" in output:
            await message.reply_text("Sudah versi terbaru.")
            return
        await message.reply_text(
            f"Kode diperbarui:\n{output}\n\nRestart sekarang. Jika requirements.txt berubah, "
            "jalankan juga docker compose up -d --build di server."
        )
        platform.request_restart()

    app.add_handler(MessageHandler(bots, filters.command("bots") & admin_only))
    app.add_handler(MessageHandler(logs, filters.command("logs") & admin_only))
    app.add_handler(MessageHandler(setvar, filters.command("setvar") & owner_only))
    app.add_handler(MessageHandler(unsetvar, filters.command("unsetvar") & owner_only))
    app.add_handler(MessageHandler(sudo, filters.command("sudo") & owner_only))
    app.add_handler(MessageHandler(broadcast, filters.command("broadcast") & owner_only))
    app.add_handler(MessageHandler(restart, filters.command("restart") & owner_only))
    app.add_handler(MessageHandler(update, filters.command("update") & owner_only))
    app.add_handler(CallbackQueryHandler(add_bot, filters.regex(r"^addbot:")))
