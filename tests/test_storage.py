import asyncio
import logging

from botplatform import envfile, settings
from botplatform.db import Database
from botplatform.logbuffer import RedactFilter, RingBuffer


def test_envfile_set_keeps_comments_and_order(tmp_path):
    path = tmp_path / ".env"
    path.write_text("# komentar\nAPI_ID=1\n\nGUARD_BOT_TOKEN=\n", encoding="utf-8")
    envfile.set_var(path, "GUARD_BOT_TOKEN", "abc:def")
    envfile.set_var(path, "SUDO_USERS", "1 2")
    text = path.read_text(encoding="utf-8")
    assert text.splitlines() == ["# komentar", "API_ID=1", "", "GUARD_BOT_TOKEN=abc:def", 'SUDO_USERS="1 2"']
    assert envfile.read(path) == {"API_ID": "1", "GUARD_BOT_TOKEN": "abc:def", "SUDO_USERS": "1 2"}
    assert (path.stat().st_mode & 0o777) == 0o600


def test_envfile_rejects_newlines(tmp_path):
    path = tmp_path / ".env"
    try:
        envfile.set_var(path, "API_ID", "1\nEVIL=1")
    except ValueError:
        pass
    else:
        raise AssertionError("baris baru harus ditolak")
    assert not path.exists()


def test_envfile_ignores_commented_assignment(tmp_path):
    path = tmp_path / ".env"
    path.write_text("# API_ID=999\nAPI_ID=1\n", encoding="utf-8")
    envfile.set_var(path, "API_ID", "2")
    assert path.read_text(encoding="utf-8") == "# API_ID=999\nAPI_ID=2\n"


def test_settings_defaults_and_override(tmp_path, caplog):
    path = tmp_path / "config.yaml"
    path.write_text("guard:\n  warn_limit: 5\n  antiflood: {messages: 3}\nmusic: 7\nunknown: 1\n")
    with caplog.at_level(logging.WARNING):
        data = settings.load(path)
    assert data["guard"]["warn_limit"] == 5
    assert data["guard"]["antiflood"] == {"messages": 3, "seconds": 10, "action": "mute", "duration": "10m"}
    assert data["music"]["queue_limit"] == 25  # nilai salah diabaikan
    assert "unknown" not in data
    assert settings.load(tmp_path / "tidak-ada.yaml") == settings.DEFAULTS
    assert settings.load(tmp_path) == settings.DEFAULTS  # folder, bukan file


def test_redact_filter_hides_secrets():
    redact = RedactFilter(["7000000000:AAHsecret-token-value"])
    ring = RingBuffer()
    ring.setFormatter(logging.Formatter("%(message)s"))
    ring.addFilter(redact)
    logger = logging.getLogger("test-redact")
    logger.handlers[:] = [ring]
    logger.propagate = False
    logger.error("login gagal dengan token %s", "7000000000:AAHsecret-token-value")
    try:
        raise RuntimeError("token 7000000000:AAHsecret-token-value ditolak")
    except RuntimeError:
        logger.exception("crash")
    joined = "\n".join(ring.tail())
    assert "secret-token" not in joined
    assert "***" in joined


def test_database_roundtrip(tmp_path):
    async def scenario():
        db = Database(tmp_path / "bot.db")
        await db.connect()
        await db.set("a", "1")
        assert await db.get("a") == "1"
        assert await db.get("b", "x") == "x"
        await db.add_sudo(5)
        await db.add_sudo(5)
        assert await db.list_sudo() == [5]
        assert await db.remove_sudo(5) is True
        assert await db.remove_sudo(5) is False
        await db.touch_chat("guard", -100)
        await db.touch_chat("guard", -100)
        assert await db.chats_of("guard") == [-100]
        await db.forget_chat("guard", -100)
        assert await db.chats_of("guard") == []
        await db.log_activity("guard", "start")
        rows = await db.recent_activity()
        assert rows[0][1:3] == ("guard", "start")
        await db.close()

    asyncio.run(scenario())


def test_health_server_answers_json():
    import json

    from botplatform import health

    async def scenario():
        server = await health.start(0, lambda: {"ok": True, "bots": {"guard": True}})
        port = server.sockets[0].getsockname()[1]
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"GET /healthz HTTP/1.1\r\nHost: x\r\n\r\n")
        await writer.drain()
        raw = await reader.read()
        writer.close()
        server.close()
        head, body = raw.split(b"\r\n\r\n", 1)
        assert head.startswith(b"HTTP/1.1 200 OK")
        assert json.loads(body) == {"ok": True, "bots": {"guard": True}}

    asyncio.run(scenario())
