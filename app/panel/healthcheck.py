"""Healthcheck kontenera panelu: odpowiedź /zdrowie na lokalnym porcie."""

from __future__ import annotations

import os
import sys
import urllib.request


def main() -> int:
    port = os.environ.get("MDK_PANEL_PORT", "8780")
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/zdrowie", timeout=5) as response:
            return 0 if response.status == 200 else 1
    except OSError:
        return 1


if __name__ == "__main__":
    sys.exit(main())
