"""Zasady treści: bot nie mówi i nie zapisuje nic o pieniądzach, godzinach pracy, estymacjach i umowach."""

from __future__ import annotations

import re

# Neutralnie: bez nazywania tematu i bez odsyłania do kogokolwiek.
REFUSAL = "Tym się nie zajmuję – pilnuję tylko zadań i terminów."

_FOLD = str.maketrans("ąćęłńóśźż", "acelnoszz")

# Wzorce na tekście bez polskich znaków i małymi literami.
_PATTERNS = [
    r"(?<![a-z])(zl|pln|eur|usd)(?![a-z])",
    r"€",
    r"\$\s?\d|\d\s?\$",
    r"\b(brutto|netto)\b",
    r"\bstawk\w*",
    r"\bwynagr[oa]dz\w*",
    r"\bpensj\w*",
    r"\bwyplat\w*",
    r"\bplac(a|y|owy|owe|owa|owych)\b",
    r"\bplaci(c|my|cie|li)?\b",
    r"\bzaplat\w*",
    r"\bzarabia\w*",
    r"\bile\s+koszt\w*",
    r"\bkosztorys\w*",
    r"\bbudzet\w*",
    r"\bkwot\w*",
    r"\bfaktur\w*",
    r"\brachunk\w*\s+(za|do)\b",
    r"\bumow(a|y|e|ie|o|om|ami|ach)\b",
    r"\bzleceni\w*\s+(o\s+dzielo|platn\w*)",
    r"\bo\s+dzielo\b",
    r"\bestymac\w*",
    r"\bestymow\w*",
    r"\bwycen\w*",
    r"\bstory\s*point\w*",
    r"\bpunkt\w*\s+historyj\w*",
    r"\b(roboczo|osobo|robo)godzin\w*",
    r"\bosobomiesi\w*",
    r"\bnadgodzin\w*",
    r"\bgodzinow\w*",
    r"\bile\s+(to\s+)?godzin\w*",
    r"\bgodzin\w*\s+prac\w*",
    r"\bczas\w*\s+pracy\b",
    r"\bile\s+(to\s+)?czasu\b",
]
_REGEX = re.compile("|".join(f"(?:{p})" for p in _PATTERNS))


def is_forbidden(text: str | None) -> bool:
    if not text:
        return False
    return bool(_REGEX.search(text.lower().translate(_FOLD)))
