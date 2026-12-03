# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Perintah Bot Stiker.

Tahap 2: /stiker, /kang, /mypack.
Tahap 5: /audiostiker dan /addstiker.
"""

from __future__ import annotations

import logging
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from hydrogram import Client, filters
from hydrogram.handlers import MessageHandler
from hydrogram.types import Message

from ...activation import BotSpec
from ...botapi import BotAPI
from ...context import Platform
from ...utils import SlidingWindow, parse_duration
from . import convert, packs
from .audio import PairSessions

log = logging.getLogger(__name__)

MAX_INPUT_BYTES = 20 * 1024 * 1024
DEFAULT_EMOJI = "\U0001F642"

HELP = """\
Aku Bot Stiker. Perintah:

/stiker - reply gambar/video/GIF (atau kirim dengan caption /stiker) untuk dijadikan stiker
/kang [emoji] - simpan gambar/video/stiker ke pack pribadimu
/mypack - lihat link pack stikermu
/audiostiker - reply video: stiker video + audionya sebagai pesan terpisah
/addstiker - kirim gambar, kirim audio, lalu /addstiker dalam 10 menit (di chat pribadi dengan bot)
/id - lihat ID chat"""


def media_kind(message: Message | None) -> str | None:
    """'image', 'video', atau None. Stiker animasi .tgs tidak didukung."""
    if message is None:
        return None
    if message.photo:
        return "image"
    sticker = message.sticker
    if sticker:
        if getattr(sticker, "is_animated", False):
            return None
        return "video" if getattr(sticker, "is_video", False) else "image"
    if message.animation or message.video or message.video_note:
        return "video"
    doc = message.document
    if doc and doc.mime_type:
        if doc.mime_type == "image/gif":
            return "video"
        if doc.mime_type.startswith("image/"):
            return "image"
        if doc.mime_type.startswith("video/"):
            return "video"
    return None


def audio_message(message: Message | None) -> bool:
    if message is None:
        return False
    if message.audio or message.voice:
        return True
    doc = message.document
    return bool(doc and doc.mime_type and doc.mime_type.startswith("audio/"))


def _size(message: Message) -> int:
    for attr in ("document", "video", "animation", "video_note", "sticker", "audio", "voice"):
        media = getattr(message, attr, None)
        if media is not None:
            return getattr(media, "file_size", 0) or 0
    if message.photo:
        return getattr(message.photo, "file_size", 0) or 0
    return 0


def _source(message: Message) -> Message:
    """Media yang dimaksud: pesan yang di-reply, atau pesan itu sendiri (caption)."""
    return message.reply_to_message if message.reply_to_message else message


def _emoji_arg(message: Message) -> str:
    parts = (message.text or message.caption or "").split(maxsplit=1)
    if len(parts) == 2 and not parts[1].isascii():
        return parts[1].split()[0][:8]
    return DEFAULT_EMOJI


def register(app: Client, platform: Platform, spec: BotSpec) -> None:
    cfg = platform.settings["sticker"]
    rate = cfg.get("rate_limit", {})
    limiter = SlidingWindow(int(rate.get("count", 10)), parse_duration(rate.get("per", "10m")))
    max_seconds = int(cfg.get("max_video_seconds", 3))
    sessions = PairSessions()
    api = BotAPI(spec.token)
    tmp_root = platform.data_dir / "tmp"
    schema_ready = False

    @asynccontextmanager
    async def workdir():
        path = tmp_root / uuid.uuid4().hex
        path.mkdir(parents=True, exist_ok=True)
        try:
            yield path
        finally:
            shutil.rmtree(path, ignore_errors=True)

    async def allowed(message: Message) -> bool:
        user = message.from_user
        if user is None or platform.is_admin(user.id):
            return True
        if limiter.hit(user.id):
            return True
        wait = int(limiter.retry_after(user.id)) + 1
        await message.reply_text(f"Terlalu banyak permintaan. Coba lagi dalam {wait} detik.", quote=True)
        return False

    async def make_sticker(client: Client, source: Message, folder: Path) -> tuple[Path, str]:
        kind = media_kind(source)
        if kind is None:
            raise convert.ConvertError("reply gambar, video, GIF, atau stiker biasa")
        if _size(source) > MAX_INPUT_BYTES:
            raise convert.ConvertError("file terlalu besar (maks 20 MB)")
        downloaded = Path(await client.download_media(source, file_name=str(folder) + "/"))
        if kind == "image":
            return await convert.image_to_sticker(downloaded, folder / "sticker"), "static"
        return await convert.video_to_sticker(downloaded, folder / "sticker", max_seconds), "video"

    # ------------------------------------------------------------ /start /help
    async def start(_: Client, message: Message) -> None:
        await message.reply_text(HELP)

    # ------------------------------------------------------------ /stiker
    async def sticker_cmd(client: Client, message: Message) -> None:
        source = _source(message)
        if media_kind(source) is None:
            await message.reply_text("Reply gambar, video, atau GIF dengan /stiker.", quote=True)
            return
        if not await allowed(message):
            return
        async with workdir() as folder:
            try:
                out, _ = await make_sticker(client, source, folder)
            except convert.ConvertError as exc:
                await message.reply_text(f"Gagal: {exc}.", quote=True)
                return
            await client.send_sticker(message.chat.id, str(out), reply_to_message_id=message.id)

    # ------------------------------------------------------------ /kang
    async def kang(client: Client, message: Message) -> None:
        nonlocal schema_ready
        source = _source(message)
        user = message.from_user
        if user is None:
            await message.reply_text("Perintah ini harus dikirim dari akun pengguna, bukan channel.")
            return
        if media_kind(source) is None:
            await message.reply_text("Reply gambar, video, atau stiker dengan /kang [emoji].", quote=True)
            return
        if not await allowed(message):
            return
        if not schema_ready:
            await packs.ensure_schema(platform.db)
            schema_ready = True
        me = await client.get_me()
        async with workdir() as folder:
            try:
                out, fmt = await make_sticker(client, source, folder)
                result = await packs.add_to_user_pack(
                    api, platform.db, bot_key=spec.key, bot_username=me.username, user_id=user.id,
                    first_name=user.first_name or "", file=out, fmt=fmt, emoji=_emoji_arg(message),
                )
            except (convert.ConvertError, packs.PackError) as exc:
                await message.reply_text(f"Gagal: {exc}", quote=True)
                return
        verb = "Pack baru dibuat" if result.created else "Ditambahkan ke pack"
        await message.reply_text(f"{verb}: {result.link}", quote=True)
        await platform.db.log_activity(spec.key, "kang", str(user.id))

    # ------------------------------------------------------------ /mypack
    async def mypack(_: Client, message: Message) -> None:
        nonlocal schema_ready
        if message.from_user is None:
            return
        if not schema_ready:
            await packs.ensure_schema(platform.db)
            schema_ready = True
        rows = await packs.user_packs(platform.db, spec.key, message.from_user.id)
        if not rows:
            await message.reply_text("Kamu belum punya pack. Reply gambar dengan /kang untuk membuatnya.")
            return
        lines = [f"https://t.me/addstickers/{name} ({count} stiker)" for name, count in rows]
        await message.reply_text("Pack stikermu:\n" + "\n".join(lines), disable_web_page_preview=True)

    # ------------------------------------------------------------ /audiostiker (Tahap 5)
    async def audio_sticker(client: Client, message: Message) -> None:
        source = _source(message)
        if media_kind(source) != "video" or source.sticker:
            await message.reply_text("Reply sebuah video dengan /audiostiker.", quote=True)
            return
        if not await allowed(message):
            return
        async with workdir() as folder:
            try:
                if _size(source) > MAX_INPUT_BYTES:
                    raise convert.ConvertError("file terlalu besar (maks 20 MB)")
                video = Path(await client.download_media(source, file_name=str(folder) + "/"))
                sticker = await convert.video_to_sticker(video, folder / "sticker", max_seconds)
                audio = await convert.extract_audio(video, folder / "audio")
            except convert.ConvertError as exc:
                await message.reply_text(f"Gagal: {exc}.", quote=True)
                return
            await client.send_sticker(message.chat.id, str(sticker), reply_to_message_id=message.id)
            if audio is None:
                await message.reply_text("Audio tidak ditemukan di video ini; stiker tetap dikirim.")
            else:
                await client.send_voice(message.chat.id, str(audio))

    # ------------------------------------------------------------ /addstiker (Tahap 5)
    async def remember_media(_: Client, message: Message) -> None:
        if message.from_user is None or (message.text or "").startswith("/"):
            return
        if (message.caption or "").startswith("/"):
            return
        if media_kind(message) == "image" and not message.sticker:
            sessions.remember(spec.key, message.from_user.id, "image", message)
        elif audio_message(message):
            sessions.remember(spec.key, message.from_user.id, "audio", message)

    async def add_sticker(client: Client, message: Message) -> None:
        if message.from_user is None:
            return
        image, audio = sessions.take(spec.key, message.from_user.id)
        if image is None and audio is None:
            await message.reply_text(
                "Kirim sebuah gambar dan sebuah audio (boleh voice note) secara terpisah, "
                "lalu kirim /addstiker dalam 10 menit.", quote=True,
            )
            return
        if image is None:
            await message.reply_text("Audio sudah diterima. Sekarang kirim gambarnya, lalu /addstiker.")
            return
        if audio is None:
            await message.reply_text("Gambar sudah diterima. Sekarang kirim audionya, lalu /addstiker.")
            return
        if not await allowed(message):
            return
        async with workdir() as folder:
            try:
                out, _ = await make_sticker(client, image, folder)
            except convert.ConvertError as exc:
                await message.reply_text(f"Gagal: {exc}.", quote=True)
                return
            await client.send_sticker(message.chat.id, str(out))
        await client.copy_message(message.chat.id, audio.chat.id, audio.id)

    media_filter = filters.photo | filters.document | filters.audio | filters.voice
    app.add_handler(MessageHandler(start, filters.command(["start", "help"])))
    app.add_handler(MessageHandler(sticker_cmd, filters.command(["stiker", "sticker", "tosticker"])))
    app.add_handler(MessageHandler(kang, filters.command("kang")))
    app.add_handler(MessageHandler(mypack, filters.command("mypack")))
    app.add_handler(MessageHandler(audio_sticker, filters.command(["audiostiker", "audiosticker"])))
    app.add_handler(MessageHandler(add_sticker, filters.command(["addstiker", "addsticker"])))
    app.add_handler(MessageHandler(remember_media, media_filter), group=1)
