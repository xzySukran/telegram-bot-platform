# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Perintah Bot Music (Tahap 6).

Bot Music menerima perintah; akun asisten (STRING_SESSION) yang masuk ke
voice chat dan memutar audio lewat py-tgcalls. Sumber lagu: link YouTube.
"""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

from hydrogram import Client, filters
from hydrogram.handlers import MessageHandler
from hydrogram.types import Message

from ...activation import BotSpec
from ...context import Platform
from ...memory import low_memory
from ...utils import clock, parse_duration
from .player import Player, call_participants
from .playqueue import QueueFull, Queues
from .youtube import YouTube, YouTubeBlocked, YouTubeError, parse_link, update_ytdlp

log = logging.getLogger(__name__)

ADMIN_STATUSES = {"owner", "administrator", "creator"}
LEFT_STATUSES = {"left", "banned", "kicked"}
JOIN_CHECK_SECONDS = 6
UPDATE_EVERY_SECONDS = 24 * 3600

HELP = """\
Aku Bot Music: memutar lagu dari link YouTube di voice chat.

Di grup (mulai voice chat dulu, lalu jadikan aku dan akun asisten admin):
/play <link YouTube> - putar atau tambah ke antrean (link playlist juga bisa)
/queue - lihat antrean
/pause, /resume, /skip, /stop - kendali (admin grup)
/volume <1-200> - atur volume (admin grup)
/loop - ulangi lagu saat ini (admin grup)

Untuk channel (owner/sudo atau admin channel, kirim di chat pribadi dengan bot):
/cplay <@channel atau ID> <link YouTube>
/pause, /resume, /skip, /stop, /queue <@channel atau ID>

