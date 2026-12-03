"""Tes logika fitur keempat bot (tanpa library Telegram)."""

import asyncio
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from botplatform import config
from botplatform.botapi import BotAPIError, UploadFile, encode_multipart
from botplatform.bots.filestore import autodelete
from botplatform.bots.filestore.codes import ALPHABET, FileStore, extract_code, new_code
from botplatform.bots.guard.antiflood import FloodTracker
from botplatform.bots.guard.captcha import CaptchaBook
from botplatform.bots.guard.rules import GroupSettings, GuardStore, blacklist_hit, contains_link
from botplatform.bots.music.playqueue import ChatQueue, QueueFull, Queues
from botplatform.bots.music.youtube import Track, YouTubeBlocked, YouTubeError, explain, parse_link
from botplatform.bots.sticker import convert, packs
from botplatform.bots.sticker.audio import PairSessions
from botplatform.db import Database
from botplatform.utils import SlidingWindow, clock, human_duration, parse_duration

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
ROOT = Path(__file__).resolve().parents[1]


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def run(coro):
    return asyncio.run(coro)


async def make_db(tmp_path) -> Database:
    db = Database(tmp_path / "bot.db")
    await db.connect()
    return db


# ------------------------------------------------------------------ utils


def test_parse_and_format_durations():
    assert parse_duration("30s") == 30
    assert parse_duration("10m") == 600
    assert parse_duration("2h") == 7200
    assert parse_duration("1d") == 86400
    assert parse_duration("5") == 300
    with pytest.raises(ValueError):
        parse_duration("sebentar")
    assert human_duration(3660) == "1 jam 1 menit"
    assert clock(187) == "3:07" and clock(3723) == "1:02:03" and clock(0) == "?"


def test_sliding_window():
    now = Clock()
    window = SlidingWindow(2, 10, now=now)
    assert window.hit("a") and window.hit("a")
    assert not window.hit("a")
    now.t = 11
    assert window.hit("a")


# ------------------------------------------------------------------ stiker


@pytest.mark.skipif(not HAS_FFMPEG, reason="butuh ffmpeg")
def test_convert_image_and_video(tmp_path):
    Image.new("RGB", (1200, 300), "red").save(tmp_path / "wide.jpg")
    out = run(convert.image_to_sticker(tmp_path / "wide.jpg", tmp_path / "s1"))
    assert out.suffix == ".webp" and Image.open(out).size == (512, 128)

    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x1280:rate=60",
         "-f", "lavfi", "-i", "sine=frequency=440", "-t", "5", "-c:v", "libx264", "-c:a", "aac",
         "-shortest", str(tmp_path / "in.mp4")],
        check=True,
    )
    video = run(convert.video_to_sticker(tmp_path / "in.mp4", tmp_path / "s2"))
    info = run(convert.probe(video))
    dims = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height,codec_name",
         "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert dims.startswith("vp9,") and "512" in dims.split(",")[1:]
    assert info["duration"] <= 3.05 and not info["has_audio"]
    assert video.stat().st_size <= convert.VIDEO_MAX_BYTES

    audio = run(convert.extract_audio(tmp_path / "in.mp4", tmp_path / "a"))
    assert audio is not None and audio.suffix == ".ogg"
    assert run(convert.extract_audio(video, tmp_path / "b")) is None

    with pytest.raises(convert.ConvertError):
        run(convert.image_to_sticker(tmp_path / "in.mp4", tmp_path / "x"))


class FakePackAPI:
    def __init__(self, full_after: int | None = None, fail: str | None = None):
        self.sets: dict[str, int] = {}
        self.full_after = full_after
        self.fail = fail
        self.calls = []

    async def get_sticker_set(self, name):
        return {"name": name} if name in self.sets else None

    async def create_sticker_set(self, user_id, name, title, file, fmt, emoji):
        if self.fail:
            raise BotAPIError("createNewStickerSet", self.fail)
        self.calls.append(("create", name, title, fmt, emoji))
        self.sets[name] = 1

    async def add_sticker(self, user_id, name, file, fmt, emoji):
        if self.full_after is not None and self.sets[name] >= self.full_after:
            raise BotAPIError("addStickerToSet", "Bad Request: STICKERS_TOO_MUCH")
        self.calls.append(("add", name))
        self.sets[name] += 1


def test_packs_create_add_and_overflow(tmp_path):
    async def scenario():
        db = await make_db(tmp_path)
        await packs.ensure_schema(db)
        api = FakePackAPI(full_after=2)
        kw = dict(bot_key="sticker", bot_username="stik_bot", user_id=7, first_name="Ani",
                  file=tmp_path / "x.webp", fmt="static", emoji="\U0001F642")
        r1 = await packs.add_to_user_pack(api, db, **kw)
        r2 = await packs.add_to_user_pack(api, db, **kw)
        r3 = await packs.add_to_user_pack(api, db, **kw)  # pack 1 penuh di Telegram -> pack 2
        assert (r1.name, r1.created) == ("u7_by_stik_bot", True)
        assert (r2.name, r2.created) == ("u7_by_stik_bot", False)
        assert (r3.name, r3.created) == ("u7_2_by_stik_bot", True)
        assert r3.link == "https://t.me/addstickers/u7_2_by_stik_bot"
        assert api.calls[0] == ("create", "u7_by_stik_bot", "Stiker Ani", "static", "\U0001F642")
        rows = await packs.user_packs(db, "sticker", 7)
        assert [name for name, _ in rows] == ["u7_by_stik_bot", "u7_2_by_stik_bot"]

        with pytest.raises(packs.PackError, match="tekan Start"):
            await packs.add_to_user_pack(FakePackAPI(fail="Bad Request: PEER_ID_INVALID"), db,
                                         **{**kw, "user_id": 8})
        await db.close()

    run(scenario())


