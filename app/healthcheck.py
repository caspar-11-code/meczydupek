"""Healthcheck kontenera: świeżość znacznika czasu bota (zapisywany co minutę)."""

from __future__ import annotations

import sys
import time

from .config import data_dir
from .scheduler import heartbeat_path

MAX_AGE_SECONDS = 180


def main() -> int:
    try:
        age = time.time() - heartbeat_path(data_dir()).stat().st_mtime
    except OSError:
        return 1
    return 0 if age < MAX_AGE_SECONDS else 1


if __name__ == "__main__":
    sys.exit(main())
