# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Cek keanggotaan channel FILESTORE_FORCE_SUB."""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

NOT_MEMBER_STATUSES = {"left", "banned", "kicked", "restricted_left"}


def _status_name(member) -> str:
    status = getattr(member, "status", "")
    return str(getattr(status, "value", status)).lower()


def chat_ref(value: str) -> str | int:
    value = value.strip()
    return int(value) if value.lstrip("-").isdigit() else value


async def is_member(client, channel: str, user_id: int) -> bool:
    """True jika user anggota channel.

    Jika bot tidak bisa memeriksa (mis. bukan admin channel), akses tidak
    diblokir: lebih baik file terkirim daripada semua pengguna terkunci.
    """
    try:
        member = await client.get_chat_member(chat_ref(channel), user_id)
    except Exception as exc:
        name = type(exc).__name__.upper()
        if "USERNOTPARTICIPANT" in name or "USER_NOT_PARTICIPANT" in str(exc).upper():
            return False
        log.warning("force-sub tidak bisa diperiksa untuk %s: %s", channel, exc)
        return True
    return _status_name(member) not in NOT_MEMBER_STATUSES


async def invite_link(client, channel: str) -> str | None:
    ref = chat_ref(channel)
    if isinstance(ref, str):
        return f"https://t.me/{ref.lstrip('@')}"
    try:
        chat = await client.get_chat(ref)
        if getattr(chat, "username", None):
            return f"https://t.me/{chat.username}"
        if getattr(chat, "invite_link", None):
            return chat.invite_link
        return await client.export_chat_invite_link(ref)
    except Exception as exc:
        log.warning("link undangan force-sub tidak bisa dibuat: %s", exc)
        return None
