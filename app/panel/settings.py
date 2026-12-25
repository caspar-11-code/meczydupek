"""Ustawienia procesu panelu (zmienne środowiskowe; bez sekretów)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from ..config import config_path, data_dir

TZ = ZoneInfo("Europe/Warsaw")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]", "::1")


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "tak", "yes")


@dataclass
class PanelSettings:
    config_file: Path
    data: Path
    host: str = "127.0.0.1"
    port: int = 8780
    secure_cookie: bool = False  # True za reverse proxy z TLS
    idle: timedelta = timedelta(minutes=30)
    allowed_hosts: tuple[str, ...] = LOCAL_HOSTS  # nagłówek Host – ochrona przed DNS rebinding
    remote: bool = False  # panel ma też inny adres (MDK_PANEL_HOSTS) – ekran logowania nie pisze wtedy „tylko 127.0.0.1”
    docs_path: Path | None = None  # None = ai.docs_path z config
    # Tryb demo – TYLKO do pokazów na fikcyjnych danych (MDK_PANEL_DEMO=1). Pokazuje na ekranie logowania podpowiedź
    # z loginem i hasłem testowym. W produkcji flagi nie ma: nie ma domyślnego konta ani hasła (konto: `konto dodaj`).
    demo: bool = False
    demo_login: str = ""
    demo_password: str = ""
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(TZ))

    @property
    def panel_db(self) -> Path:
        return self.data / "panel.db"

    @property
    def bot_db(self) -> Path:
        return self.data / "meczydupek.db"

    @property
    def index_db(self) -> Path:
        return self.data / "ai_index.db"

    @classmethod
    def from_env(cls) -> "PanelSettings":
        extra = tuple(h.strip() for h in os.environ.get("MDK_PANEL_HOSTS", "").split(",") if h.strip())
        docs = os.environ.get("MDK_PANEL_DOCS")
        return cls(
            config_file=config_path(),
            data=data_dir(),
            host=os.environ.get("MDK_PANEL_HOST", "127.0.0.1"),
            port=int(os.environ.get("MDK_PANEL_PORT", "8780")),
            secure_cookie=_flag("MDK_PANEL_SECURE_COOKIE"),
            idle=timedelta(minutes=int(os.environ.get("MDK_PANEL_IDLE_MINUTES", "30"))),
            allowed_hosts=LOCAL_HOSTS + extra,
            remote=bool(extra),
            docs_path=Path(docs) if docs else None,
            demo=_flag("MDK_PANEL_DEMO"),
            demo_login=os.environ.get("MDK_PANEL_DEMO_LOGIN", ""),
            demo_password=os.environ.get("MDK_PANEL_DEMO_PASSWORD", ""),
        )

    @property
    def demo_hint(self) -> tuple[str, str] | None:
        """Login i hasło testowe do pokazania – tylko w trybie demo i tylko gdy oba są ustawione."""
        if self.demo and self.demo_login and self.demo_password:
            return self.demo_login, self.demo_password
        return None
