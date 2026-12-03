# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Klien kecil Telegram Bot API (HTTP).

Hydrogram (MTProto) dipakai untuk hampir semua hal. Bot API HTTP hanya dipakai
untuk operasi pack stiker (createNewStickerSet, addStickerToSet,
getStickerSet) yang dokumentasinya paling jelas di Bot API.
"""

from __future__ import annotations

import asyncio
import json
import mimetypes
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

API_BASE = "https://api.telegram.org"
TIMEOUT = 60


class BotAPIError(Exception):
    def __init__(self, method: str, description: str, code: int | None = None) -> None:
        super().__init__(f"{method}: {description}")
        self.method = method
        self.description = description
        self.code = code


@dataclass(frozen=True)
class UploadFile:
    field: str
    path: Path


def encode_multipart(fields: dict[str, Any], files: list[UploadFile]) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    chunks: list[bytes] = []
    for name, value in fields.items():
        if value is None:
            continue
        if not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        )
    for upload in files:
        mime = mimetypes.guess_type(upload.path.name)[0] or "application/octet-stream"
        head = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{upload.field}"; '
            f'filename="{upload.path.name}"\r\nContent-Type: {mime}\r\n\r\n'
        ).encode()
        chunks.append(head + upload.path.read_bytes() + b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


class BotAPI:
    def __init__(self, token: str, base: str = API_BASE) -> None:
        self._token = token
        self._base = base

    def _post(self, method: str, fields: dict[str, Any], files: list[UploadFile]) -> Any:
        body, content_type = encode_multipart(fields, files)
        req = urllib.request.Request(
            f"{self._base}/bot{self._token}/{method}",
            data=body,
            headers={"Content-Type": content_type},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                payload = json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            try:
                payload = json.loads(exc.read().decode())
            except (ValueError, OSError):
                raise BotAPIError(method, f"HTTP {exc.code}", exc.code) from None
        except urllib.error.URLError as exc:
            raise BotAPIError(method, f"koneksi gagal: {exc.reason}") from None
        if not payload.get("ok"):
            raise BotAPIError(method, payload.get("description", "galat tidak dikenal"), payload.get("error_code"))
        return payload.get("result")

    async def call(self, method: str, fields: dict[str, Any] | None = None,
                   files: list[UploadFile] | None = None) -> Any:
        return await asyncio.to_thread(self._post, method, fields or {}, files or [])

    # ---- pack stiker
    async def get_sticker_set(self, name: str) -> dict | None:
        try:
            return await self.call("getStickerSet", {"name": name})
        except BotAPIError as exc:
            if "STICKERSET_INVALID" in exc.description.upper() or "not found" in exc.description.lower():
                return None
            raise

    async def create_sticker_set(self, user_id: int, name: str, title: str, file: Path, fmt: str,
                                 emoji: str) -> None:
        sticker = {"sticker": "attach://sticker0", "format": fmt, "emoji_list": [emoji]}
        await self.call(
            "createNewStickerSet",
            {"user_id": user_id, "name": name, "title": title, "stickers": [sticker]},
            [UploadFile("sticker0", file)],
        )

    async def add_sticker(self, user_id: int, name: str, file: Path, fmt: str, emoji: str) -> None:
        sticker = {"sticker": "attach://sticker0", "format": fmt, "emoji_list": [emoji]}
        await self.call(
            "addStickerToSet",
            {"user_id": user_id, "name": name, "sticker": sticker},
            [UploadFile("sticker0", file)],
        )
