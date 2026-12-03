# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Perintah dan penjagaan Bot Guard (Tahap 4).

Syarat di setiap grup: bot menjadi admin dengan izin hapus pesan dan batasi
anggota. Agar bot bisa membaca semua pesan (anti-flood, anti-link), matikan
privacy mode di @BotFather: /setprivacy -> Disable.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime, timedelta

from hydrogram import Client, filters
from hydrogram.handlers import CallbackQueryHandler, MessageHandler
from hydrogram.types import CallbackQuery, ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ...activation import BotSpec
from ...context import Platform
from ...utils import human_duration, parse_duration
from .antiflood import FloodTracker
from .captcha import CaptchaBook, Pending
from .rules import TOGGLES, GroupSettings, GuardStore, blacklist_hit, contains_link

log = logging.getLogger(__name__)

ADMIN_STATUSES = {"owner", "administrator", "creator"}
ADMIN_CACHE_SECONDS = 300
NOTICE_SECONDS = 15
CHECK_GROUP = 2

HELP = """\
Aku Bot Guard. Jadikan aku admin grup (hapus pesan + batasi anggota) dan matikan privacy mode di @BotFather.

Untuk admin grup:
/settings - nyalakan/matikan captcha, anti-flood, anti-link, anti-forward
/warn [alasan] - reply pesan; mencapai batas -> ban
/unwarn - reply pesan
/mute [durasi] - reply pesan, contoh /mute 30m
/unmute, /ban, /unban, /kick - reply pesan atau sebut ID/@username
/blacklist add <kata> | del <kata> | (kosong = lihat daftar)

Untuk owner/sudo:
/gban <ID atau reply> [alasan] - ban di semua grup yang dijaga
/ungban <ID>"""


def _status(member) -> str:
    status = getattr(member, "status", "")
    return str(getattr(status, "value", status)).lower()


def _entity_types(message: Message) -> list[str]:
    entities = (message.entities or []) + (message.caption_entities or [])
    return [getattr(e.type, "name", str(e.type)).lower() for e in entities]


def _mention(user) -> str:
    name = (getattr(user, "first_name", "") or "pengguna").replace("[", "").replace("]", "")
    return f"[{name}](tg://user?id={user.id})"