def test_pack_name_rules():
    name = packs.pack_name(123456789, "a" * 32, 2)
    assert name == "u123456789_2_by_" + "a" * 32 and len(name) <= 64 and name[0].isalpha()


def test_pair_sessions():
    now = Clock()
    s = PairSessions(ttl=600, now=now)
    assert s.take("b", 1) == (None, None)
    s.remember("b", 1, "image", "IMG")
    assert s.take("b", 1) == ("IMG", None)  # belum lengkap -> tetap tersimpan
    s.remember("b", 1, "audio", "AUD")
    s.remember("b", 2, "audio", "LAIN")
    assert s.take("b", 1) == ("IMG", "AUD")
    assert s.take("b", 1) == (None, None)  # sudah terpakai
    s.remember("b", 3, "image", "OLD")
    now.t = 601
    s.remember("b", 3, "audio", "NEW")
    assert s.take("b", 3) == (None, "NEW")  # gambar lama kedaluwarsa


def test_multipart_encoding(tmp_path):
    f = tmp_path / "s.webp"
    f.write_bytes(b"WEBPDATA")
    body, ctype = encode_multipart({"user_id": 5, "sticker": {"format": "static"}, "skip": None},
                                   [UploadFile("sticker0", f)])
    assert ctype.startswith("multipart/form-data; boundary=")
    assert b'name="user_id"\r\n\r\n5' in body
    assert b'"format": "static"' in body
    assert b'filename="s.webp"' in body and b"WEBPDATA" in body
    assert b"skip" not in body


# ------------------------------------------------------------------ file store


def test_codes():
    code = new_code(12)
    assert len(code) == 12 and set(code) <= set(ALPHABET)
    assert len({new_code() for _ in range(200)}) == 200
    assert extract_code("https://t.me/fs_bot?start=Abc_-123XYZ") == "Abc_-123XYZ"
    assert extract_code("/start Abc_-123XYZ") == "Abc_-123XYZ"
    assert extract_code("Abc_-123XYZ") == "Abc_-123XYZ"
    assert extract_code("ada spasi") is None


def test_filestore_storage_and_autodelete(tmp_path):
    class FakeClient:
        def __init__(self):
            self.deleted = []

        async def delete_messages(self, chat_id, ids):
            self.deleted.append((chat_id, sorted(ids)))

    async def scenario():
        db = await make_db(tmp_path)
        store = FileStore(db, "filestore")
        await store.setup()
        code = await store.create(-1009, [11, 12], uploader=5)
        link = await store.get(code)
        assert link.message_ids == [11, 12] and link.channel_id == -1009 and not link.revoked
        assert await FileStore(db, "filestore-2").get(code) is None  # bot lain tidak bisa membaca
        await store.count_hit(code)
        stats = await store.stats()
        assert stats["links"] == 1 and stats["files"] == 2 and stats["hits"] == 1
        assert await store.revoke(code) is True
        assert await store.revoke(code) is False
        assert (await store.get(code)).revoked

        await store.schedule_delete(77, [1, 2], delete_at=100)
        await store.schedule_delete(78, [3], delete_at=500)
        client = FakeClient()
        assert await autodelete.run_once(client, store, now=200) == 2
        assert client.deleted == [(77, [1, 2])]
        assert await autodelete.run_once(client, store, now=200) == 0
        assert await autodelete.run_once(client, store, now=600) == 1
        await db.close()

    run(scenario())


# ------------------------------------------------------------------ guard


@pytest.mark.parametrize("text", [
    "cek https://example.com", "www.situs.net", "t.me/joinchat/abc", "beli di toko.shop sekarang", "tg://resolve",
])
def test_links_detected(text):
    assert contains_link(text)


@pytest.mark.parametrize("text", ["halo semua", "jam 10.30 ya", "skor 3.5 dari 5", "email.saja"])
def test_plain_text_not_link(text):
    assert not contains_link(text)


def test_link_entities_detected():
    assert contains_link("klik di sini", ["text_link"])


def test_blacklist_word_boundaries():
    words = ["judi", "slot gacor"]
    assert blacklist_hit("Ayo JUDI online", words) == "judi"
    assert blacklist_hit("info slot gacor hari ini", words) == "slot gacor"
    assert blacklist_hit("perjudian", words) is None


