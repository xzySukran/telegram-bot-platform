"""Alur keempat bot dari awal sampai akhir dengan Hydrogram dan py-tgcalls tiruan."""

import asyncio
import importlib
import os
import sys
from pathlib import Path

import pytest
from conftest import SESSION, TOKENS
from PIL import Image

FAKES = str(Path(__file__).parent / "fakes")
OWNER = 123456789
USER = 555
GROUP = -100777
CHANNEL = -1009876543000
PATCHED = ("hydrogram", "pyrogram", "pytgcalls", "botplatform.handlers", "botplatform.bots", "botplatform.launcher")


def _purge():
    for name in list(sys.modules):
        if any(name == p or name.startswith(p + ".") for p in PATCHED):
            del sys.modules[name]


@pytest.fixture
def platform_env(tmp_path, monkeypatch, common_env):
    saved = dict(os.environ)
    _purge()
    sys.path.insert(0, FAKES)
    hydrogram = importlib.import_module("hydrogram")
    pytgcalls = importlib.import_module("pytgcalls")
    assert hydrogram.__file__.startswith(FAKES) and pytgcalls.__file__.startswith(FAKES)
    for registry in (hydrogram.INSTANCES, pytgcalls.INSTANCES):
        registry.clear()
    hydrogram.FAIL_SEND.clear()
    hydrogram.MEMBERS.clear()

    env = {
        **common_env,
        "GUARD_BOT_TOKEN": TOKENS["guard"],
        "STICKER_BOT_TOKEN": TOKENS["sticker"],
        "MUSIC_BOT_TOKEN": TOKENS["music"],
        "STRING_SESSION": SESSION,
        "FILESTORE_BOT_TOKEN": TOKENS["filestore"],
        "FILESTORE_CHANNEL_ID": str(CHANNEL),
        "FILESTORE_FORCE_SUB": "@kanalku",
        "FILESTORE_AUTO_DELETE": "30",
    }
    env_file = tmp_path / ".env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in env.items()), encoding="utf-8")
    for key in list(os.environ):
        if key.endswith("_TOKEN") or key in {"DYNO", "STRING_SESSION"} or key.startswith("FILESTORE_"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("ENV_FILE", str(env_file))
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CONFIG_FILE", str(tmp_path / "config.yaml"))
    monkeypatch.setenv("YTDLP_AUTO_UPDATE", "false")
    monkeypatch.chdir(tmp_path)
    try:
        yield hydrogram, pytgcalls, tmp_path
    finally:
        sys.path.remove(FAKES)
        _purge()
        os.environ.clear()
        os.environ.update(saved)


def run_platform(scenario):
    """Jalankan launcher, tunggu semua bot siap, jalankan skenario, lalu hentikan."""
    from botplatform import launcher

    captured = {}
    real_platform = launcher.Platform

    def capture(*args, **kwargs):
        captured["platform"] = real_platform(*args, **kwargs)
        return captured["platform"]

    launcher.Platform = capture

    async def main():
        task = asyncio.create_task(launcher.run())
        for _ in range(300):
            platform = captured.get("platform")
            if platform and len(platform.statuses) == 4:
                break
            await asyncio.sleep(0.01)
        platform = captured["platform"]
        await asyncio.sleep(0.05)
        try:
            await scenario(platform)
        finally:
            platform.stop_event.set()
            assert await asyncio.wait_for(task, 5) == 0

    try:
        asyncio.run(main())
    finally:
        launcher.Platform = real_platform


def client(hydrogram, name):
    return next(c for c in hydrogram.INSTANCES if c.name == name)


# ------------------------------------------------------------------ File Store


def test_filestore_flow(platform_env):
    hydrogram, _, _ = platform_env
    from hydrogram.types import CallbackQuery, Message

    async def scenario(platform):
        assert all(s.running for s in platform.statuses.values()), platform.statuses
        bot = client(hydrogram, "filestore")

        upload = Message(None, OWNER, OWNER, client=bot, message_id=7, photo=True)
        await bot.dispatch(upload)
        assert ("copy_from_user", CHANNEL, 7) in bot.actions
        text, markup = upload.replies[0]
        link = text.split("Link: ")[1].split("\n")[0]
        code = link.split("start=")[1]
        assert link.startswith("https://t.me/filestore_bot?start=") and len(code) == 12
        assert markup.inline_keyboard[0][0].url.startswith("https://t.me/share/url?url=")

        stranger_upload = Message(None, USER, USER, client=bot, photo=True)
        await bot.dispatch(stranger_upload)
        assert "Hanya owner" in stranger_upload.replies[0][0]

        # Belum bergabung ke channel force-sub -> tombol Gabung + Coba lagi
        hydrogram.MEMBERS[("@kanalku", USER)] = "left"
        opened = Message(f"/start {code}", USER, USER, client=bot)
        await bot.dispatch(opened)
        prompt, buttons = opened.replies[0]
        assert "Gabung ke channel" in prompt
        assert buttons.inline_keyboard[0][0].url == "https://t.me/kanalku"
        assert buttons.inline_keyboard[1][0].callback_data == f"fs:retry:{code}"

        # Sudah bergabung -> Coba lagi mengirim file + pemberitahuan auto-delete
        hydrogram.MEMBERS[("@kanalku", USER)] = "member"
        query = CallbackQuery(f"fs:retry:{code}", USER, message=Message("", USER, client=bot))
        await bot.dispatch(query)
        assert ("copy", USER, CHANNEL, 10007) in bot.actions
        assert query.answers[-1] == ("Terkirim.", False)
        assert any("dihapus otomatis dalam 30 menit" in t for c, t in bot.sent if c == USER)

        # Batch
        await bot.dispatch(Message("/batch", OWNER, OWNER, client=bot))
        for mid in (21, 22):
            await bot.dispatch(Message(None, OWNER, OWNER, client=bot, message_id=mid, document=True))
        done = Message("/done", OWNER, OWNER, client=bot)
        await bot.dispatch(done)
        assert done.replies[0][0].startswith("2 file tersimpan")

        # Revoke
        revoke = Message(f"/revoke {link}", OWNER, OWNER, client=bot)
        await bot.dispatch(revoke)
        assert "dimatikan" in revoke.replies[0][0]
        again = Message(f"/start {code}", USER, USER, client=bot)
        await bot.dispatch(again)
        assert again.replies[0][0] == "Link tidak berlaku."

        stats = Message("/stats", OWNER, OWNER, client=bot)
        await bot.dispatch(stats)
        assert "Link: 2 (dimatikan: 1)" in stats.replies[0][0]

    run_platform(scenario)


# ------------------------------------------------------------------ Guard


def test_guard_flow(platform_env):
    hydrogram, _, _ = platform_env
    from hydrogram.types import CallbackQuery, Message

    async def scenario(platform):
        bot = client(hydrogram, "guard")
        hydrogram.MEMBERS[(GROUP, 600)] = "administrator"

        spam = Message("promo https://judi.example", GROUP, USER, chat_type="supergroup", client=bot)
        await bot.dispatch(spam)
        assert spam.deleted
        assert any("link tidak diizinkan" in t for c, t in bot.sent if c == GROUP)

        admin_link = Message("baca https://docs.example", GROUP, 600, chat_type="supergroup", client=bot)
        await bot.dispatch(admin_link)
        assert not admin_link.deleted

        # Flood: batas bawaan 6 pesan / 10 detik
        msgs = [Message(f"halo {i}", GROUP, 556, chat_type="supergroup", client=bot) for i in range(7)]
        for m in msgs:
            await bot.dispatch(m)
        assert not msgs[5].deleted and msgs[6].deleted
        assert ("restrict", GROUP, 556, None) == bot.actions[-1][:4]

        # Captcha anggota baru
        from types import SimpleNamespace
        newbie = SimpleNamespace(id=700, first_name="Baru", is_bot=False)
        join = Message(None, GROUP, 700, chat_type="supergroup", client=bot, new_chat_members=[newbie])
        await bot.dispatch(join)
        assert ("restrict", GROUP, 700, None) in [a[:4] for a in bot.actions]
        wrong = CallbackQuery(f"cap:{GROUP}:700", 701, message=Message("", GROUP, client=bot))
        await bot.dispatch(wrong)
        assert wrong.answers == [("Tombol ini bukan untukmu.", True)]
        right = CallbackQuery(f"cap:{GROUP}:700", 700, message=Message("", GROUP, client=bot))
        await bot.dispatch(right)
        assert right.answers[0][0].startswith("Terverifikasi")
        assert ("restrict", GROUP, 700, True) in [a[:4] for a in bot.actions]

        # Warn sampai ban (batas bawaan 3)
        target = Message("ups", GROUP, 800, chat_type="supergroup", client=bot)
        for _ in range(3):
            warn = Message("/warn spam", GROUP, 600, chat_type="supergroup", client=bot, reply_to=target)
            await bot.dispatch(warn)
        assert "di-ban" in warn.replies[0][0]
        assert ("ban", GROUP, 800) in bot.actions

        # Anggota biasa tidak bisa /ban
        nope = Message("/ban", GROUP, USER, chat_type="supergroup", client=bot, reply_to=target)
        await bot.dispatch(nope)
        assert nope.replies == []

        # /settings: matikan anti-link lewat tombol
        settings = Message("/settings", GROUP, 600, chat_type="supergroup", client=bot)
        await bot.dispatch(settings)
        assert "Anti-link: aktif" in settings.replies[0][0]
        panel = Message("", GROUP, client=bot)
        toggle = CallbackQuery("gs:antilink", 600, message=panel)
        await bot.dispatch(toggle)
        assert "Anti-link: mati" in panel.edits[-1]
        allowed = Message("lihat https://boleh.example", GROUP, 900, chat_type="supergroup", client=bot)
        await bot.dispatch(allowed)
        assert not allowed.deleted

        # Kata terlarang
        await bot.dispatch(Message("/blacklist add judi", GROUP, 600, chat_type="supergroup", client=bot))
        bad = Message("ayo judi", GROUP, 901, chat_type="supergroup", client=bot)
        await bot.dispatch(bad)
        assert bad.deleted

        # gban oleh owner berlaku di grup yang dijaga
        gban = Message("/gban 902 penipu", OWNER, OWNER, client=bot)
        await bot.dispatch(gban)
        assert "di-ban global" in gban.replies[0][0]
        assert ("ban", GROUP, 902) in bot.actions

    run_platform(scenario)


# ------------------------------------------------------------------ Stiker


def test_sticker_flow(platform_env):
    hydrogram, _, tmp_path = platform_env
    from hydrogram.types import Message

    image = tmp_path / "foto.png"
    Image.new("RGBA", (800, 400), (255, 0, 0, 255)).save(image)

    async def scenario(platform):
        bot = client(hydrogram, "sticker")
        photo = Message(None, USER, USER, client=bot, photo=True, media_path=str(image))
        cmd = Message("/stiker", USER, USER, client=bot, reply_to=photo)
        await bot.dispatch(cmd)
        kind, chat, path = bot.actions[-1]
        assert (kind, chat) == ("sticker", USER) and path.endswith(".webp")

        empty = Message("/stiker", USER, USER, client=bot)
        await bot.dispatch(empty)
        assert "Reply gambar" in empty.replies[0][0]

        # /addstiker: gambar dan audio terpisah
        await bot.dispatch(Message(None, USER, USER, client=bot, message_id=31, photo=True, media_path=str(image)))
        half = Message("/addstiker", USER, USER, client=bot)
        await bot.dispatch(half)
        assert "kirim audionya" in half.replies[0][0]
        await bot.dispatch(Message(None, USER, USER, client=bot, message_id=31, photo=True, media_path=str(image)))
        await bot.dispatch(Message(None, USER, USER, client=bot, message_id=32, voice=True))
        await bot.dispatch(Message("/addstiker", USER, USER, client=bot))
        assert bot.actions[-2][0] == "sticker"
        assert bot.actions[-1] == ("copy", USER, USER, 32)

    run_platform(scenario)


# ------------------------------------------------------------------ Music


def test_music_flow(platform_env, monkeypatch):
    hydrogram, pytgcalls, _ = platform_env
    from hydrogram.types import Message

    from botplatform.bots.music import youtube

    async def fake_resolve(self, link, limit, requested_by=0):
        ident = youtube.parse_link(link)[1]
        return [youtube.Track(f"Lagu {ident}", 200, youtube.canonical_url("video", ident), requested_by)]

    async def fake_stream(self, url):
        return url + "&audio"

    monkeypatch.setattr(youtube.YouTube, "resolve", fake_resolve)
    monkeypatch.setattr(youtube.YouTube, "stream_url", fake_stream)

    async def scenario(platform):
        bot = client(hydrogram, "music")
        calls = pytgcalls.INSTANCES[0]
        hydrogram.MEMBERS[(GROUP, 600)] = "administrator"
        hydrogram.MEMBERS[(GROUP, 42)] = "absent"  # akun asisten belum ada di grup

        first = Message("/play https://youtu.be/aaa", GROUP, USER, chat_type="supergroup", client=bot)
        await bot.dispatch(first)
        assistant = client(hydrogram, "music-assistant")
        assert ("join", f"https://t.me/+invite{abs(GROUP)}") in assistant.actions
        assert ("play", GROUP, "https://www.youtube.com/watch?v=aaa&audio") in calls.calls
        assert any(t.startswith("Sedang diputar: Lagu aaa (3:20)") for c, t in bot.sent if c == GROUP)

        second = Message("/play https://youtu.be/bbb", GROUP, USER, chat_type="supergroup", client=bot)
        await bot.dispatch(second)
        assert second.replies  # pesan status dibuat
        queue = Message("/queue", GROUP, USER, chat_type="supergroup", client=bot)
        await bot.dispatch(queue)
        assert "1. Lagu bbb" in queue.replies[0][0]

        bad = Message("/play lagu galau", GROUP, USER, chat_type="supergroup", client=bot)
        await bot.dispatch(bad)
        assert "link YouTube" in bad.replies[0][0]

        not_admin = Message("/skip", GROUP, USER, chat_type="supergroup", client=bot)
        await bot.dispatch(not_admin)
        assert not_admin.replies[0][0] == "Hanya admin grup."

        await calls.end_stream(GROUP)  # lagu pertama selesai -> lanjut ke berikutnya
        assert calls.calls[-1] == ("play", GROUP, "https://www.youtube.com/watch?v=bbb&audio")

        stop = Message("/stop", GROUP, 600, chat_type="supergroup", client=bot)
        await bot.dispatch(stop)
        assert ("leave", GROUP) in calls.calls
        assert "dihentikan" in stop.replies[0][0]

        # Channel lewat chat pribadi oleh owner
        cplay = Message(f"/cplay {CHANNEL} https://youtu.be/ccc", OWNER, OWNER, client=bot)
        await bot.dispatch(cplay)
        assert ("play", CHANNEL, "https://www.youtube.com/watch?v=ccc&audio") in calls.calls

    run_platform(scenario)