def register(app: Client, platform: Platform, spec: BotSpec) -> None:
    store = GuardStore(platform.db, spec.key, GroupSettings.from_defaults(platform.settings["guard"]))
    flood = FloodTracker()
    captchas = CaptchaBook()
    admin_cache: dict[tuple[int, int], tuple[bool, float]] = {}

    async def on_started() -> None:
        await store.setup()

    async def on_stop() -> None:
        captchas.cancel_all()

    platform.on_started(spec.key, on_started)
    platform.on_shutdown(on_stop)

    # ------------------------------------------------------------ bantuan
    async def is_admin(client: Client, chat_id: int, user_id: int) -> bool:
        if platform.is_admin(user_id):
            return True
        cached = admin_cache.get((chat_id, user_id))
        if cached and time.monotonic() - cached[1] < ADMIN_CACHE_SECONDS:
            return cached[0]
        try:
            member = await client.get_chat_member(chat_id, user_id)
            value = _status(member) in ADMIN_STATUSES
        except Exception:
            value = False
        admin_cache[(chat_id, user_id)] = (value, time.monotonic())
        return value

    async def sender_is_admin(client: Client, message: Message) -> bool:
        if message.sender_chat and message.sender_chat.id == message.chat.id:
            return True  # admin anonim
        return bool(message.from_user) and await is_admin(client, message.chat.id, message.from_user.id)

    async def notice(client: Client, chat_id: int, text: str) -> None:
        try:
            sent = await client.send_message(chat_id, text, disable_web_page_preview=True)
        except Exception:
            return

        async def later() -> None:
            await asyncio.sleep(NOTICE_SECONDS)
            try:
                await sent.delete()
            except Exception:
                pass

        platform.spawn(later())

    async def log_action(text: str) -> None:
        await platform.db.log_activity(spec.key, "guard", text)
        try:
            await app.send_message(platform.log_chat, f"[Guard] {text}", disable_web_page_preview=True)
        except Exception:
            log.warning("gagal mengirim log Guard ke grup log")

    def until(seconds: int | None):
        return datetime.now(UTC) + timedelta(seconds=seconds) if seconds else None

    async def mute(client: Client, chat_id: int, user_id: int, seconds: int | None) -> None:
        kwargs = {"until_date": until(seconds)} if seconds else {}
        await client.restrict_chat_member(chat_id, user_id, ChatPermissions(), **kwargs)

    async def unmute(client: Client, chat_id: int, user_id: int) -> None:
        chat = await client.get_chat(chat_id)
        await client.restrict_chat_member(chat_id, user_id, chat.permissions)

    async def ban(client: Client, chat_id: int, user_id: int) -> None:
        await client.ban_chat_member(chat_id, user_id)

    async def kick(client: Client, chat_id: int, user_id: int) -> None:
        await client.ban_chat_member(chat_id, user_id)
        await asyncio.sleep(1)
        await client.unban_chat_member(chat_id, user_id)

    async def punish(client: Client, chat_id: int, user_id: int, action: str, seconds: int | None) -> None:
        if action == "ban":
            await ban(client, chat_id, user_id)
        elif action == "kick":
            await kick(client, chat_id, user_id)
        else:
            await mute(client, chat_id, user_id, seconds)

    async def target_user(client: Client, message: Message):
        if message.reply_to_message and message.reply_to_message.from_user:
            return message.reply_to_message.from_user
        parts = (message.text or "").split()
        if len(parts) >= 2:
            ref = parts[1]
            try:
                return await client.get_users(int(ref) if ref.lstrip("-").isdigit() else ref)
            except Exception:
                return None
        return None

    def rest_args(message: Message, skip: int) -> str:
        parts = (message.text or "").split(maxsplit=skip)
        return parts[skip] if len(parts) > skip else ""

    async def no_rights(message: Message, exc: Exception) -> None:
        log.info("aksi Guard gagal di %s: %s", message.chat.id, exc)
        await message.reply_text(
            "Aku belum punya izin. Jadikan aku admin dengan izin hapus pesan dan batasi anggota.", quote=True
        )

    # ------------------------------------------------------------ penjagaan pesan
    async def check(client: Client, message: Message) -> None:
        user = message.from_user
        if user is None or user.is_bot or message.chat is None:
            return
        chat_id = message.chat.id
        reason = await store.is_gbanned(user.id)
        if reason is not None:
            try:
                await message.delete()
                await ban(client, chat_id, user.id)
            except Exception:
                pass
            return
        if await sender_is_admin(client, message):
            return
        s = await store.settings(chat_id)

        if s.antiflood and not flood.hit(chat_id, user.id, s.flood_messages, s.flood_seconds):
            flood.reset(chat_id, user.id)
            try:
                await message.delete()
                await punish(client, chat_id, user.id, s.flood_action, s.flood_duration)
            except Exception as exc:
                log.info("anti-flood gagal: %s", exc)
                return
            what = {"ban": "di-ban", "kick": "dikeluarkan"}.get(
                s.flood_action, f"dibisukan {human_duration(s.flood_duration)}"
            )
            await notice(client, chat_id, f"{_mention(user)} {what} karena flood.")
            await log_action(f"flood: {user.id} di {chat_id} -> {s.flood_action}")
            return

        text = message.text or message.caption or ""
        violation = None
        if s.antilink and contains_link(text, _entity_types(message)):
            violation = "link tidak diizinkan"
        elif s.blacklist and (word := blacklist_hit(text, s.blacklist)):
            violation = f"kata terlarang ({word})"
        elif s.antiforward and not getattr(message, "is_automatic_forward", False):
            source = getattr(message, "forward_from_chat", None)
            source_type = str(getattr(getattr(source, "type", ""), "value", getattr(source, "type", ""))).lower()
            if source is not None and source_type == "channel":
                violation = "forward dari channel tidak diizinkan"
        if violation:
            try:
                await message.delete()
            except Exception as exc:
                log.info("tidak bisa menghapus pesan: %s", exc)
                return
            await notice(client, chat_id, f"{_mention(user)}: pesan dihapus, {violation}.")
            await log_action(f"{violation}: {user.id} di {chat_id}")

    # ------------------------------------------------------------ anggota baru + captcha
    async def new_members(client: Client, message: Message) -> None:
        chat_id = message.chat.id
        s = await store.settings(chat_id)
        for member in message.new_chat_members or []:
            if member.is_bot:
                continue
            reason = await store.is_gbanned(member.id)
            if reason is not None:
                try:
                    await ban(client, chat_id, member.id)
                    await notice(client, chat_id, f"{_mention(member)} di-ban global: {reason}.")
                except Exception as exc:
                    log.info("gban saat join gagal: %s", exc)
                continue
            if not s.captcha:
                continue
            try:
                await mute(client, chat_id, member.id, None)
            except Exception as exc:
                await no_rights(message, exc)
                return
            markup = InlineKeyboardMarkup(
                [[InlineKeyboardButton("Saya bukan robot", callback_data=f"cap:{chat_id}:{member.id}")]]
            )
            sent = await client.send_message(
                chat_id,
                f"Selamat datang {_mention(member)}! Tekan tombol di bawah dalam "
                f"{human_duration(s.captcha_timeout)} agar bisa mengirim pesan.",
                reply_markup=markup,
            )

            async def expired(p: Pending, action: str = s.captcha_action) -> None:
                try:
                    await client.delete_messages(p.chat_id, p.message_id)
                    await (ban if action == "ban" else kick)(client, p.chat_id, p.user_id)
                    await log_action(f"captcha gagal: {p.user_id} di {p.chat_id} -> {action}")
                except Exception as exc:
                    log.info("tindakan captcha gagal: %s", exc)

            captchas.add(chat_id, member.id, sent.id, s.captcha_timeout, expired)

    async def captcha_button(client: Client, query: CallbackQuery) -> None:
        _, chat_id, user_id = query.data.split(":")
        chat_id, user_id = int(chat_id), int(user_id)
        if query.from_user.id != user_id:
            await query.answer("Tombol ini bukan untukmu.", show_alert=True)
            return
        pending = captchas.solve(chat_id, user_id)
        if pending is None:
            await query.answer("Captcha sudah kedaluwarsa.", show_alert=True)
            return
        try:
            await unmute(client, chat_id, user_id)
        except Exception as exc:
            log.info("gagal membuka bisu setelah captcha: %s", exc)
        await query.answer("Terverifikasi. Selamat bergabung!")
        try:
            await client.delete_messages(chat_id, pending.message_id)
        except Exception:
            pass

    # ------------------------------------------------------------ /settings
    def settings_view(s: GroupSettings) -> tuple[str, InlineKeyboardMarkup]:
        lines = ["Pengaturan Guard grup ini:"]
        rows = []
        for key, label in TOGGLES.items():
            on = getattr(s, key)
            lines.append(f"- {label}: {'aktif' if on else 'mati'}")
            rows.append([InlineKeyboardButton(f"{'Matikan' if on else 'Nyalakan'} {label}", callback_data=f"gs:{key}")])
        lines.append(f"- Batas warn: {s.warn_limit}")
        lines.append(f"- Flood: {s.flood_messages} pesan / {s.flood_seconds} detik -> {s.flood_action}")
        lines.append(f"- Kata terlarang: {len(s.blacklist)}")
        return "\n".join(lines), InlineKeyboardMarkup(rows)

    async def settings_cmd(client: Client, message: Message) -> None:
        if not await sender_is_admin(client, message):
            return
        text, markup = settings_view(await store.settings(message.chat.id))
        await message.reply_text(text, reply_markup=markup)

    async def settings_toggle(client: Client, query: CallbackQuery) -> None:
        chat_id = query.message.chat.id
        if not await is_admin(client, chat_id, query.from_user.id):
            await query.answer("Hanya admin grup.", show_alert=True)
            return
        key = query.data.split(":", 1)[1]
        if key not in TOGGLES:
            await query.answer()
            return
        s = await store.settings(chat_id)
        setattr(s, key, not getattr(s, key))
        await store.save(chat_id, s)
        text, markup = settings_view(s)
        await query.message.edit_text(text, reply_markup=markup)
        await query.answer("Tersimpan.")

    # ------------------------------------------------------------ moderasi
    def moderation(handler):
        async def wrapped(client: Client, message: Message) -> None:
            if not await sender_is_admin(client, message):
                return
            target = await target_user(client, message)
            if target is None:
                await message.reply_text("Reply pesan orangnya, atau sebut ID/@username.", quote=True)
                return
            if await is_admin(client, message.chat.id, target.id):
                await message.reply_text("Tidak bisa dipakai pada admin.", quote=True)
                return
            try:
                await handler(client, message, target)
            except Exception as exc:
                await no_rights(message, exc)
        return wrapped

    async def warn(client: Client, message: Message, target) -> None:
        s = await store.settings(message.chat.id)
        count = await store.add_warn(message.chat.id, target.id)
        reason = rest_args(message, 1) if message.reply_to_message else rest_args(message, 2)
        if count >= s.warn_limit:
            await ban(client, message.chat.id, target.id)
            await store.reset_warns(message.chat.id, target.id)
            await message.reply_text(f"{_mention(target)} mencapai {count} warn dan di-ban.")
            await log_action(f"warn limit: {target.id} di {message.chat.id} di-ban")
        else:
            extra = f" Alasan: {reason}" if reason else ""
            await message.reply_text(f"{_mention(target)} mendapat warn {count}/{s.warn_limit}.{extra}")

    async def unwarn(_: Client, message: Message, target) -> None:
        count = await store.remove_warn(message.chat.id, target.id)
        await message.reply_text(f"Warn {_mention(target)} sekarang {count}.")

    async def mute_cmd(client: Client, message: Message, target) -> None:
        arg = rest_args(message, 1) if message.reply_to_message else rest_args(message, 2)
        seconds = None
        if arg:
            try:
                seconds = parse_duration(arg.split()[0])
            except ValueError:
                await message.reply_text("Durasi tidak dikenali. Contoh: /mute 30m", quote=True)
                return
        await mute(client, message.chat.id, target.id, seconds)
        when = f" selama {human_duration(seconds)}" if seconds else ""
        await message.reply_text(f"{_mention(target)} dibisukan{when}.")

    async def unmute_cmd(client: Client, message: Message, target) -> None:
        await unmute(client, message.chat.id, target.id)
        await message.reply_text(f"{_mention(target)} bisa mengirim pesan lagi.")

    async def ban_cmd(client: Client, message: Message, target) -> None:
        await ban(client, message.chat.id, target.id)
        await message.reply_text(f"{_mention(target)} di-ban.")
        await log_action(f"ban: {target.id} di {message.chat.id}")

    async def unban_cmd(client: Client, message: Message, target) -> None:
        await client.unban_chat_member(message.chat.id, target.id)
        await message.reply_text(f"{_mention(target)} tidak di-ban lagi.")

    async def kick_cmd(client: Client, message: Message, target) -> None:
        await kick(client, message.chat.id, target.id)
        await message.reply_text(f"{_mention(target)} dikeluarkan.")

    async def blacklist_cmd(client: Client, message: Message) -> None:
        if not await sender_is_admin(client, message):
            return
        parts = (message.text or "").split(maxsplit=2)
        s = await store.settings(message.chat.id)
        if len(parts) == 1:
            words = ", ".join(s.blacklist) if s.blacklist else "kosong"
            await message.reply_text(f"Kata terlarang: {words}")
            return
        if len(parts) < 3 or parts[1] not in {"add", "del"}:
            await message.reply_text("Cara pakai: /blacklist add <kata> atau /blacklist del <kata>")
            return
        word = parts[2].strip().lower()
        if parts[1] == "add":
            if word not in s.blacklist:
                s.blacklist.append(word)
            await message.reply_text(f"'{word}' ditambahkan ke kata terlarang.")
        else:
            if word in s.blacklist:
                s.blacklist.remove(word)
            await message.reply_text(f"'{word}' dihapus dari kata terlarang.")
        await store.save(message.chat.id, s)

    # ------------------------------------------------------------ gban
    async def gban_cmd(client: Client, message: Message) -> None:
        if not (message.from_user and platform.is_admin(message.from_user.id)):
            return
        target = await target_user(client, message)
        if target is None:
            await message.reply_text("Cara pakai: /gban <ID atau @username> [alasan], atau reply pesannya.")
            return
        if platform.is_admin(target.id):
            await message.reply_text("Owner dan sudo tidak bisa di-gban.")
            return
        reason = rest_args(message, 1) if message.reply_to_message else rest_args(message, 2)
        await store.gban(target.id, reason, message.from_user.id)
        banned = 0
        for chat_id in await platform.db.chats_of(spec.key):
            if chat_id > 0:
                continue
            try:
                await client.ban_chat_member(chat_id, target.id)
                banned += 1
            except Exception:
                pass
            await asyncio.sleep(0.2)
        await message.reply_text(f"{target.id} di-ban global ({banned} grup). Alasan: {reason or '-'}")
        await log_action(f"gban: {target.id} oleh {message.from_user.id}: {reason or '-'}")

    async def ungban_cmd(client: Client, message: Message) -> None:
        if not (message.from_user and platform.is_admin(message.from_user.id)):
            return
        target = await target_user(client, message)
        if target is None:
            await message.reply_text("Cara pakai: /ungban <ID atau @username>")
            return
        removed = await store.ungban(target.id)
        for chat_id in await platform.db.chats_of(spec.key):
            if chat_id < 0:
                try:
                    await client.unban_chat_member(chat_id, target.id)
                except Exception:
                    pass
        await message.reply_text(f"{target.id} {'dihapus dari' if removed else 'tidak ada di'} daftar gban.")

    async def start(_: Client, message: Message) -> None:
        await message.reply_text(HELP)

    group = filters.group
    app.add_handler(MessageHandler(start, filters.command(["start", "help"])))
    app.add_handler(MessageHandler(settings_cmd, filters.command("settings") & group))
    app.add_handler(MessageHandler(moderation(warn), filters.command("warn") & group))
    app.add_handler(MessageHandler(moderation(unwarn), filters.command("unwarn") & group))
    app.add_handler(MessageHandler(moderation(mute_cmd), filters.command("mute") & group))
    app.add_handler(MessageHandler(moderation(unmute_cmd), filters.command("unmute") & group))
    app.add_handler(MessageHandler(moderation(ban_cmd), filters.command("ban") & group))
    app.add_handler(MessageHandler(moderation(unban_cmd), filters.command("unban") & group))
    app.add_handler(MessageHandler(moderation(kick_cmd), filters.command("kick") & group))
    app.add_handler(MessageHandler(blacklist_cmd, filters.command("blacklist") & group))
    app.add_handler(MessageHandler(gban_cmd, filters.command("gban")))
    app.add_handler(MessageHandler(ungban_cmd, filters.command("ungban")))
    app.add_handler(MessageHandler(new_members, filters.new_chat_members & group))
    app.add_handler(CallbackQueryHandler(captcha_button, filters.regex(r"^cap:")))
    app.add_handler(CallbackQueryHandler(settings_toggle, filters.regex(r"^gs:")))
    app.add_handler(MessageHandler(check, group & ~filters.service), group=CHECK_GROUP)