Owner: /setcookies (reply file cookies.txt) jika YouTube memblokir server."""


def _status(member) -> str:
    status = getattr(member, "status", "")
    return str(getattr(status, "value", status)).lower()


def _chat_ref(value: str) -> str | int:
    return int(value) if value.lstrip("-").isdigit() else value


def register(app: Client, platform: Platform, spec: BotSpec) -> None:
    cfg = platform.settings["music"]
    queues = Queues(int(cfg.get("queue_limit", 25)))
    max_duration = parse_duration(cfg.get("max_duration", "2h"))
    max_chats = int(cfg.get("max_active_chats", 3))
    # Server kecil (<= 512 MB): satu voice chat saja dan tanpa update yt-dlp otomatis,
    # karena tiap stream menjalankan FFmpeg sendiri dan pip install memakan RAM besar.
    saving = low_memory()
    if saving:
        max_chats = 1
        log.info("mode hemat RAM: Music maksimal 1 voice chat, update yt-dlp otomatis mati")
    idle_leave = parse_duration(cfg.get("idle_leave", "5m"))
    youtube = YouTube(platform.data_dir, spec.values.get("YT_PROXY", ""))
    state: dict = {"player": None}
    leave_tasks: dict[int, asyncio.Task] = {}

    # ------------------------------------------------------------ persiapan
    async def on_started() -> None:
        assistant = platform.assistants[spec.key]
        try:  # isi cache peer agar py-tgcalls bisa memakai ID grup yang sudah diikuti asisten
            async for _ in assistant.get_dialogs(limit=200):
                pass
        except Exception as exc:
            log.info("memuat dialog asisten gagal: %s", exc)
        player = Player(assistant, on_stream_end)
        await player.start()
        state["player"] = player
        if not saving and os.environ.get("YTDLP_AUTO_UPDATE", "true").lower() != "false":
            platform.spawn(auto_update())

    async def on_stop() -> None:
        player = state["player"]
        if player:
            for chat_id in queues.active_chats():
                await player.leave(chat_id)

    platform.on_started(spec.key, on_started)
    platform.on_shutdown(on_stop)

    async def auto_update() -> None:
        while True:
            try:
                output = await update_ytdlp()
                if "Successfully installed" in output:
                    log.info("yt-dlp diperbarui; berlaku setelah restart berikutnya")
                    if not queues.active_chats():
                        await app.send_message(platform.log_chat, "[Music] yt-dlp diperbarui. Restart otomatis.")
                        platform.request_restart()
                        return
            except Exception as exc:
                log.warning("update yt-dlp gagal: %s", exc)
            await asyncio.sleep(UPDATE_EVERY_SECONDS)

    # ------------------------------------------------------------ bantuan
    async def is_chat_admin(client: Client, chat_id: int | str, user_id: int | None) -> bool:
        if user_id is None:
            return False
        if platform.is_admin(user_id):
            return True
        try:
            return _status(await client.get_chat_member(chat_id, user_id)) in ADMIN_STATUSES
        except Exception:
            return False

    async def say(chat_id: int, text: str) -> None:
        try:
            await app.send_message(chat_id, text, disable_web_page_preview=True)
        except Exception as exc:
            log.info("pesan Music ke %s gagal: %s", chat_id, exc)

    async def ensure_assistant_in(chat_id: int) -> None:
        """Pastikan akun asisten anggota grup/channel; jika belum, masukkan lewat link undangan.

        Keanggotaan dicek lewat bot (admin), bukan lewat akun asisten: sesi asisten disimpan
        di memori, jadi get_chat dari asisten bisa "berhasil" atau gagal tanpa arti.
        """
        assistant = platform.assistants[spec.key]
        me = getattr(assistant, "me", None) or await assistant.get_me()
        try:
            member = await app.get_chat_member(chat_id, me.id)
            joined = _status(member) not in LEFT_STATUSES
        except Exception as exc:
            if "USER_NOT_PARTICIPANT" not in str(exc).upper():
                raise
            joined = False
        if not joined:
            link = await app.export_chat_invite_link(chat_id)
            try:
                await assistant.join_chat(link)
                log.info("akun asisten %s masuk ke %s", me.id, chat_id)
            except Exception as exc:
                if "USER_ALREADY_PARTICIPANT" not in str(exc).upper():
                    raise
        # Isi cache peer sesi asisten agar py-tgcalls mengenali grup ini.
        async for dialog in assistant.get_dialogs(limit=300):
            if dialog.chat.id == chat_id:
                return
        log.warning("grup %s tidak ada di daftar chat akun asisten", chat_id)

    def cancel_leave(chat_id: int) -> None:
        task = leave_tasks.pop(chat_id, None)
        if task:
            task.cancel()

    def schedule_leave(chat_id: int) -> None:
        cancel_leave(chat_id)

        async def later() -> None:
            await asyncio.sleep(idle_leave)
            if not queues.get(chat_id).playing:
                await state["player"].leave(chat_id)
                queues.drop(chat_id)
            leave_tasks.pop(chat_id, None)

        leave_tasks[chat_id] = platform.spawn(later())

    async def play_next(chat_id: int, skip: bool = False) -> None:
        queue = queues.get(chat_id)
        for _ in range(queue.limit + 1):
            track = queue.next(skip=skip)
            skip = False
            if track is None:
                schedule_leave(chat_id)
                return
            try:
                url = await youtube.stream_url(track.url)
                await state["player"].play(chat_id, url)
                log.info("py-tgcalls play selesai di %s: %s", chat_id, track.url)
                platform.spawn(check_joined(chat_id))
            except YouTubeBlocked as exc:
                queue.clear()
                await state["player"].leave(chat_id)
                await say(chat_id, f"Gagal memutar: {exc}. Owner bisa memasang cookies dengan /setcookies.")
                await say(platform.log_chat, f"[Music] YouTube memblokir server saat memutar di {chat_id}.")
                return
            except Exception as exc:
                log.warning("gagal memutar %s di %s: %s", track.url, chat_id, exc)
                await say(chat_id, f"Lewati \"{track.title}\": {exc}")
                continue
            cancel_leave(chat_id)
            await say(chat_id, f"Sedang diputar: {track.title} ({clock(track.duration)})\n{track.url}")
            return

    async def check_joined(chat_id: int) -> None:
        """Diagnosis: pastikan akun asisten benar-benar terlihat di obrolan suara."""
        await asyncio.sleep(JOIN_CHECK_SECONDS)
        assistant = platform.assistants[spec.key]
        try:
            me = getattr(assistant, "me", None) or await assistant.get_me()
            ids = await call_participants(assistant, chat_id)
        except Exception as exc:
            log.info("cek peserta obrolan suara %s tidak bisa dilakukan: %s", chat_id, exc)
            return
        if ids is None:
            note = "akun asisten tidak melihat obrolan suara aktif di grup ini"
        elif me.id not in ids:
            note = f"akun asisten tidak ada di daftar peserta ({len(ids)} peserta)"
        else:
            log.info("akun asisten terlihat di obrolan suara %s (%d peserta)", chat_id, len(ids))
            return
        log.warning("Music %s: %s", chat_id, note)
        await say(platform.log_chat, f"[Music] Diagnosis di {chat_id}: {note}.")

    async def on_stream_end(chat_id: int) -> None:
        await play_next(chat_id)

    # ------------------------------------------------------------ /play /cplay
    async def enqueue(message: Message, chat_id: int, link: str) -> None:
        if state["player"] is None or spec.key not in platform.assistants:
            await message.reply_text("Bot Music belum siap (akun asisten belum tersambung). "
                                     "Coba lagi sebentar; owner bisa cek grup log.", quote=True)
            return
        if parse_link(link) is None:
            await message.reply_text("Kirim link YouTube. Contoh: /play https://youtu.be/xxxx", quote=True)
            return
        queue = queues.get(chat_id)
        if not queue.playing and chat_id not in queues.active_chats() and len(queues.active_chats()) >= max_chats:
            await message.reply_text("Bot sedang memutar di terlalu banyak chat. Coba lagi nanti.", quote=True)
            return
        status = await message.reply_text("Mengambil info dari YouTube...", quote=True)
        user_id = message.from_user.id if message.from_user else 0
        try:
            tracks = await youtube.resolve(link, queues.limit, user_id)
        except YouTubeBlocked as exc:
            await status.edit_text(f"Gagal: {exc}. Owner bisa memasang cookies dengan /setcookies.")
            await say(platform.log_chat, f"[Music] YouTube memblokir server untuk link: {link}")
            return
        except YouTubeError as exc:
            await status.edit_text(f"Gagal: {exc}.")
            return
        too_long = [t for t in tracks if t.duration and t.duration > max_duration]
        tracks = [t for t in tracks if t not in too_long]
        added, position = 0, 0
        for track in tracks:
            try:
                position = queue.add(track)
                added += 1
            except QueueFull:
                break
        notes = []
        if too_long:
            notes.append(f"{len(too_long)} lagu dilewati karena lebih dari {clock(max_duration)}.")
        if added < len(tracks):
            notes.append(f"Antrean penuh (maks {queues.limit}).")
        if added == 0:
            await status.edit_text("Tidak ada lagu yang ditambahkan. " + " ".join(notes))
            return
        if not queue.playing:
            try:
                await ensure_assistant_in(chat_id)
            except Exception as exc:
                queue.clear()
                await status.edit_text(
                    "Akun asisten tidak bisa masuk. Jadikan aku admin dengan izin undang pengguna, "
                    f"atau tambahkan akun asisten manual. ({exc})"
                )
                return
            await status.edit_text(" ".join(["Memulai..."] + notes))
            await play_next(chat_id)
            return
        what = tracks[0].title if added == 1 else f"{added} lagu"
        await status.edit_text(" ".join([f"Ditambahkan ke antrean #{position}: {what}."] + notes))

    async def play_cmd(_: Client, message: Message) -> None:
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) < 2:
            await message.reply_text("Cara pakai: /play <link YouTube>", quote=True)
            return
        await enqueue(message, message.chat.id, parts[1].strip())

    async def resolve_channel(client: Client, message: Message, ref: str) -> int | None:
        try:
            chat = await client.get_chat(_chat_ref(ref))
        except Exception:
            await message.reply_text("Channel tidak ditemukan. Pastikan aku admin di channel itu.")
            return None
        user_id = message.from_user.id if message.from_user else None
        if not await is_chat_admin(client, chat.id, user_id):
            await message.reply_text("Hanya owner/sudo atau admin channel itu yang bisa mengendalikan musiknya.")
            return None
        return chat.id

    async def cplay_cmd(client: Client, message: Message) -> None:
        parts = (message.text or "").split(maxsplit=2)
        if len(parts) < 3:
            await message.reply_text("Cara pakai: /cplay <@channel atau ID> <link YouTube>")
            return
        chat_id = await resolve_channel(client, message, parts[1])
        if chat_id is not None:
            await enqueue(message, chat_id, parts[2].strip())

    # ------------------------------------------------------------ kendali
    async def target_chat(client: Client, message: Message, need_admin: bool) -> int | None:
        """Grup: chat itu sendiri. Chat pribadi: channel/grup dari argumen."""
        if message.chat.type and str(getattr(message.chat.type, "value", message.chat.type)).lower() == "private":
            parts = (message.text or "").split()
            if len(parts) < 2:
                await message.reply_text("Sebutkan channelnya, contoh: /skip @channelku")
                return None
            return await resolve_channel(client, message, parts[1])
        if need_admin:
            sender_chat = message.sender_chat
            anonymous_admin = sender_chat is not None and sender_chat.id == message.chat.id
            user_id = message.from_user.id if message.from_user else None
            if not anonymous_admin and not await is_chat_admin(client, message.chat.id, user_id):
                await message.reply_text("Hanya admin grup.", quote=True)
                return None
        return message.chat.id

    async def pause_cmd(client: Client, message: Message) -> None:
        chat_id = await target_chat(client, message, True)
        if chat_id is None:
            return
        if not queues.get(chat_id).playing:
            await message.reply_text("Tidak ada yang diputar.")
            return
        await state["player"].pause(chat_id)
        await message.reply_text("Dijeda. /resume untuk lanjut.")

    async def resume_cmd(client: Client, message: Message) -> None:
        chat_id = await target_chat(client, message, True)
        if chat_id is None:
            return
        await state["player"].resume(chat_id)
        await message.reply_text("Dilanjutkan.")

    async def skip_cmd(client: Client, message: Message) -> None:
        chat_id = await target_chat(client, message, True)
        if chat_id is None:
            return
        if not queues.get(chat_id).playing:
            await message.reply_text("Tidak ada yang diputar.")
            return
        await message.reply_text("Lagu dilewati.")
        await play_next(chat_id, skip=True)

    async def stop_cmd(client: Client, message: Message) -> None:
        chat_id = await target_chat(client, message, True)
        if chat_id is None:
            return
        queues.get(chat_id).clear()
        cancel_leave(chat_id)
        await state["player"].leave(chat_id)
        queues.drop(chat_id)
        await message.reply_text("Musik dihentikan dan antrean dikosongkan.")

    async def volume_cmd(client: Client, message: Message) -> None:
        chat_id = await target_chat(client, message, True)
        if chat_id is None:
            return
        parts = (message.text or "").split()
        value = parts[-1] if len(parts) >= 2 else ""
        if not value.isdigit() or not 1 <= int(value) <= 200:
            await message.reply_text("Cara pakai: /volume <1-200>")
            return
        await state["player"].volume(chat_id, int(value))
        await message.reply_text(f"Volume {value}%.")

    async def loop_cmd(client: Client, message: Message) -> None:
        chat_id = await target_chat(client, message, True)
        if chat_id is None:
            return
        queue = queues.get(chat_id)
        queue.loop = not queue.loop
        await message.reply_text("Mode ulang aktif." if queue.loop else "Mode ulang mati.")

    async def queue_cmd(client: Client, message: Message) -> None:
        chat_id = await target_chat(client, message, False)
        if chat_id is None:
            return
        queue = queues.get(chat_id)
        if not queue.playing:
            await message.reply_text("Antrean kosong.")
            return
        lines = [f"Sedang diputar: {queue.current.title} ({clock(queue.current.duration)})"]
        if queue.loop:
            lines.append("(mode ulang aktif)")
        for i, track in enumerate(list(queue.upcoming)[:10], start=1):
            lines.append(f"{i}. {track.title} ({clock(track.duration)})")
        if len(queue.upcoming) > 10:
            lines.append(f"...dan {len(queue.upcoming) - 10} lagu lagi")
        await message.reply_text("\n".join(lines), disable_web_page_preview=True)

    # ------------------------------------------------------------ /setcookies
    async def set_cookies(client: Client, message: Message) -> None:
        source = message.reply_to_message or message
        if not source.document:
            await message.reply_text("Reply file cookies.txt (format Netscape) dengan /setcookies.")
            return
        target: Path = youtube.cookies
        target.parent.mkdir(parents=True, exist_ok=True)
        downloaded = Path(await client.download_media(source, file_name=str(target.parent / "cookies.upload")))
        text = downloaded.read_text(encoding="utf-8", errors="replace")
        if "# Netscape HTTP Cookie File" not in text and ".youtube.com" not in text:
            downloaded.unlink(missing_ok=True)
            await message.reply_text("Itu bukan file cookies.txt format Netscape yang berisi cookies YouTube.")
            return
        downloaded.replace(target)
        target.chmod(0o600)
        for msg in ([message] if source is message else [source, message]):
            try:
                await msg.delete()
            except Exception:
                pass
        await client.send_message(message.chat.id, "Cookies YouTube disimpan. Berlaku untuk lagu berikutnya.")
        await platform.db.log_activity(spec.key, "setcookies")

    async def start(_: Client, message: Message) -> None:
        await message.reply_text(HELP)

    def _owner(_, __, message: Message) -> bool:
        return bool(message.from_user) and platform.is_owner(message.from_user.id)

    app.add_handler(MessageHandler(start, filters.command(["start", "help"])))
    app.add_handler(MessageHandler(play_cmd, filters.command("play") & filters.group))
    app.add_handler(MessageHandler(cplay_cmd, filters.command("cplay") & filters.private))
    app.add_handler(MessageHandler(pause_cmd, filters.command("pause")))
    app.add_handler(MessageHandler(resume_cmd, filters.command("resume")))
    app.add_handler(MessageHandler(skip_cmd, filters.command("skip")))
    app.add_handler(MessageHandler(stop_cmd, filters.command(["stop", "end"])))
    app.add_handler(MessageHandler(volume_cmd, filters.command("volume")))
    app.add_handler(MessageHandler(loop_cmd, filters.command("loop")))
    app.add_handler(MessageHandler(queue_cmd, filters.command(["queue", "q"])))
    app.add_handler(MessageHandler(
        set_cookies, filters.command("setcookies") & filters.private & filters.create(_owner)
    ))
