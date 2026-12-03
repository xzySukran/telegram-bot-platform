# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Konversi media ke format stiker Telegram.

- Gambar -> WEBP statis: satu sisi tepat 512 px, sisi lain 512 px atau kurang.
- Video/GIF -> WEBM VP9 tanpa audio: maks 3 detik, maks 30 FPS, maks 256 KB,
  satu sisi tepat 512 px.
Sumber syarat: https://core.telegram.org/stickers
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

STICKER_SIDE = 512
STATIC_MAX_BYTES = 500 * 1024
VIDEO_MAX_BYTES = 256 * 1024
VIDEO_MAX_SECONDS = 3
VIDEO_FPS = 30
VIDEO_BITRATES = ("600k", "400k", "280k", "180k", "120k", "80k")
FFMPEG_TIMEOUT = 120


class ConvertError(Exception):
    """Media tidak bisa diubah menjadi stiker; pesan aman ditampilkan ke pengguna."""


# ------------------------------------------------------------------ gambar


def _fit_512(img: Image.Image) -> Image.Image:
    w, h = img.size
    scale = STICKER_SIDE / max(w, h)
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    if w >= h:
        size = (STICKER_SIDE, size[1])
    else:
        size = (size[0], STICKER_SIDE)
    return img.resize(size, Image.Resampling.LANCZOS)


def image_to_sticker_sync(src: Path, dst: Path) -> Path:
    try:
        with Image.open(src) as opened:
            opened.seek(0)  # GIF/WEBP animasi: pakai frame pertama
            img = ImageOps.exif_transpose(opened.convert("RGBA"))
    except (UnidentifiedImageError, OSError) as exc:
        raise ConvertError("file ini bukan gambar yang bisa dibaca") from exc

    img = _fit_512(img)
    dst = dst.with_suffix(".webp")
    for quality in (95, 85, 75, 60, 45):
        img.save(dst, "WEBP", quality=quality, method=6)
        if dst.stat().st_size <= STATIC_MAX_BYTES:
            return dst
    raise ConvertError("gambar terlalu rumit untuk dijadikan stiker di bawah 500 KB")


async def image_to_sticker(src: Path, dst: Path) -> Path:
    return await asyncio.to_thread(image_to_sticker_sync, src, dst)


# ------------------------------------------------------------------ video


async def _run(*args: str, timeout: int = FFMPEG_TIMEOUT) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise ConvertError("pemrosesan video terlalu lama") from None
    return proc.returncode, (out or b"").decode(errors="replace") + (err or b"").decode(errors="replace")


async def probe(src: Path) -> dict:
    code, output = await _run(
        "ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration",
        "-of", "json", str(src), timeout=30,
    )
    if code != 0:
        raise ConvertError("file ini bukan video yang bisa dibaca")
    try:
        data = json.loads(output[output.index("{"):])
    except ValueError:
        raise ConvertError("file ini bukan video yang bisa dibaca") from None
    streams = [s.get("codec_type") for s in data.get("streams", [])]
    duration = float(data.get("format", {}).get("duration") or 0)
    return {"has_video": "video" in streams, "has_audio": "audio" in streams, "duration": duration}


async def video_to_sticker(src: Path, dst: Path, max_seconds: int = VIDEO_MAX_SECONDS) -> Path:
    info = await probe(src)
    if not info["has_video"]:
        raise ConvertError("file ini tidak berisi gambar bergerak")
    seconds = min(max_seconds, VIDEO_MAX_SECONDS)
    dst = dst.with_suffix(".webm")
    scale = (
        f"scale=w='if(gte(iw,ih),{STICKER_SIDE},-2)':h='if(gte(iw,ih),-2,{STICKER_SIDE})'"
        f":flags=lanczos,fps={VIDEO_FPS}"
    )
    for bitrate in VIDEO_BITRATES:
        code, output = await _run(
            "ffmpeg", "-y", "-v", "error", "-i", str(src), "-t", str(seconds), "-an",
            "-vf", scale, "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p",
            "-b:v", bitrate, "-maxrate", bitrate, "-bufsize", bitrate,
            "-deadline", "good", "-cpu-used", "4", "-row-mt", "1", str(dst),
        )
        if code != 0:
            raise ConvertError("video tidak bisa diproses")
        if dst.stat().st_size <= VIDEO_MAX_BYTES:
            return dst
    raise ConvertError("video terlalu rumit untuk dijadikan stiker di bawah 256 KB")


async def extract_audio(src: Path, dst: Path) -> Path | None:
    """Ambil audio sebagai voice note OGG/Opus. None jika video tidak punya audio."""
    info = await probe(src)
    if not info["has_audio"]:
        return None
    dst = dst.with_suffix(".ogg")
    code, _ = await _run(
        "ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-c:a", "libopus", "-b:a", "64k", str(dst)
    )
    if code != 0 or not dst.exists() or dst.stat().st_size == 0:
        raise ConvertError("audio dari video ini tidak bisa diambil")
    return dst
