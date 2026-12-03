# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Pengaturan lanjutan opsional dari config.yaml.

File ini hanya mengubah angka bawaan. Tidak berisi token dan tidak menentukan
bot mana yang aktif.
"""

from __future__ import annotations

import copy
import logging
from pathlib import Path
from typing import Any

import yaml

log = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    "guard": {
        "antiflood": {"messages": 6, "seconds": 10, "action": "mute", "duration": "10m"},
        "captcha": {"timeout": "120s", "action": "kick"},
        "warn_limit": 3,
    },
    "music": {"queue_limit": 25, "max_duration": "2h", "max_active_chats": 3, "idle_leave": "5m"},
    "sticker": {"max_video_seconds": 3, "rate_limit": {"count": 10, "per": "10m"}},
    "filestore": {"code_length": 12},
}


def _merge(base: dict, override: dict, path: str = "") -> dict:
    for key, value in override.items():
        where = f"{path}.{key}" if path else key
        if key not in base:
            log.warning("config.yaml: kunci %s tidak dikenal, diabaikan", where)
            continue
        if isinstance(base[key], dict):
            if isinstance(value, dict):
                _merge(base[key], value, where)
            else:
                log.warning("config.yaml: %s harus berupa bagian, diabaikan", where)
        else:
            base[key] = value
    return base


def load(path: str | Path) -> dict[str, Any]:
    settings = copy.deepcopy(DEFAULTS)
    path = Path(path)
    if not path.is_file():
        return settings
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        log.error("config.yaml tidak bisa dibaca, memakai nilai bawaan: %s", exc)
        return settings
    if not isinstance(data, dict):
        log.error("config.yaml harus berisi bagian-bagian (guard, music, ...); memakai nilai bawaan")
        return settings
    return _merge(settings, data)
