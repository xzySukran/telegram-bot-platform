"""Uji launcher dan perintah owner dari awal sampai akhir memakai Hydrogram tiruan.

Tidak ada koneksi jaringan; tes ini memastikan alur start, laporan grup log,
dan handler owner saling terhubung dengan benar.
"""

import asyncio
import importlib
import os
import signal
import sys
from pathlib import Path

import pytest
from conftest import SESSION, TOKENS

FAKES = str(Path(__file__).parent / "fakes")
OWNER = 123456789
LOG_CHAT = -1001473548000
PATCHED = ("hydrogram", "pyrogram", "pytgcalls", "botplatform.handlers", "botplatform.bots", "botplatform.launcher")


def _purge():
    for name in list(sys.modules):
        if any(name == p or name.startswith(p + ".") for p in PATCHED):
            del sys.modules[name]


@pytest.fixture
def fake_env(tmp_path, monkeypatch, common_env):
    saved_environ = dict(os.environ)
    _purge()
    sys.path.insert(0, FAKES)
    hydrogram = importlib.import_module("hydrogram")
    assert hydrogram.__file__.startswith(FAKES), "harus memakai Hydrogram tiruan"
    hydrogram.INSTANCES.clear()

    env_file = tmp_path / ".env"
    lines = {
        **common_env,
        "GUARD_BOT_TOKEN": TOKENS["guard"],
        "GUARD_BOT_TOKEN_2": "7000000009:AAZ" + "z" * 32,
        "STICKER_BOT_TOKEN": TOKENS["sticker"],
        "MUSIC_BOT_TOKEN": TOKENS["music"],
        "STRING_SESSION": SESSION,
    }
    env_file.write_text("".join(f"{k}={v}\n" for k, v in lines.items()), encoding="utf-8")
    for key in ("DYNO", "HEROKU_API_KEY", "HEROKU_APP_NAME", "FILESTORE_BOT_TOKEN", "FILESTORE_CHANNEL_ID"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("ENV_FILE", str(env_file))
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CONFIG_FILE", str(tmp_path / "config.yaml"))
    monkeypatch.setenv("YTDLP_AUTO_UPDATE", "false")
    monkeypatch.chdir(tmp_path)

    hydrogram.FAIL_SEND.clear()
    hydrogram.FAIL_SEND.add("sticker")  # bot stiker belum dimasukkan ke grup log
    try:
        yield hydrogram, env_file
    finally:
        sys.path.remove(FAKES)
        _purge()
        os.environ.clear()
        os.environ.update(saved_environ)


def test_launcher_end_to_end(fake_env):
    hydrogram, env_file = fake_env
    from botplatform import launcher
    from hydrogram.types import CallbackQuery, Message

    def client(name):
        return next(c for c in hydrogram.INSTANCES if c.name == name)

    async def wait_for_summary():
        for _ in range(200):
            for c in hydrogram.INSTANCES:
                if any("Platform bot menyala" in text for _, text in c.sent):
                    return c
            await asyncio.sleep(0.01)
        raise AssertionError("ringkasan tidak pernah dikirim")

    async def scenario():
        task = asyncio.create_task(launcher.run())
        sender = await wait_for_summary()
        summary = next(t for _, t in sender.sent if "Platform bot menyala" in t)
        guard = client("guard")

        # --- ringkasan start
        assert "Plan: Gratis (tidak berjalan di Heroku)." in summary
        assert "Aktif: Guard (@guard_bot), Music (@music_bot)." in summary
        assert "Stiker (gagal: tidak bisa mengirim ke BOTLOG_CHATID" in summary
        assert "Guard 2 (plan gratis hanya bisa 1 bot per kategori)" in summary
        assert "File Store (tidak diisi)" in summary
        assert (LOG_CHAT, "✅ Bot Guard terhubung.") in guard.sent
        assert client("music-assistant").started
        assert "pyrogram" in sys.modules  # akun asisten dibuat lewat pyrogram (kurigram)
        assert ("dialogs", 200) in client("music-assistant").actions  # cache peer diisi saat start
        assert not client("sticker").started  # dihentikan karena gagal kirim ke grup log
        assert not any(c.name == "guard-2" for c in hydrogram.INSTANCES)

        # --- /bots oleh owner
        msg = Message("/bots", OWNER, OWNER)
        await guard.dispatch(msg)
        text, keyboard = msg.replies[0]
        assert "[Guard]" in text and "Plan: Gratis" in text
        assert keyboard.inline_keyboard[0][0].text.startswith("\U0001F512 Tambah bot Guard")

        # --- /bots oleh orang lain diabaikan
        stranger = Message("/bots", 999, 999)
        await guard.dispatch(stranger)
        assert stranger.replies == []

        # --- tombol tambah bot terkunci
        query = CallbackQuery("addbot:guard", OWNER)
        await guard.dispatch(query)
        assert query.answers == [("Plan gratis hanya bisa 1 bot per kategori.", True)]

        # --- /setvar: nilai salah ditolak, pesan rahasia dihapus
        bad = Message("/setvar GUARD_BOT_TOKEN salah", OWNER, OWNER)
        await guard.dispatch(bad)
        assert bad.deleted
        assert "tidak disimpan" in bad.replies[0][0]

        good = Message("/setvar filestore_channel_id -1009876543000", OWNER, OWNER)
        await guard.dispatch(good)
        assert "FILESTORE_CHANNEL_ID disimpan: -1009876543000" in good.replies[0][0]
        assert "FILESTORE_CHANNEL_ID=-1009876543000" in env_file.read_text()

        extra = Message("/setvar GUARD_BOT_TOKEN_3 " + TOKENS["filestore"], OWNER, OWNER)
        await guard.dispatch(extra)
        assert "Plan gratis hanya bisa 1 bot per kategori" in extra.replies[0][0]

        # --- /id di grup oleh siapa pun
        in_group = Message("/id@guard_bot", -100555, 777, chat_type="supergroup")
        await guard.dispatch(in_group)
        assert in_group.replies[0][0].startswith("Chat ID: -100555")

        # --- /sudo lalu sudo boleh /bots tapi tidak /setvar
        add = Message("/sudo add 555", OWNER, OWNER)
        await guard.dispatch(add)
        assert "555 ditambahkan" in add.replies[0][0]
        by_sudo = Message("/bots", 555, 555)
        await guard.dispatch(by_sudo)
        assert by_sudo.replies
        sudo_setvar = Message("/setvar SUDO_USERS 1", 555, 555)
        await guard.dispatch(sudo_setvar)
        assert sudo_setvar.replies == []

        # --- /logs tidak membocorkan rahasia
        logs = Message("/logs", OWNER, OWNER)
        await guard.dispatch(logs)
        dumped = logs.replies[0][0] if logs.replies else "\n".join(t for _, t in guard.sent)
        for secret in (TOKENS["guard"], TOKENS["sticker"], SESSION, "0123456789abcdef0123456789abcdef"):
            assert secret not in dumped

        # --- /start dari modul kategori masing-masing
        for name, word in (("guard", "Bot Guard"), ("music", "Bot Music")):
            start = Message("/start", 999, 999)
            await client(name).dispatch(start)
            assert word in start.replies[0][0]

        # --- /update tanpa git memberi instruksi manual
        upd = Message("/update", OWNER, OWNER)
        await guard.dispatch(upd)
        assert "git pull" in upd.replies[0][0]

        os.kill(os.getpid(), signal.SIGTERM)
        assert await asyncio.wait_for(task, 5) == 0
        assert not guard.started

        # Tidak ada token yang terkirim ke Telegram dalam pesan apa pun.
        everything = "\n".join(t for c in hydrogram.INSTANCES for _, t in c.sent)
        for secret in (TOKENS["guard"], TOKENS["music"], SESSION):
            assert secret not in everything

    asyncio.run(scenario())


def test_launcher_refuses_to_start_without_common_vars(fake_env, monkeypatch):
    _, env_file = fake_env
    env_file.write_text("GUARD_BOT_TOKEN=" + TOKENS["guard"] + "\n", encoding="utf-8")
    for key in ("API_ID", "API_HASH", "OWNER_ID", "BOTLOG_CHATID"):
        monkeypatch.delenv(key, raising=False)
    from botplatform import launcher

    monkeypatch.setattr(launcher, "MISCONFIG_WAIT_SECONDS", 0)
    assert asyncio.run(launcher.run()) == 2


def test_health_port_open_even_when_config_is_wrong(fake_env, monkeypatch):
    import json
    import socket

    _, env_file = fake_env
    env_file.write_text("GUARD_BOT_TOKEN=" + TOKENS["guard"] + "\n", encoding="utf-8")
    for key in ("API_ID", "API_HASH", "OWNER_ID", "BOTLOG_CHATID"):
        monkeypatch.delenv(key, raising=False)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setenv("PORT", str(port))
    from botplatform import launcher

    monkeypatch.setattr(launcher, "MISCONFIG_WAIT_SECONDS", 0.5)

    async def scenario():
        task = asyncio.create_task(launcher.run())
        await asyncio.sleep(0.2)
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"GET / HTTP/1.1\r\n\r\n")
        raw = await reader.read()
        writer.close()
        state = json.loads(raw.split(b"\r\n\r\n", 1)[1])
        assert state["stage"] == "config_error"
        assert "API_ID kosong" in state["errors"]
        assert await task == 2

    asyncio.run(scenario())
