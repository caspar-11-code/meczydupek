"""Kontrola tłumaczeń (używa jej tests/test_i18n.py; ręcznie: python -m app.i18n_check).

Zbiera teksty z tr("…"), N_("…") i form w plural(…) w katalogu app/ oraz polskie napisy poza nimi
(docstringi, logi i wpisy z listy ALLOWED nie są tekstami dla użytkownika).
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
POLISH = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")
SKIP_FILES = {"i18n_en.py", "i18n_check.py"}
# Panel administratora ma własny słownik PL/EN (app/panel/i18n.py, język wybiera administrator) – to nie teksty bota.
SKIP_DIRS = {"panel"}

# Polskie napisy, które nie są tekstami dla użytkownika (wzorce, nazwy w Jirze, klucze danych).
ALLOWED = {
    "ąćęłńóśźż",
    "Męczydupek",  # i18n.BOT_NAMES
    "zespół",  # komentarz/etykieta
    "Decyzja", "Pomysł", "Pomysły", "Zablokowane", "Wsparcie",  # domyślne nazwy w Jirze (config.CustomNames)
    "data rozpoczęcia",  # discovery.START_NAMES
    "budżet",  # ai.exclude_name_patterns
    "Do zrobienia", "W toku", "Gotowe",  # discovery – etykiety tłumaczone przez tr(label)
    "Pomysły",  # seed_items – nazwy statusów planu
    "#kanał",  # service.CHANNEL – wewnętrzny adresat
    "Brak połączenia z Jirą",  # wyjątek wewnętrzny (komenda pokazuje własny komunikat)
    "po akceptacji listy przez koordynację",  # pomoc wiersza poleceń (przed wczytaniem configu)
}


def _is_docstring(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    parent = parents.get(node)
    if not isinstance(parent, ast.Expr):
        return False
    holder = parents.get(parent)
    return isinstance(holder, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and holder.body[0] is parent


def _call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        base = func.value.id if isinstance(func.value, ast.Name) else ""
        return f"{base}.{func.attr}"
    return ""


def scan(root: Path = APP) -> tuple[dict[str, list[str]], list[str], list[str]]:
    """(teksty → miejsca, polskie napisy poza tr/N_, błędy: f-string w tr/N_)."""
    keys: dict[str, list[str]] = {}
    loose: list[str] = []
    errors: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if path.name in SKIP_FILES or SKIP_DIRS & set(path.relative_to(root).parts[:-1]):
            continue
        rel = path.relative_to(root.parent).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        marked: set[int] = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = _call_name(node)
            args: list[ast.AST] = []
            if name in ("tr", "N_") and node.args:
                args = [node.args[0]]
            elif name == "plural" and len(node.args) == 4:
                args = node.args[1:]
            elif name.startswith(("log.", "logging.")) or name in ("print",):
                for sub in ast.walk(node):
                    marked.add(id(sub))
                continue
            for arg in args:
                if isinstance(arg, ast.JoinedStr):
                    errors.append(f"{rel}:{arg.lineno}: f-string w {name}() – użyj tr(\"… {{pole}}\").format(pole=…)")
                elif isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    keys.setdefault(arg.value, []).append(f"{rel}:{arg.lineno}")
                    marked.add(id(arg))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in marked
                and POLISH.search(node.value) and not _is_docstring(node, parents) and node.value not in ALLOWED
            ):
                loose.append(f"{rel}:{node.lineno}: {node.value[:80]!r}")
    return keys, loose, errors


def fields(text: str) -> set[str]:
    return set(re.findall(r"\{(\w*)\}", text))


def main() -> int:
    keys, loose, errors = scan()
    from .i18n_en import EN

    missing = [k for k in keys if k not in EN]
    print(f"Tekstów: {len(keys)}, bez tłumaczenia: {len(missing)}, nieużywanych w słowniku: {len(set(EN) - set(keys))}")
    for k in missing:
        print(f"  BRAK {keys[k][0]}: {k!r}")
    for line in loose + errors:
        print(f"  {line}")
    return 1 if missing or loose or errors else 0


if __name__ == "__main__":
    sys.exit(main())
