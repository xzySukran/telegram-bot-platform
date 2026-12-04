# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Deteksi server ber-RAM kecil (mis. container gratis 256 MB).

Batas dibaca dari cgroup container. Mode hemat RAM juga bisa dipaksa dengan
env LOW_MEMORY=true atau dimatikan dengan LOW_MEMORY=false.
"""

from __future__ import annotations

import os
from pathlib import Path

LOW_MEMORY_BYTES = 512 * 1024 * 1024
CGROUP_FILES = (
    Path("/sys/fs/cgroup/memory.max"),                    # cgroup v2
    Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"),  # cgroup v1
)


def limit_bytes(files: tuple[Path, ...] = CGROUP_FILES) -> int | None:
    """Batas RAM container dalam byte, atau None jika tidak dibatasi/tidak diketahui."""
    for path in files:
        try:
            raw = path.read_text().strip()
        except OSError:
            continue
        if raw.isdigit() and int(raw) < 1 << 60:  # v1 memakai angka raksasa untuk "tanpa batas"
            return int(raw)
        return None
    return None


def low_memory(env: dict[str, str] | None = None, files: tuple[Path, ...] = CGROUP_FILES) -> bool:
    env = os.environ if env is None else env
    forced = env.get("LOW_MEMORY", "").strip().lower()
    if forced in {"true", "1", "yes"}:
        return True
    if forced in {"false", "0", "no"}:
        return False
    limit = limit_bytes(files)
    return limit is not None and limit <= LOW_MEMORY_BYTES
