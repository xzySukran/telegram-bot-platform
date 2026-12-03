# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Aturan aktivasi bot.

Sebuah bot aktif jika semua variabel wajibnya terisi dan valid. Bot yang
variabelnya kosong semua dianggap tidak dipakai. Bot ke-2 dan seterusnya
(variabel bernomor, mis. GUARD_BOT_TOKEN_2) hanya boleh di plan berbayar.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Mapping

from . import config
from .plan import Plan

# Nomor tertinggi yang dibaca dari env; lebih dari ini diabaikan diam-diam.
MAX_SCAN_INDEX = 20


@dataclass(frozen=True)
class BotSpec:
    """Bot yang lolos aturan dan akan dijalankan."""

    category: str
    index: int
    values: dict[str, str]  # nama dasar (tanpa akhiran) -> nilai

    @property
    def key(self) -> str:
        return self.category if self.index == 1 else f"{self.category}-{self.index}"

    @property
    def title(self) -> str:
        base = config.CATEGORIES[self.category]
        return base if self.index == 1 else f"{base} {self.index}"

    @property
    def token(self) -> str:
        return next(v for k, v in self.values.items() if k.endswith("_BOT_TOKEN"))


@dataclass(frozen=True)
class Skipped:
    """Bot yang tidak dijalankan beserta alasannya."""

    category: str
    index: int
    reason: str
    warn: bool  # True = perlu peringatan ke grup log; False = memang tidak dipakai

    @property
    def title(self) -> str:
        base = config.CATEGORIES[self.category]
        return base if self.index == 1 else f"{base} {self.index}"


@dataclass
class Activation:
    common_errors: list[str] = field(default_factory=list)
    common_warnings: list[str] = field(default_factory=list)
    bots: list[BotSpec] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.common_errors


def _present_indexes(env: Mapping[str, str], category: str) -> list[int]:
    """Nomor bot yang punya setidaknya satu variabel terisi di env."""
    found = {1}
    names = [v.name for v in config.required_vars(category)]
    for key, value in env.items():
        if not (value or "").strip():
            continue
        for name in names:
            m = re.fullmatch(re.escape(name) + r"_(\d+)", key)
            if m and 2 <= int(m.group(1)) <= MAX_SCAN_INDEX:
                found.add(int(m.group(1)))
    return sorted(found)


def _check_common(env: Mapping[str, str], result: Activation) -> None:
    for spec in config.common_vars():
        value = config.get(env, spec.name)
        if not value:
            if spec.required:
                result.common_errors.append(f"{spec.name} kosong")
            continue
        try:
            spec.validate(value)
        except config.ConfigError as exc:
            if spec.required:
                result.common_errors.append(f"{spec.name} tidak valid: {exc}")
            else:
                result.common_warnings.append(f"{spec.name} tidak valid dan diabaikan: {exc}")
    chat = config.get(env, "BOTLOG_CHATID")
    if chat.startswith("-") and not chat.startswith("-100"):
        result.common_warnings.append(
            "BOTLOG_CHATID bukan ID supergroup (-100...). Ubah grup log menjadi supergroup "
            "jika bot gagal mengirim pesan."
        )


def resolve(env: Mapping[str, str], plan: Plan) -> Activation:
    """Tentukan bot mana yang dijalankan, mana yang dilewati, dan kenapa."""
    result = Activation()
    _check_common(env, result)

    seen_tokens: dict[str, str] = {}

    for category in config.CATEGORIES:
        required = config.required_vars(category)
        optional = [v for v in config.category_vars(category) if not v.required]

        for index in _present_indexes(env, category):
            names = {spec.name: config.suffixed(spec.name, index) for spec in required}
            values = {base: config.get(env, full) for base, full in names.items()}
            filled = [b for b, v in values.items() if v]

            if not filled:
                if index == 1:
                    result.skipped.append(Skipped(category, index, "tidak diisi", warn=False))
                continue

            missing = [names[b] for b, v in values.items() if not v]
            if missing:
                result.skipped.append(
                    Skipped(category, index, "variabel kurang: " + ", ".join(missing), warn=True)
                )
                continue

            if index > plan.max_per_category:
                if plan is Plan.FREE:
                    reason = "plan gratis hanya bisa 1 bot per kategori"
                else:
                    reason = f"melebihi batas {plan.max_per_category} bot per kategori"
                result.skipped.append(Skipped(category, index, reason, warn=True))
                continue

            invalid = []
            for spec in required:
                try:
                    values[spec.name] = spec.validate(values[spec.name])
                except config.ConfigError as exc:
                    invalid.append(f"{names[spec.name]} {exc}")
            if invalid:
                result.skipped.append(
                    Skipped(category, index, "tidak valid: " + "; ".join(invalid), warn=True)
                )
                continue

            token_name = next(b for b in values if b.endswith("_BOT_TOKEN"))
            token = values[token_name]
            if token in seen_tokens:
                result.skipped.append(
                    Skipped(
                        category, index,
                        f"token sama dengan bot {seen_tokens[token]}; satu token hanya untuk satu bot",
                        warn=True,
                    )
                )
                continue
            seen_tokens[token] = BotSpec(category, index, values).title

            # Variabel opsional hanya dibaca untuk bot pertama tiap kategori.
            if index == 1:
                for spec in optional:
                    raw = config.get(env, spec.name)
                    if not raw:
                        values[spec.name] = spec.default
                        continue
                    try:
                        values[spec.name] = spec.validate(raw)
                    except config.ConfigError as exc:
                        values[spec.name] = spec.default
                        result.common_warnings.append(
                            f"{spec.name} tidak valid ({exc}); memakai nilai bawaan"
                        )

            result.bots.append(BotSpec(category, index, values))

    return result
