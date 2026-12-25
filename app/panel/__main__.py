"""Uruchomienie panelu: python -m app.panel (w kontenerze: usługa `panel`, profil `panel`)."""

from __future__ import annotations

import logging
import sys

import uvicorn

from ..config import ConfigError
from .settings import PanelSettings
from .web import create_app


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = PanelSettings.from_env()
    try:
        app = create_app(settings)
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"Panel: http://{settings.host}:{settings.port} (tylko lokalnie)", flush=True)
    uvicorn.run(
        app, host=settings.host, port=settings.port, proxy_headers=False, server_header=False,
        date_header=False, log_level="info",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
