# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
"""Penentuan plan: gratis atau berbayar.

Tahap pertama hanya membangun plan gratis. Plan berbayar (Heroku: worker Eco
dyno + Heroku Postgres) diperiksa lewat Heroku Platform API di tahap terakhir;
sampai saat itu setiap instalasi dianggap plan gratis.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping

from . import config


class Plan(str, Enum):
    FREE = "free"
    PAID = "paid"

    @property
    def label(self) -> str:
        return "Gratis" if self is Plan.FREE else "Berbayar"

    @property
    def max_per_category(self) -> int:
        return 1 if self is Plan.FREE else 3


@dataclass(frozen=True)
class PlanResult:
    plan: Plan
    reason: str


def detect_plan(env: Mapping[str, str]) -> PlanResult:
    """Tentukan plan dari lingkungan tempat program berjalan.

    - Bukan di Heroku (variabel DYNO tidak ada) -> gratis.
    - Di Heroku tapi HEROKU_API_KEY / HEROKU_APP_NAME kosong -> gratis.
    - Di Heroku dengan keduanya terisi -> pemeriksaan Formation + Add-on
      (belum dibangun; sementara tetap gratis dengan alasan yang jelas).
    """
    if not config.get(env, "DYNO"):
        return PlanResult(Plan.FREE, "tidak berjalan di Heroku")

    missing = [n for n in ("HEROKU_API_KEY", "HEROKU_APP_NAME") if not config.get(env, n)]
    if missing:
        return PlanResult(
            Plan.FREE,
            "berjalan di Heroku tetapi " + " dan ".join(missing) + " kosong",
        )

    return PlanResult(Plan.FREE, "pemeriksaan plan berbayar Heroku belum tersedia di versi ini")
