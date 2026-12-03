# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 xzySukran
import asyncio
import sys

from .launcher import run

if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
