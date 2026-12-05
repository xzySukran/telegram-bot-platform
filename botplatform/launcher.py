# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Launcher: baca Config Vars, tentukan plan dan bot aktif, nyalakan semua bot."""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
from pathlib import Path

from dotenv import load_dotenv

from . import __version__, activation, config, logbuffer, report, settings
from .context import Platform
from .db import Database
from .plan import detect_plan

log = logging.getLogger("botplatform")

ASSISTANT_LOGIN_ATTEMPTS = 3
ASSISTANT_RETRY_SECONDS = 15
# Sesi akun asisten rusak/dicabut: percuma dicoba ulang.
PERMANENT_SESSION_ERRORS = ("AUTH_KEY_UNREGISTERED", "AUTH_KEY_DUPLICATED", "SESSION_REVOKED",
                            "SESSION_EXPIRED", "USER_DEACTIVATED", "AUTH_KEY_INVALID")

# Saat Config Vars umum belum benar, tunggu sebelum keluar agar restart
# otomatis Docker tidak berputar cepat dan membanjiri log.
MISCONFIG_WAIT_SECONDS = 300


def _paths() -> tuple[Path, Path, Path]:
    env_path = Path(os.environ.get("ENV_FILE", ".env"))
    config_path = Path(os.environ.get("CONFIG_FILE", "config/config.yaml"))
    data_dir = Path(os.environ.get("DATA_DIR", "data"))
    return env_path, config_path, data_dir


async def _start_bot(platform: Platform, spec: activation.BotSpec) -> report.BotStatus:
    from hydrogram import Client

    from .bots import register as register_features
    from .handlers import common, owner

    api_id = int(config.get(platform.env, "API_ID"))
    api_hash = config.get(platform.env, "API_HASH")
    status = report.BotStatus(key=spec.key, title=spec.title, running=False)

    app = Client(
        name=spec.key,
        api_id=api_id,
        api_hash=api_hash,
        bot_token=spec.token,
        in_memory=True,
        workdir=str(platform.data_dir),
    )
    common.register(app, platform, spec.key)
    owner.register(app, platform, spec.key)
    register_features(app, platform, spec)

    try:
        await app.start()
    except Exception as exc:
        status.error = f"login gagal: {platform.redact.redact(str(exc))}"
        return status

    try:
        me = await app.get_me()
        status.username = me.username or ""
        await app.send_message(platform.log_chat, f"✅ Bot {spec.title} terhubung.")
    except Exception as exc:
        status.error = (
            "tidak bisa mengirim ke BOTLOG_CHATID; pastikan bot sudah dimasukkan ke grup log "
            f"sebagai admin ({platform.redact.redact(str(exc))})"
        )
        await _safe_stop(app)
        return status

    if spec.category == "music":
        # py-tgcalls hanya menerima client Pyrogram atau Telethon (Hydrogram ditolak dengan
        # "Invalid MTProto Client"), jadi akun asisten memakai Kurigram (fork Pyrogram,
        # di-import sebagai "pyrogram"). Format STRING_SESSION Hydrogram dan Pyrogram sama.
        # Update tidak dimatikan: py-tgcalls butuh update voice chat dari akun asisten.
        try:
            from pyrogram import Client as AssistantClient
        except ImportError:
            status.error = "paket kurigram (pyrogram) belum terpasang; lihat requirements-music.txt"
            await _safe_stop(app)
            return status
        if os.environ.get("MUSIC_DEBUG", "").lower() == "true":
            for name in ("pyrogram", "pytgcalls", "ntgcalls"):
                logging.getLogger(name).setLevel(logging.DEBUG)
        error = None
        for attempt in range(1, ASSISTANT_LOGIN_ATTEMPTS + 1):
            assistant = AssistantClient(
                name=f"{spec.key}-assistant",
                api_id=api_id,
                api_hash=api_hash,
                session_string=spec.values["STRING_SESSION"],
                in_memory=True,
                workdir=str(platform.data_dir),
            )
            try:
                await assistant.start()
                who = await assistant.get_me()
                log.info("akun asisten %s login sebagai %s", spec.key, who.id)
                if platform.is_owner(who.id):
                    # Satu akun tidak bisa mendengar suaranya sendiri di obrolan suara, dan
                    # membuka obrolan suara dari HP/PC owner akan menendang sesi asisten.
                    warning = ("⚠️ STRING_SESSION Bot Music memakai akun OWNER sendiri. Lagu tidak akan "
                               "terdengar olehmu. Buat STRING_SESSION dari akun Telegram kedua.")
                    log.warning(warning)
                    try:
                        await app.send_message(platform.log_chat, warning)
                    except Exception:
                        pass
                platform.assistants[spec.key] = assistant
                error = None
                break
            except Exception as exc:
                error = platform.redact.redact(str(exc))
                await _safe_stop(assistant)
                permanent = any(code in error.upper() for code in PERMANENT_SESSION_ERRORS)
                if permanent or attempt == ASSISTANT_LOGIN_ATTEMPTS:
                    break
                log.warning("akun asisten gagal login (percobaan %d): %s; coba lagi", attempt, error)
                await asyncio.sleep(ASSISTANT_RETRY_SECONDS)
        if error is not None:
            hint = ""
            if any(code in error.upper() for code in PERMANENT_SESSION_ERRORS):
                hint = " STRING_SESSION tidak berlaku lagi; buat ulang dengan gen_session.py."
            status.error = f"akun asisten gagal login: {error}.{hint}"
            await _safe_stop(app)
            return status

    for hook in platform.startup_hooks.get(spec.key, []):
        try:
            await hook()
        except Exception as exc:
            log.exception("persiapan %s gagal", spec.title)
            status.error = f"persiapan fitur gagal: {platform.redact.redact(str(exc))}"
            await _safe_stop(app)
            assistant = platform.assistants.pop(spec.key, None)
            if assistant is not None:
                await _safe_stop(assistant)
            return status

    platform.clients[spec.key] = app
    status.running = True
    return status


