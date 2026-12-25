"""config.yaml z panelu: zmiana wybranych ustawień z zachowaniem komentarzy, walidacja jak w bocie, zapis atomowy.

Do zapisu ruamel.yaml (zachowuje komentarze i układ pliku); do sprawdzenia – ten sam `parse_config` co bot
(PyYAML + model pydantic `Config`), więc nie da się zapisać pliku, którego bot by nie przyjął.
"""

from __future__ import annotations

import difflib
import io
import os
import secrets
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

from ..bridge import digest
from ..config import Config, ConfigError, parse_config
from ..content_filter import is_forbidden

Path_ = tuple[str, ...]
DELETE = object()  # wartość: usuń klucz
# Lista wzorców, po których bot POMIJA dokumenty – z natury zawiera słowa z zasad treści.
CONTENT_EXEMPT = {("ai", "exclude_name_patterns")}


class SaveError(Exception):
    """Zmiana odrzucona – komunikat dla administratora."""


class Conflict(SaveError):
    pass


def _yaml() -> YAML:
    yaml = YAML(typ="rt")
    yaml.preserve_quotes = True
    yaml.width = 4096
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def flow_seq(values: list) -> CommentedSeq:
    seq = CommentedSeq([to_yaml(v) for v in values])
    seq.fa.set_flow_style()
    return seq


def flow_map(values: dict) -> CommentedMap:
    mapping = CommentedMap((k, to_yaml(v)) for k, v in values.items())
    mapping.fa.set_flow_style()
    return mapping


def to_yaml(value: Any) -> Any:
    """Teksty zawsze w cudzysłowie: „09:00” bez cudzysłowu PyYAML (bot) czyta jako liczbę."""
    if value is None:
        return DoubleQuotedScalarString("")
    if isinstance(value, str):
        return DoubleQuotedScalarString(value)
    if isinstance(value, (list, tuple)) and not isinstance(value, CommentedSeq):
        return flow_seq(list(value))
    if isinstance(value, dict) and not isinstance(value, CommentedMap):
        return flow_map(value)
    return value


def merge_map(old: CommentedMap, new: dict) -> None:
    """Słownik zmieniany w miejscu (zostają komentarze i styl): usuwa, zmienia i dopisuje klucze."""
    for key in [k for k in old if k not in new]:
        del old[key]
    for key, value in new.items():
        current = old.get(key)
        if isinstance(current, CommentedMap) and isinstance(value, dict):
            merge_map(current, value)
        elif isinstance(current, CommentedSeq) and isinstance(value, (list, tuple)):
            current.clear()
            current.extend(to_yaml(v) for v in value)
        else:
            old[key] = to_yaml(value)


def texts_in(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [t for k, v in value.items() for t in texts_in(k) + texts_in(v)]
    if isinstance(value, (list, tuple)):
        return [t for v in value for t in texts_in(v)]
    return []


def diff(old: str, new: str, old_name: str = "przed", new_name: str = "po") -> str:
    lines = difflib.unified_diff(old.splitlines(), new.splitlines(), old_name, new_name, lineterm="", n=1)
    return "\n".join(lines)


class ConfigFile:
    def __init__(self, path: Path):
        self.path = path

    def read(self) -> tuple[str, str]:
        raw = self.path.read_bytes()
        return raw.decode("utf-8"), digest(raw)

    def load(self) -> tuple[Config | None, str | None, str, str]:
        """(config albo None, błąd albo None, tekst, skrót)."""
        try:
            text, current = self.read()
        except OSError as exc:
            return None, f"Nie mogę odczytać {self.path}: {type(exc).__name__}", "", ""
        try:
            return parse_config(text, self.path.name), None, text, current
        except ConfigError as exc:
            return None, str(exc), text, current

    @staticmethod
    def render(text: str, changes: list[tuple[Path_, Any]]) -> str:
        """Tekst config po zmianach (ścieżka → wartość; DELETE usuwa klucz). Komentarze zostają."""
        yaml = _yaml()
        document = yaml.load(text) or CommentedMap()
        for path, value in changes:
            node = document
            for part in path[:-1]:
                if not isinstance(node.get(part), dict):
                    node[part] = CommentedMap()
                node = node[part]
            key = path[-1]
            if value is DELETE:
                node.pop(key, None)
                continue
            old = node.get(key)
            if isinstance(old, CommentedSeq) and isinstance(value, (list, tuple)):
                old.clear()
                old.extend(to_yaml(v) for v in value)
            elif isinstance(old, CommentedMap) and isinstance(value, dict):
                merge_map(old, value)
            else:
                node[key] = to_yaml(value)
        out = io.StringIO()
        yaml.dump(document, out)
        return out.getvalue()

    @staticmethod
    def check_content(changes: list[tuple[Path_, Any]]) -> None:
        for path, value in changes:
            if value is DELETE or tuple(path) in CONTENT_EXEMPT:
                continue
            for text in texts_in(value):
                if is_forbidden(text):
                    raise SaveError(f"{'.'.join(path)}: tego panel nie zapisze – bot pilnuje tylko zadań i terminów.")

    @staticmethod
    def validate(text: str) -> Config:
        try:
            return parse_config(text, "config.yaml")
        except ConfigError as exc:
            raise SaveError(str(exc)) from None

    def write_atomic(self, text: str) -> str:
        """Zapis przez plik tymczasowy w tym samym katalogu i podmianę – bot nigdy nie widzi pół pliku."""
        data = text.encode("utf-8")
        temp = self.path.with_name(f".{self.path.name}.{secrets.token_hex(4)}.tmp")
        try:
            with open(temp, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self.path)
        except OSError as exc:
            raise SaveError(
                f"Nie mogę zapisać {self.path.name} ({type(exc).__name__}) – katalog config musi być do zapisu "
                "dla użytkownika kontenera panelu (MDK_UID). Plik został bez zmian."
            ) from None
        finally:
            if temp.exists():
                temp.unlink()
        return digest(data)
