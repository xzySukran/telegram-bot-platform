# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Teks laporan untuk grup log dan perintah /bots."""

from __future__ import annotations

from dataclasses import dataclass

from . import config
from .activation import Activation
from .plan import PlanResult


@dataclass
class BotStatus:
    """Status bot yang lolos aturan aktivasi, setelah dicoba dijalankan."""

    key: str
    title: str
    running: bool
    error: str = ""
    username: str = ""


def startup_summary(plan: PlanResult, activation: Activation, statuses: list[BotStatus]) -> str:
    running = [s for s in statuses if s.running]
    failed = [s for s in statuses if not s.running]

    lines = ["Platform bot menyala.", f"Plan: {plan.plan.label} ({plan.reason})."]

    if running:
        names = ", ".join(f"{s.title} (@{s.username})" if s.username else s.title for s in running)
        lines.append(f"Aktif: {names}.")
    else:
        lines.append("Aktif: tidak ada bot.")

    inactive = [f"{s.title} (gagal: {s.error})" for s in failed]
    inactive += [
        f"{sk.title} ({sk.reason})" for sk in activation.skipped if sk.index == 1 or sk.warn
    ]
    if inactive:
        lines.append("Tidak aktif: " + ", ".join(inactive) + ".")

    for warning in activation.common_warnings:
        lines.append(f"Peringatan: {warning}")

    return "\n".join(lines)


def missing_common_message(activation: Activation) -> str:
    return (
        "Program tidak bisa start karena Config Vars umum belum benar:\n- "
        + "\n- ".join(activation.common_errors)
        + "\nIsi lewat `python setup.py` atau edit file .env, lalu jalankan ulang."
    )


def bots_panel(plan: PlanResult, activation: Activation, statuses: list[BotStatus]) -> str:
    by_category: dict[str, list[str]] = {c: [] for c in config.CATEGORIES}
    for s in statuses:
        category = s.key.split("-")[0]
        state = "aktif" if s.running else f"gagal: {s.error}"
        handle = f" @{s.username}" if s.username else ""
        by_category[category].append(f"{s.title}{handle}: {state}")
    for sk in activation.skipped:
        if sk.index == 1 or sk.warn:
            by_category[sk.category].append(f"{sk.title}: tidak aktif ({sk.reason})")

    lines = [f"Plan: {plan.plan.label} ({plan.reason})", ""]
    for category, title in config.CATEGORIES.items():
        lines.append(f"[{title}]")
        lines.extend(f"  {row}" for row in by_category[category] or ["tidak diisi"])
    if plan.plan.max_per_category == 1:
        lines += ["", "Plan gratis: maksimal 1 bot per kategori."]
    return "\n".join(lines)