def test_group_settings_defaults_and_merge():
    cfg = {"antiflood": {"messages": 4, "seconds": 5, "action": "kick", "duration": "1h"},
           "captcha": {"timeout": "2m", "action": "ban"}, "warn_limit": 2}
    s = GroupSettings.from_defaults(cfg)
    assert (s.flood_messages, s.flood_seconds, s.flood_action, s.flood_duration) == (4, 5, "kick", 3600)
    assert (s.captcha_timeout, s.captcha_action, s.warn_limit) == (120, "ban", 2)
    merged = s.merged('{"antilink": false, "blacklist": ["x"], "tidak_dikenal": 1}')
    assert merged.antilink is False and merged.blacklist == ["x"] and merged.flood_messages == 4


def test_guard_store(tmp_path):
    async def scenario():
        db = await make_db(tmp_path)
        store = GuardStore(db, "guard", GroupSettings())
        await store.setup()
        s = await store.settings(-100)
        s.antilink = False
        s.blacklist.append("spam")
        await store.save(-100, s)
        fresh = GuardStore(db, "guard", GroupSettings())
        assert (await fresh.settings(-100)).blacklist == ["spam"]
        assert (await fresh.settings(-200)).antilink is True  # grup lain tetap bawaan
        assert await store.add_warn(-100, 5) == 1
        assert await store.add_warn(-100, 5) == 2
        assert await store.remove_warn(-100, 5) == 1
        await store.reset_warns(-100, 5)
        assert await store.warns(-100, 5) == 0
        await store.gban(9, "penipu", by=1)
        assert await store.is_gbanned(9) == "penipu"
        assert await store.ungban(9) is True
        assert await store.is_gbanned(9) is None
        await db.close()

    run(scenario())


def test_flood_tracker_per_chat():
    now = Clock()
    flood = FloodTracker(now=now)
    assert all(flood.hit(-1, 5, 3, 10) for _ in range(3))
    assert not flood.hit(-1, 5, 3, 10)
    assert flood.hit(-2, 5, 3, 10)  # grup lain terpisah
    flood.reset(-1, 5)
    assert flood.hit(-1, 5, 3, 10)


def test_captcha_timeout_and_solve():
    async def scenario():
        book = CaptchaBook()
        expired = []

        async def on_timeout(p):
            expired.append(p.user_id)

        book.add(-1, 5, 100, 0.05, on_timeout)
        book.add(-1, 6, 101, 0.05, on_timeout)
        assert book.solve(-1, 6).message_id == 101
        await asyncio.sleep(0.15)
        assert expired == [5]
        assert (-1, 5) not in book and book.solve(-1, 5) is None

    run(scenario())


# ------------------------------------------------------------------ music


@pytest.mark.parametrize(("text", "expected"), [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10", ("video", "dQw4w9WgXcQ")),
    ("youtu.be/dQw4w9WgXcQ", ("video", "dQw4w9WgXcQ")),
    ("https://music.youtube.com/watch?v=abc123", ("video", "abc123")),
    ("https://youtube.com/shorts/xyz987", ("video", "xyz987")),
    ("https://www.youtube.com/playlist?list=PL123", ("playlist", "PL123")),
    ("https://vimeo.com/123", None),
    ("lagu galau", None),
    ("https://www.youtube.com/@channel", None),
])
def test_parse_youtube_link(text, expected):
    assert parse_link(text) == expected


def test_youtube_error_mapping():
    assert isinstance(explain(Exception("ERROR: Sign in to confirm you're not a bot")), YouTubeBlocked)
    assert "privat" in str(explain(Exception("Private video")))
    assert type(explain(Exception("aneh"))) is YouTubeError


def test_chat_queue():
    q = ChatQueue(limit=3)
    a, b, c, d = (Track(n, 60, f"u{n}") for n in "abcd")
    assert q.add(a) == 0
    assert q.next() is a and q.playing
    assert q.add(b) == 1 and q.add(c) == 2
    with pytest.raises(QueueFull):
        q.add(d)
    q.loop = True
    assert q.next() is a  # mode ulang
    assert q.next(skip=True) is b
    q.loop = False
    assert q.next() is c and q.next() is None and not q.playing

    queues = Queues(limit=5)
    queues.get(-1).add(a)
    queues.get(-1).next()
    queues.get(-2)
    assert queues.active_chats() == [-1]


# ------------------------------------------------------------------ deploy


def test_terraform_env_covers_config_vars():
    main = (ROOT / "deploy/oracle/main.tf").read_text()
    env_block = main[main.index("env = {"):main.index("}", main.index("env = {"))]
    keys = set(re.findall(r"^\s*([A-Z_]+)\s*=", env_block, re.M))
    paid_only = {"DATABASE_URL", "HEROKU_API_KEY", "HEROKU_APP_NAME"}
    assert keys == {v.name for v in config.VARS} - paid_only


def test_flood_seconds_accepts_number_or_duration():
    assert GroupSettings.from_defaults({"antiflood": {"seconds": 10}}).flood_seconds == 10
    assert GroupSettings.from_defaults({"antiflood": {"seconds": "15s"}}).flood_seconds == 15
    assert GroupSettings.from_defaults({"antiflood": {"seconds": "1m"}}).flood_seconds == 60