async def _safe_stop(client) -> None:
    try:
        await client.stop()
    except Exception:
        log.debug("client sudah berhenti", exc_info=True)


async def _send_summary(platform: Platform) -> None:
    text = report.startup_summary(platform.plan, platform.activation, list(platform.statuses.values()))
    log.info("ringkasan start:\n%s", text)
    for client in platform.clients.values():
        try:
            await client.send_message(platform.log_chat, text)
            return
        except Exception:
            log.exception("gagal mengirim ringkasan ke grup log")


async def run() -> int:
    env_path, config_path, data_dir = _paths()
    if env_path.is_dir():
        logbuffer.setup()
        log.error(
            "%s adalah folder, bukan file. Docker membuatnya otomatis karena .env belum ada. "
            "Hapus folder itu, jalankan python setup.py, lalu start ulang.", env_path,
        )
        await asyncio.sleep(MISCONFIG_WAIT_SECONDS)
        return 2
    load_dotenv(env_path, override=True)
    env = dict(os.environ)

    redact, ring = logbuffer.setup(config.secret_values(env))
    log.info("botplatform %s mulai", __version__)

    # Health check (hosting container seperti Back4app) dibuka paling awal, agar
    # deploy tetap lolos walau Config Vars salah dan pesan galatnya bisa dibaca di log.
    health_state: dict = {"ok": True, "stage": "starting", "errors": [], "bots": {}}
    health_server = None
    port = config.get(env, "PORT")
    if port.isdigit():
        from . import health

        health_server = await health.start(int(port), lambda: health_state)

    plan = detect_plan(env)
    act = activation.resolve(env, plan.plan)
    if not act.ok:
        log.error(report.missing_common_message(act))
        health_state.update(stage="config_error", errors=act.common_errors)
        await asyncio.sleep(MISCONFIG_WAIT_SECONDS)
        if health_server is not None:
            health_server.close()
        return 2

    db = Database(data_dir / "bot.db")
    await db.connect()

    platform = Platform(
        env=env,
        env_path=env_path,
        data_dir=data_dir,
        settings=settings.load(config_path),
        plan=plan,
        activation=act,
        db=db,
        redact=redact,
        ring=ring,
    )
    await platform.load_sudo()


    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, platform.stop_event.set)
        except NotImplementedError:  # Windows
            pass

    for warning in act.common_warnings:
        log.warning(warning)
    for skipped in act.skipped:
        (log.warning if skipped.warn else log.info)("%s tidak dijalankan: %s", skipped.title, skipped.reason)

    for spec in act.bots:
        platform.specs[spec.key] = spec
        status = await _start_bot(platform, spec)
        platform.statuses[spec.key] = status
        if status.running:
            log.info("%s aktif sebagai @%s", spec.title, status.username)
            await db.log_activity(spec.key, "start")
        else:
            log.error("%s gagal: %s", spec.title, status.error)
            await db.log_activity(spec.key, "start_failed", status.error)

    await _send_summary(platform)
    health_state.update(
        stage="running",
        plan=plan.plan.value,
        bots={key: s.running for key, s in platform.statuses.items()},
    )

    if not platform.clients:
        log.error("tidak ada bot yang berjalan; periksa Config Vars lalu jalankan ulang")

    await platform.stop_event.wait()
    log.info("berhenti...")
    if health_server is not None:
        health_server.close()
    for task in platform.background:
        task.cancel()
    await asyncio.gather(*platform.background, return_exceptions=True)
    for hook in platform.shutdown_hooks:
        try:
            await hook()
        except Exception:
            log.exception("hook berhenti gagal")
    for client in list(platform.assistants.values()) + list(platform.clients.values()):
        await _safe_stop(client)
    await db.close()

    if platform.restart_requested:
        logging.shutdown()
        os.execv(sys.executable, [sys.executable, "-m", "botplatform"])
    return 0
