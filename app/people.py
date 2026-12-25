"""Osoby: mapowanie Jira ↔ imię ↔ Discord, kto odpowiada i kto jest liderem.

Koordynacja nie ma zadań (decyzja z 29/11/2026): sprawy „koordynacji”, „zespołu” i bez lidera
dostaje cały zespół.
"""

from __future__ import annotations

from .config import COORDINATOR_ROLE, Config
from .i18n import N_, tr
from .model import Item, epic_code
from .plan import Plan

COORDINATION = "koordynacja"  # etykieta w Jirze
COORDINATION_NAME = N_("koordynacja")  # w publicznych wiadomościach (tr)
TEAM_LABEL = "zespol"
TEAM_NAME = N_("zespół")
QUIET_LABEL = "przypomnij-raz"  # zadanie „leży w Jirze”: nikogo nie obciąża, jedno przypomnienie


class People:
    def __init__(self, cfg: Config, plan: Plan):
        self.cfg = cfg
        self.plan = plan
        self.coordinator = cfg.coordinator
        self._by_jira = {p.jira_account_id: n for n, p in cfg.people.items() if p.jira_account_id}
        self._by_discord = {p.discord_id: n for n, p in cfg.people.items() if p.discord_id}

    def by_jira(self, account_id: str | None) -> str | None:
        return self._by_jira.get(account_id) if account_id else None

    def by_discord(self, discord_id: int) -> str | None:
        return self._by_discord.get(discord_id)

    def jira_id(self, name: str) -> str | None:
        person = self.cfg.people.get(name)
        return person.jira_account_id if person else None

    def discord_id(self, name: str) -> int | None:
        person = self.cfg.people.get(name)
        return person.discord_id if person else None

    def is_coordinator(self, name: str | None) -> bool:
        return name == self.coordinator

    def canonical(self, name: str) -> str:
        """„koordynacja” → imię koordynatora."""
        return self.coordinator if name == COORDINATOR_ROLE else name

    def public_name(self, name: str) -> str:
        """W publicznych wiadomościach o koordynatorze piszemy „koordynacja”."""
        return tr(COORDINATION_NAME) if self.is_coordinator(name) else name

    def team(self) -> list[str]:
        """Osoby wykonujące zadania (bez koordynacji)."""
        return [n for n, p in self.cfg.people.items() if p.assign_tasks and not self.is_coordinator(n)]

    def public_names(self, names: list[str]) -> str:
        if len(names) > 1 and set(names) == set(self.team()):
            return tr(TEAM_NAME)
        return ", ".join(self.public_name(n) for n in names) or "–"

    def find(self, text: str) -> str | None:
        """Imię wpisane przez człowieka (bez względu na wielkość liter i polskie znaki)."""

        def fold(value: str) -> str:
            return value.strip().lower().translate(str.maketrans("ąćęłńóśźż", "acelnoszz"))

        wanted = fold(text)
        if wanted in (COORDINATION, fold(tr(COORDINATION_NAME)), "coordinator", "coordination"):
            return self.coordinator
        return next((n for n in self.cfg.people if fold(n) == wanted), None)

    # --- odpowiedzialność ------------------------------------------------

    def code_of(self, item: Item, items: dict[str, Item]) -> str | None:
        """Kod grupy (R1 … ORG, P8, P9, PR, DEC) do wyboru lidera."""
        if item.kind == "decision":
            return "DEC"
        if item.plan_id and item.kind == "task":
            return item.plan_id.split("-")[0]
        node: Item | None = item
        for _ in range(3):
            if node is None:
                break
            if node.kind == "epic":
                return epic_code(node.summary)
            if node.kind == "task" and node.plan_id and node is not item:
                return node.plan_id.split("-")[0]
            node = items.get(node.parent_key or "")
        return None

    def leader(self, item: Item, items: dict[str, Item]) -> str:
        code = self.code_of(item, items)
        return self.canonical(self.cfg.leaders.get(code or "", COORDINATOR_ROLE))

    def responsible(self, item: Item, items: dict[str, Item]) -> list[str]:
        """Kto odpowiada (docs/pl/04, rozdz. 2; koordynacja zastąpiona zespołem)."""
        assigned = self.by_jira(item.assignee_id)
        if assigned:
            return [assigned]
        if item.assignee_id:
            return []  # przypisane konto spoza zespołu
        if QUIET_LABEL in item.labels:
            return []
        if item.kind == "subtask":
            parent = items.get(item.parent_key or "")
            return self.responsible(parent, items) if parent else self.team()
        if item.kind == "task" and {"do-przypisania", "liderzy"} & set(item.labels):
            names = [n for n in self.plan.responsible_names(item.plan_id) if n in self.team()]
            if names:
                return names
        if {TEAM_LABEL, COORDINATION} & set(item.labels):
            return self.team()
        leader = self.leader(item, items)
        return self.team() if self.is_coordinator(leader) else [leader]

    def support(self, item: Item) -> list[str]:
        names = [self.by_jira(a) for a in item.support_ids]
        return [n for n in names if n]

    def decision_people(self, item: Item, items: dict[str, Item]) -> list[str]:
        """Przypisany i „Wsparcie”; gdy nikogo – jak przy zadaniach (cały zespół)."""
        names = [n for n in [self.by_jira(item.assignee_id)] if n] + self.support(item)
        if not names and not item.assignee_id:
            names = self.responsible(item, items)
        return list(dict.fromkeys(names))

    def escalation_target(self, item: Item, items: dict[str, Item]) -> str:
        """Lider; gdy lider sam odpowiada – koordynacja (bez DM, gdy nie chce przypomnień)."""
        leader = self.leader(item, items)
        if leader in self.responsible(item, items):
            return self.coordinator
        return leader
