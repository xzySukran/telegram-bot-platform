#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Wizard pengisian Config Vars.

Jalankan:  python setup.py          (menulis .env)
           python setup.py lain.env (menulis ke file lain)

Ini BUKAN skrip instalasi paket Python; proyek ini tidak dipasang lewat pip.
"""

from __future__ import annotations

import getpass
import shutil
import sys
from pathlib import Path
from typing import Callable

from botplatform import config, envfile, envtemplate

InputFn = Callable[[str], str]
PrintFn = Callable[[str], None]

# Variabel umum yang ditanyakan wizard di plan gratis.
COMMON_ASKED = ["API_ID", "API_HASH", "OWNER_ID", "BOTLOG_CHATID", "SUDO_USERS"]


def ask_var(spec: config.VarSpec, current: str, ask: InputFn, secret_ask: InputFn, out: PrintFn,
            required: bool) -> str:
    label = "Required" if required else "opsional"
    out("")
    out(f"{spec.name} [{label}]")
    out(f"  {spec.description}")
    if spec.example and not spec.secret:
        out(f"  Contoh: {spec.example}")
    if current:
        hint = "tersimpan, Enter untuk memakai nilai lama" if spec.secret else f"Enter untuk memakai: {current}"
        out(f"  ({hint})")
    elif not required:
        out("  (Enter untuk melewati)")

    while True:
        raw = (secret_ask if spec.secret else ask)(f"{spec.name}: ").strip()
        if not raw:
            if current:
                return current
            if not required:
                return spec.default
            out("  Wajib diisi.")
            continue
        try:
            return spec.validate(raw)
        except config.ConfigError as exc:
            out(f"  Tidak valid: {exc}. Coba lagi.")


def ask_yes_no(question: str, default: bool, ask: InputFn) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    while True:
        raw = ask(f"{question} {suffix}: ").strip().lower()
        if not raw:
            return default
        if raw in {"y", "ya", "yes"}:
            return True
        if raw in {"n", "no", "tidak", "t"}:
            return False


def run_wizard(existing: dict[str, str], ask: InputFn = input, secret_ask: InputFn = input,
               out: PrintFn = print) -> dict[str, str]:
    values = dict(existing)
    out("Wizard Config Vars (plan gratis: maksimal 1 bot per kategori).")
    out("Bagian bot yang tidak diaktifkan akan dikosongkan.")

    out("\n=== Umum ===")
    for name in COMMON_ASKED:
        spec = config.VARS_BY_NAME[name]
        values[name] = ask_var(spec, config.get(existing, name), ask, secret_ask, out, spec.required)

    for category, title in config.CATEGORIES.items():
        specs = config.category_vars(category)
        was_on = all(config.get(existing, s.name) for s in specs if s.required)
        out(f"\n=== Bot {title} ===")
        if not ask_yes_no(f"Aktifkan Bot {title}?", was_on, ask):
            for s in specs:
                values[s.name] = "" if s.required else config.get(existing, s.name) or s.default
            continue
        for s in specs:
            values[s.name] = ask_var(s, config.get(existing, s.name), ask, secret_ask, out, s.required)

    # Variabel bot ke-2 dan seterusnya tidak dipakai di plan gratis.
    for key in list(values):
        spec = config.spec_for(key)
        if spec is not None and key != spec.name:
            values.pop(key)
    return values


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else Path(".env")
    existing = envfile.read(path)
    interactive = sys.stdin.isatty()
    secret_ask = getpass.getpass if interactive else input

    try:
        values = run_wizard(existing, input, secret_ask, print)
    except (KeyboardInterrupt, EOFError):
        print("\nDibatalkan. Tidak ada yang diubah.")
        return 1

    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    path.write_text(envtemplate.render(values), encoding="utf-8")
    path.chmod(0o600)

    active = [t for c, t in config.CATEGORIES.items()
              if all(values.get(s.name) for s in config.required_vars(c))]
    print(f"\nTersimpan di {path}.")
    print("Bot yang akan aktif: " + (", ".join(active) if active else "tidak ada"))
    print("Jalankan: docker compose up -d   (atau: python -m botplatform)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
