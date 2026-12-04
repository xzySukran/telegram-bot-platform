# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Ambil info lagu dan URL stream audio dari link YouTube lewat yt-dlp.

YouTube sering memblokir permintaan dari IP server cloud ("Sign in to confirm
you're not a bot"). Penanganan: cookies akun khusus (data/cookies.txt lewat
/setcookies), plugin PO Token (layanan pot-provider di docker-compose),
YT_PROXY opsional, dan update yt-dlp rutin.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

log = logging.getLogger(__name__)

YOUTUBE_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "www.youtu.be",
}


class YouTubeError(Exception):
    """Pesan aman untuk pengguna."""


class YouTubeBlocked(YouTubeError):
    """YouTube menolak permintaan dari server ini."""


@dataclass(frozen=True)
class Track:
    title: str
    duration: int
    url: str
    requested_by: int = 0


def parse_link(text: str) -> tuple[str, str] | None:
    """('video', id) atau ('playlist', id), atau None jika bukan link YouTube."""
    text = (text or "").strip()
    if not text:
        return None
    if "://" not in text:
        text = "https://" + text
    try:
        u = urlparse(text)
    except ValueError:
        return None
    host = (u.hostname or "").lower()
    if host not in YOUTUBE_HOSTS:
        return None
    query = parse_qs(u.query)
    if host.endswith("youtu.be"):
        vid = u.path.strip("/").split("/")[0]
        return ("video", vid) if vid else None
    if u.path == "/watch" and query.get("v"):
        return "video", query["v"][0]
    if u.path == "/playlist" and query.get("list"):
        return "playlist", query["list"][0]
    for prefix in ("/shorts/", "/live/", "/embed/"):
        if u.path.startswith(prefix):
            vid = u.path[len(prefix):].split("/")[0]
            return ("video", vid) if vid else None
    return None


def canonical_url(kind: str, ident: str) -> str:
    if kind == "playlist":
        return f"https://www.youtube.com/playlist?list={ident}"
    return f"https://www.youtube.com/watch?v={ident}"


def explain(error: Exception) -> YouTubeError:
    text = str(error)
    lowered = text.lower()
    if "sign in to confirm" in lowered or "not a bot" in lowered or "http error 403" in lowered:
        return YouTubeBlocked("YouTube menolak permintaan dari server ini")
    if "private video" in lowered:
        return YouTubeError("video ini privat")
    if "age" in lowered and ("restrict" in lowered or "confirm your age" in lowered):
        return YouTubeError("video ini dibatasi usia")
    if "not available" in lowered or "unavailable" in lowered or "removed" in lowered:
        return YouTubeError("video tidak tersedia (dihapus atau dibatasi wilayah)")
    return YouTubeError("video tidak bisa diambil dari YouTube")


class YouTube:
    def __init__(self, data_dir: Path, proxy: str = "") -> None:
        self.cookies = data_dir / "cookies.txt"
        self.proxy = proxy
        self.pot_url = os.environ.get("POT_PROVIDER_URL", "")
        # URL audio dari /play disimpan sebentar agar lagu yang langsung diputar tidak
        # diambil dua kali (tiap pengambilan menjalankan yt-dlp + Deno: berat di RAM dan CPU).
        self._streams: dict[str, tuple[str, float]] = {}

    def _options(self, playlist: bool) -> dict:
        opts: dict = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": not playlist,
            "format": "bestaudio/best",
            "socket_timeout": 20,
        }
        if playlist:
            opts["extract_flat"] = "in_playlist"
        if self.cookies.is_file():
            opts["cookiefile"] = str(self.cookies)
        if self.proxy:
            opts["proxy"] = self.proxy
        if self.pot_url:
            opts["extractor_args"] = {"youtubepot-bgutilhttp": {"base_url": [self.pot_url]}}
        return opts

    def _extract(self, url: str, playlist: bool) -> dict:
        import yt_dlp  # diimpor saat dibutuhkan; tidak wajib untuk bot lain

        try:
            with yt_dlp.YoutubeDL(self._options(playlist)) as ydl:
                return ydl.extract_info(url, download=False)
        except Exception as exc:  # yt_dlp.utils.DownloadError dan turunannya
            raise explain(exc) from None

    async def resolve(self, link: str, limit: int, requested_by: int = 0) -> list[Track]:
        parsed = parse_link(link)
        if parsed is None:
            raise YouTubeError("itu bukan link YouTube")
        kind, ident = parsed
        info = await asyncio.to_thread(self._extract, canonical_url(kind, ident), kind == "playlist")
        if kind == "playlist":
            tracks = []
            for entry in (info.get("entries") or [])[:limit]:
                if not entry or not entry.get("id"):
                    continue
                tracks.append(Track(
                    entry.get("title") or "Tanpa judul", int(entry.get("duration") or 0),
                    canonical_url("video", entry["id"]), requested_by,
                ))
            if not tracks:
                raise YouTubeError("playlist kosong atau privat")
            return tracks
        if info.get("is_live") or info.get("live_status") in {"is_live", "is_upcoming"}:
            raise YouTubeError("live stream YouTube belum didukung")
        track = Track(info.get("title") or "Tanpa judul", int(info.get("duration") or 0),
                      canonical_url("video", info.get("id") or ident), requested_by)
        audio = _audio_url(info)
        if audio:
            self._remember(track.url, audio)
        return [track]

    def _remember(self, track_url: str, audio: str) -> None:
        self._streams[track_url] = (audio, time.monotonic())
        while len(self._streams) > STREAM_CACHE_SIZE:
            self._streams.pop(next(iter(self._streams)))

    async def stream_url(self, track_url: str) -> str:
        """URL audio langsung. Diambil tepat sebelum diputar karena URL ini kedaluwarsa."""
        cached = self._streams.pop(track_url, None)
        if cached and time.monotonic() - cached[1] < STREAM_CACHE_SECONDS:
            return cached[0]
        info = await asyncio.to_thread(self._extract, track_url, False)
        url = _audio_url(info)
        if not url:
            raise YouTubeError("stream audio tidak ditemukan")
        return url


STREAM_CACHE_SECONDS = 20 * 60
STREAM_CACHE_SIZE = 20


def _audio_url(info: dict) -> str:
    url = info.get("url")
    if url:
        return url
    for fmt in reversed(info.get("formats") or []):
        if fmt.get("acodec") not in (None, "none") and fmt.get("url"):
            return fmt["url"]
    return ""


async def update_ytdlp() -> str:
    """Perbarui yt-dlp ke folder user. Berlaku setelah restart."""
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "pip", "install", "--user", "--upgrade", "--quiet", "yt-dlp[default]",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await proc.communicate()
    text = out.decode(errors="replace").strip()
    if proc.returncode != 0:
        raise RuntimeError(text[-500:] or "pip gagal")
    return text
