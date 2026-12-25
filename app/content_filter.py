"""Zasady treści: bot nie mówi i nie zapisuje nic o pieniądzach, godzinach pracy, estymacjach i umowach.

Wzorce polskie i angielskie działają zawsze, niezależnie od języka bota.
"""

from __future__ import annotations

import re

from .i18n import N_

# Neutralnie: bez nazywania tematu i bez odsyłania do kogokolwiek.
REFUSAL = N_("Tym się nie zajmuję – pilnuję tylko zadań i terminów.")  # w użyciu: tr(REFUSAL)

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
    # angielskie
    r"(?<![a-z])(gbp)(?![a-z])",
    r"£",
    r"\bbudget\w*",
    r"\bsalar(y|ies)\b",
    r"\bwages?\b",
    r"\bpayroll\b",
    r"\bpaycheck\w*",
    r"\binvoic\w*",
    r"\bbill(ing|able)\b",
    r"\bhourly\b",
    r"\b(daily|day)\s+rates?\b",
    r"\brates?\s+per\b",
    r"\bhow\s+much\b.*\bcosts?\b",
    r"\bcost\s+estimat\w*",
    r"\bcontracts?\b",
    r"\bestimat\w*",
    r"\b(man|person)[-\s]?(hours?|days?|months?)\b",
    r"\bovertime\b",
    r"\btime\s*sheets?\b",
    r"\btime\s+tracking\b",
    r"\bhow\s+many\s+hours\b",
    r"\bhours\s+(worked|of\s+work|spent)\b",
    r"\bworking\s+hours\b",
    r"\bhow\s+much\s+time\b",
]
_REGEX = re.compile("|".join(f"(?:{p})" for p in _PATTERNS))


def is_forbidden(text: str | None) -> bool:
    if not text:
        return False
    return bool(_REGEX.search(text.lower().translate(_FOLD)))
