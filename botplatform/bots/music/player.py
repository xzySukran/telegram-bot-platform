# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Pemutar voice chat: akun asisten + py-tgcalls.

Nama method py-tgcalls berubah antar versi (mis. play vs join_group_call,
leave_call vs leave_group_call). Adapter ini mencoba nama yang tersedia agar
kode lain tidak bergantung pada satu versi. Wajib diuji dengan versi py-tgcalls
yang terpasang di server.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

log = logging.getLogger(__name__)


class PlayerError(Exception):
    pass


def _first(obj, names: tuple[str, ...]):
    for name in names:
        method = getattr(obj, name, None)
        if method is not None:
            return method
    raise PlayerError(f"py-tgcalls tidak punya method {' / '.join(names)}")


class Player:
    def __init__(self, assistant, on_stream_end: Callable[[int], Awaitable[None]]) -> None:
        self.assistant = assistant
        self.on_stream_end = on_stream_end
        self.calls = None

    async def start(self) -> None:
        from pytgcalls import PyTgCalls

        self.calls = PyTgCalls(self.assistant)

        async def ended(_, update) -> None:
            chat_id = getattr(update, "chat_id", None)
            if chat_id is not None:
                await self.on_stream_end(chat_id)

        try:  # py-tgcalls 2.x
            from pytgcalls import filters as call_filters

            self.calls.on_update(call_filters.stream_end())(ended)
        except (ImportError, AttributeError):  # py-tgcalls 1.x
            self.calls.on_stream_end()(ended)
        await self.calls.start()

    def _stream(self, url: str):
        from pytgcalls.types import MediaStream

        flags = getattr(MediaStream, "Flags", None)
        if flags is not None and hasattr(flags, "IGNORE"):
            return MediaStream(url, video_flags=flags.IGNORE)
        return MediaStream(url)

    async def play(self, chat_id: int, url: str) -> None:
        await _first(self.calls, ("play", "join_group_call"))(chat_id, self._stream(url))

    async def pause(self, chat_id: int) -> None:
        await _first(self.calls, ("pause", "pause_stream"))(chat_id)

    async def resume(self, chat_id: int) -> None:
        await _first(self.calls, ("resume", "resume_stream"))(chat_id)

    async def leave(self, chat_id: int) -> None:
        try:
            await _first(self.calls, ("leave_call", "leave_group_call"))(chat_id)
        except Exception as exc:
            log.info("keluar dari voice chat %s: %s", chat_id, exc)

    async def volume(self, chat_id: int, value: int) -> None:
        await _first(self.calls, ("change_volume_call",))(chat_id, value)


async def call_participants(assistant, chat_id: int) -> list[int] | None:
    """ID peserta obrolan suara aktif di chat, dilihat dari akun asisten.

    None berarti akun asisten tidak melihat obrolan suara aktif di chat itu.
    Hanya untuk diagnosis; memakai API mentah Pyrogram (Kurigram).
    """
    from pyrogram import raw

    peer = await assistant.resolve_peer(chat_id)
    if isinstance(peer, raw.types.InputPeerChannel):
        full = await assistant.invoke(raw.functions.channels.GetFullChannel(
            channel=raw.types.InputChannel(channel_id=peer.channel_id, access_hash=peer.access_hash)
        ))
    else:
        full = await assistant.invoke(raw.functions.messages.GetFullChat(chat_id=peer.chat_id))
    call = getattr(full.full_chat, "call", None)
    if call is None:
        return None
    result = await assistant.invoke(raw.functions.phone.GetGroupCall(call=call, limit=100))
    ids = []
    for participant in result.participants:
        peer_obj = participant.peer
        ids.append(getattr(peer_obj, "user_id", None) or getattr(peer_obj, "channel_id", None)
                   or getattr(peer_obj, "chat_id", 0))
    return ids
