"""Język bota: pl (domyślnie) albo en – jeden na instalację (`language` w config.yaml).

Polski tekst w kodzie jest źródłem. `tr("…")` zwraca go bez zmian po polsku albo tłumaczenie ze słownika
`app/i18n_en.py`. Teksty z polami mają postać `tr("… {pole} …").format(pole=…)`. Stałe modułów oznacza `N_("…")`
(bez tłumaczenia w chwili importu) – tłumaczy je `tr(STAŁA)` w miejscu użycia. Test `tests/test_i18n.py`
sprawdza, że każdy tekst ma tłumaczenie z tymi samymi polami i że po angielsku nie zostają polskie komendy.

Komendy, ich pola i wybory mają wewnętrzne nazwy polskie (logi, kod); na Discordzie pokazujemy nazwy w języku bota.
"""

from __future__ import annotations

LANGUAGES = ("pl", "en")
BOT_NAMES = {"pl": "Męczydupek", "en": "AssPainer"}

_state = {"lang": "pl"}

# Nazwy komend: wewnętrzna (polska) → angielska.
COMMANDS = {
    "moje": "my-tasks",
    "zadanie": "task",
    "wtoku": "in-progress",
    "zrobione": "done",
    "blokada": "blocked",
    "odblokuj": "unblock",
    "nieaktualne": "obsolete",
    "przesun": "reschedule",
    "pomysl": "idea",
    "dodaj": "add",
    "akceptuj": "accept",
    "ustalenia": "decisions",
    "ustalone": "agreed",
    "podsumowanie": "summary",
    "urlop": "away",
    "plan": "plan",
    "pomoc": "help",
    "zapytaj": "ask",
    "podpowiedz": "suggest",
    "mdk-status": "admin-status",
    "mdk-sync": "admin-sync",
    "mdk-podglad": "admin-preview",
    "mdk-oglos": "admin-announce",
    "mdk-tryb": "admin-mode",
    "mdk-reindeks": "admin-reindex",
}

# Pola komend (nazwy parametrów na Discordzie).
PARAMS = {
    "id": "id",
    "zakres": "range",
    "komentarz": "comment",
    "opis": "description",
    "miesiac": "month",
    "powod": "reason",
    "tekst": "text",
    "tytul": "title",
    "epik": "epic",
    "termin": "deadline",
    "klucz": "key",
    "osoba": "person",
    "okno": "window",
    "szukaj": "search",
    "od": "from",
    "do": "to",
    "dni": "days",
    "tryb": "mode",
    "nowe": "new",
    "pytanie": "question",
}

# Wartości do wyboru (wewnętrzna → pokazywana po angielsku).
CHOICES = {
    "tydzien": "week",
    "miesiac": "month",
    "wszystko": "all",
    "pokaz": "show",
    "zatwierdz": "approve",
    "shadow": "shadow",
    "live": "live",
}


def set_language(lang: str) -> None:
    if lang not in LANGUAGES:
        raise ValueError(f"language: pl albo en, jest: {lang!r}")
    _state["lang"] = lang


def language() -> str:
    return _state["lang"]


def N_(text: str) -> str:
    """Oznacza stałą do tłumaczenia; tłumaczy ją dopiero tr() w miejscu użycia."""
    return text


def tr(text: str) -> str:
    if _state["lang"] == "pl":
        return text
    from .i18n_en import EN

    return EN.get(text, text)


def bot_name() -> str:
    return BOT_NAMES[_state["lang"]]


def cmd(name: str) -> str:
    """Nazwa komendy na Discordzie (bez ukośnika)."""
    return name if _state["lang"] == "pl" else COMMANDS[name]


def param(name: str) -> str:
    return name if _state["lang"] == "pl" else PARAMS[name]


def choice(value: str) -> str:
    return value if _state["lang"] == "pl" else CHOICES[value]


class TrDict(dict):
    """Słownik nazw (statusy, rodzaje) – wartości tłumaczone przy odczycie."""

    def __getitem__(self, key):
        return tr(super().__getitem__(key))

    def get(self, key, default=None):
        value = super().get(key)
        return tr(value) if value is not None else (tr(default) if isinstance(default, str) else default)
