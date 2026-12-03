# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Baca dan ubah file .env tanpa merusak komentar dan urutan baris."""

from __future__ import annotations

import errno
import os
import re
import tempfile
from pathlib import Path

_LINE_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")


def _unquote(raw: str) -> str:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return raw


def _quote(value: str) -> str:
    if value == "" or re.fullmatch(r"[A-Za-z0-9_@:/.+\-,]+", value):
        return value
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def read(path: str | Path) -> dict[str, str]:
    path = Path(path)
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = _LINE_RE.match(line)
        if m:
            values[m.group(1)] = _unquote(m.group(2))
    return values


def set_var(path: str | Path, name: str, value: str) -> None:
    """Ubah satu variabel; tambahkan di akhir jika belum ada.

    Di Docker, .env dipasang sebagai bind mount: file itu tidak bisa diganti
    lewat rename, jadi isinya ditulis ulang di tempat. Di luar Docker dipakai
    tulis-lalu-rename agar file tidak pernah setengah tertulis.
    """
    if "\n" in value or "\r" in value:
        raise ValueError("nilai tidak boleh berisi baris baru")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError("nama variabel tidak valid")

    path = Path(path)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    new_line = f"{name}={_quote(value)}"
    for i, line in enumerate(lines):
        m = _LINE_RE.match(line)
        if m and m.group(1) == name and not line.lstrip().startswith("#"):
            lines[i] = new_line
            break
    else:
        lines.append(new_line)

    content = "\n".join(lines) + "\n"
    if path.is_dir():
        raise ValueError(f"{path} adalah folder, bukan file .env")
    if os.path.ismount(path):
        _write_in_place(path, content)
        return

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".env.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.chmod(tmp, 0o600)
        try:
            os.replace(tmp, path)
        except OSError as exc:
            if exc.errno not in (errno.EBUSY, errno.EXDEV, errno.EPERM):
                raise
            _write_in_place(path, content)  # bind mount yang tidak terdeteksi ismount
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _write_in_place(path: Path, content: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)
