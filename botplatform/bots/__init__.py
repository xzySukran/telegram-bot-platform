# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Fitur per kategori bot. Setiap kategori adalah satu sub-paket:

    bots/sticker/    Tahap 2 (+ audio di Tahap 5)
    bots/filestore/  Tahap 3
    bots/guard/      Tahap 4
    bots/music/      Tahap 6

Setiap sub-paket menyediakan fungsi register(app, platform, spec). Modul
diimpor saat dibutuhkan saja, agar logika murni (konversi, aturan, antrean)
bisa dites tanpa library Telegram.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..activation import BotSpec
    from ..context import Platform

CATEGORY_MODULES = ("guard", "sticker", "music", "filestore")


def register(app, platform: Platform, spec: BotSpec) -> None:
    module = importlib.import_module(f".{spec.category}.handlers", __name__)
    module.register(app, platform, spec)
