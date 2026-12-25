"""Konfiguracja: config.yaml (bez sekretów) i .env (sekrety)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Literal, get_args

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .i18n import LANGUAGES, set_language, tr

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER = "……"
COORDINATOR_ROLE = "koordynacja"
COORDINATOR_ALIASES = ("coordinator",)  # angielska nazwa roli w config.yaml
# Nazwy w Jirze, gdy config ich nie podaje i bot jest po angielsku (projekt Jiry po angielsku).
CUSTOM_NAMES_EN = {
    "decision_type": "Decision", "idea_type": "Idea", "ideas_status": "Ideas",
    "blocked_status": "Blocked", "support_field": "Support",
}
# Ikona bota w panelu i awatar na Discordzie (rysunki: app/panel/icons.py, ekran „Wygląd”).
Icon = Literal["clock", "bell", "calendar", "woodpecker"]
ICONS: tuple[str, ...] = get_args(Icon)
WEEKDAYS = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}


class ConfigError(Exception):
    """Błąd konfiguracji – komunikat dla administratora."""


def _blank_to_none(value: Any) -> Any:
    """Pola „……” albo puste traktujemy jako nieuzupełnione."""
    if isinstance(value, str) and (not value.strip() or PLACEHOLDER in value):
        return None
    return value


def parse_date_pl(value: str) -> date:
    return datetime.strptime(value.strip(), "%d/%m/%Y").date()


def parse_time(value: str) -> time:
    return datetime.strptime(value.strip(), "%H:%M").time()


def parse_weekly(value: str) -> tuple[int, time]:
    """„MON 08:30” → (0, 08:30)."""
    day, _, hour = value.strip().partition(" ")
    if day.upper() not in WEEKDAYS or not hour:
        raise ValueError(tr("Oczekiwano np. „MON 08:30”, jest: {value}").format(value=repr(value)))
    return WEEKDAYS[day.upper()], parse_time(hour)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CustomNames(_Model):
    decision_type: str = "Decyzja"
    idea_type: str = "Pomysł"
    ideas_status: str = "Pomysły"
    blocked_status: str = "Zablokowane"
    support_field: str = "Wsparcie"


class JiraIds(_Model):
    """Opcjonalne ID z Jiry; gdy puste, wykrywane po nazwach własnych i kategoriach."""

    types: dict[str, str] = Field(default_factory=dict)
    statuses: dict[str, str] = Field(default_factory=dict)
    fields: dict[str, str] = Field(default_factory=dict)

    @field_validator("types", "statuses", "fields", mode="before")
    @classmethod
    def _stringify(cls, value: Any) -> Any:
        if value is None:
            return {}
        return {k: str(v) for k, v in value.items() if _blank_to_none(v) is not None}


class JiraConfig(_Model):
    site: str
    cloud_id: str
    api_base: str = "https://api.atlassian.com/ex/jira/{cloud_id}"
    project_key: str = "PROJ"
    service_account_id: str | None = None
    token_expires: date | None = None
    poll_minutes: int = Field(default=10, ge=1, le=1440)
    custom_names: CustomNames = Field(default_factory=CustomNames)
    ids: JiraIds = Field(default_factory=JiraIds)
    board_id: int | None = None

    @field_validator("service_account_id", "board_id", mode="before")
    @classmethod
    def _optional(cls, value: Any) -> Any:
        return _blank_to_none(value)

    @field_validator("token_expires", mode="before")
    @classmethod
    def _expires(cls, value: Any) -> Any:
        value = _blank_to_none(value)
        return parse_date_pl(value) if isinstance(value, str) else value

    @field_validator("site")
    @classmethod
    def _site(cls, value: str) -> str:
        if PLACEHOLDER in value or not value.startswith("https://"):
            raise ValueError(tr("jira.site musi być pełnym adresem https://….atlassian.net"))
        return value.rstrip("/")

    @property
    def base_url(self) -> str:
        return self.api_base.format(cloud_id=self.cloud_id)


class DiscordConfig(_Model):
    guild_id: int | None = None
    channel_id: int | None = None
    team_role: str | None = "zespol"

    @field_validator("guild_id", "channel_id", "team_role", mode="before")
    @classmethod
    def _optional(cls, value: Any) -> Any:
        return _blank_to_none(value)


class Person(_Model):
    role: str | None = None
    assign_tasks: bool = True
    jira_account_id: str | None = None
    discord_id: int | None = None

    @field_validator("jira_account_id", "discord_id", mode="before")
    @classmethod
    def _optional(cls, value: Any) -> Any:
        return _blank_to_none(value)


class ScheduleConfig(_Model):
    working_hours: str = "08:00-18:00"
    weekly_overview: str | None = "MON 08:30"  # puste = bez przeglądu tygodnia na kanale
    daily_digest: str | None = "09:00"  # puste = bez codziennych przypominajek (zespół korzysta z /moje)
    weekly_summary: str = "FRI 14:00"
    plan_changes_report: str = "08:00"
    team_meeting: str | None = None  # np. „TUE 17:00” – przed spotkaniem krótki brief na kanale
    meeting_brief_before: int = Field(default=60, ge=0, le=600)  # minut przed spotkaniem
    holidays_country: str = "PL"  # święta wolne od pracy (biblioteka holidays), np. PL, DE, GB, US

    @field_validator("weekly_overview", "daily_digest", "team_meeting", mode="before")
    @classmethod
    def _optional(cls, value: Any) -> Any:
        return _blank_to_none(value)

    @model_validator(mode="after")
    def _check(self) -> "ScheduleConfig":
        self.hours  # noqa: B018 – walidacja formatu
        if self.weekly_overview:
            parse_weekly(self.weekly_overview)
        parse_weekly(self.weekly_summary)
        if self.daily_digest:
            parse_time(self.daily_digest)
        parse_time(self.plan_changes_report)
        if self.team_meeting:
            parse_weekly(self.team_meeting)
        return self

    @property
    def hours(self) -> tuple[time, time]:
        start, _, end = self.working_hours.partition("-")
        return parse_time(start), parse_time(end)

    @property
    def daily_time(self) -> time:
        """Pora zadań dziennych; przy wyłączonej przypominajce zostają tylko sprawy koordynacji."""
        return parse_time(self.daily_digest or "09:00")

    @property
    def brief_time(self) -> time | None:
        """Pora briefu: `meeting_brief_before` minut przed spotkaniem, nie wcześniej niż od godzin pracy."""
        if not self.team_meeting:
            return None
        _, meeting = parse_weekly(self.team_meeting)
        base = datetime.combine(date(2000, 1, 1), meeting)
        brief = base - timedelta(minutes=self.meeting_brief_before)
        earliest = self.hours[0]
        return brief.time() if brief.date() == base.date() and brief.time() >= earliest else earliest


class ReminderConfig(_Model):
    task_before_due_days: list[int] = Field(default_factory=lambda: [7])
    task_before_due_workdays: list[int] = Field(default_factory=lambda: [2, 0])
    task_before_start_workdays: list[int] = Field(default_factory=lambda: [1])
    overdue_leader_after_workdays: int = 3
    overdue_coordinator_after_workdays: int = 7
    decision_before_days: list[int] = Field(default_factory=lambda: [7])
    decision_before_workdays: list[int] = Field(default_factory=lambda: [1])
    token_expiry_days: list[int] = Field(default_factory=lambda: [30, 14, 7])


class CoordinatorMessages(_Model):
    """Co bot wysyła koordynacji. Sprawy techniczne (start, błędy, token) idą zawsze."""

    reminders: bool = False  # zadania, decyzje, eskalacje, informacje o blokadach i prośbach
    team_reports: bool = True  # piątkowy raport i zmiany w planie


class ExportsConfig(_Model):
    weekly_xlsx: bool = True
    path: str = "data/exports"


# Nazwy plików, których baza wiedzy nigdy nie indeksuje (fragment nazwy, bez wielkości liter i polskich znaków).
# Instalacja po polsku: polskie i angielskie słowa; po angielsku (language: en): tylko angielskie.
EXCLUDE_NAMES_PL = [
    "budżet", "budzet", "stawk", "wynagrodz", "roboczogodzin", "umow",
    "kosztorys", "faktur", "rachun", "wniosek", "finans",
]
EXCLUDE_NAMES_EN = [
    "budget", "salar", "payroll", "wage", "invoice", "billing", "receipt", "contract", "agreement",
    "financ", "funding", "cost", "estimat", "pricing", "quotation", "timesheet", "hourly",
]


class AIConfig(_Model):
    enabled: bool = False
    ollama_url: str = "http://ollama:11434"
    llm_model: str = "SpeakLeash/bielik-11b-v3.1-instruct:Q8_0"
    embed_model: str = "bge-m3"
    gpu_device: str | None = None
    docs_path: str = "/docs"
    keep_alive: str = "20m"  # po tylu minutach bez pytań model jest zwalniany z pamięci GPU
    questions_per_user_per_day: int = 20
    keep_questions_days: int = 30
    exclude_name_patterns: list[str] = Field(default_factory=lambda: EXCLUDE_NAMES_PL + EXCLUDE_NAMES_EN)

    @field_validator("gpu_device", mode="before")
    @classmethod
    def _optional(cls, value: Any) -> Any:
        value = _blank_to_none(value)
        return None if value is None else str(value)


class BackupConfig(_Model):
    keep_days: int = 14


class Config(_Model):
    language: Literal["pl", "en"] = "pl"  # język bota: komendy, wiadomości, odpowiedzi AI
    icon: Icon = "clock"  # ikona bota: panel administratora i awatar na Discordzie
    timezone: str = "Europe/Warsaw"
    mode: Literal["shadow", "live"] = "shadow"
    # Zaplanowane przejście na tryb live („DD/MM/RRRR GG:MM”): raz, tak jak komenda /mdk-tryb live.
    live_from: datetime | None = None
    variant: Literal["podstawowy", "przedluzenie"] = "podstawowy"
    jira: JiraConfig
    discord: DiscordConfig = Field(default_factory=DiscordConfig)
    people: dict[str, Person]
    leaders: dict[str, str]
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    reminders: ReminderConfig = Field(default_factory=ReminderConfig)
    public_overdue_details: bool = False
    coordinator_messages: CoordinatorMessages = Field(default_factory=CoordinatorMessages)
    exports: ExportsConfig = Field(default_factory=ExportsConfig)
    ai: AIConfig = Field(default_factory=AIConfig)
    backup: BackupConfig = Field(default_factory=BackupConfig)

    @model_validator(mode="before")
    @classmethod
    def _prepare(cls, raw: Any) -> Any:
        """Język przed walidacją (komunikaty błędów), angielskie nazwy roli i nazw w Jirze."""
        if not isinstance(raw, dict):
            return raw
        raw = dict(raw)
        lang = raw.get("language") or "pl"
        if lang in LANGUAGES:
            set_language(lang)
        people = raw.get("people")
        if isinstance(people, dict):
            raw["people"] = {
                name: ({**p, "role": COORDINATOR_ROLE} if isinstance(p, dict) and p.get("role") in COORDINATOR_ALIASES else p)
                for name, p in people.items()
            }
        leaders = raw.get("leaders")
        if isinstance(leaders, dict):
            raw["leaders"] = {k: (COORDINATOR_ROLE if v in COORDINATOR_ALIASES else v) for k, v in leaders.items()}
        if lang == "en" and isinstance(raw.get("jira"), dict):
            jira = dict(raw["jira"])
            jira["custom_names"] = {**CUSTOM_NAMES_EN, **(jira.get("custom_names") or {})}
            raw["jira"] = jira
        if lang == "en" and isinstance(raw.get("ai") or {}, dict):
            ai = dict(raw.get("ai") or {})
            ai.setdefault("exclude_name_patterns", list(EXCLUDE_NAMES_EN))  # lista z config ma pierwszeństwo
            raw["ai"] = ai
        return raw

    @field_validator("live_from", mode="before")
    @classmethod
    def _live_from(cls, value: Any) -> Any:
        value = _blank_to_none(value)
        if isinstance(value, str):
            try:
                return datetime.strptime(value.strip(), "%d/%m/%Y %H:%M")
            except ValueError:
                raise ValueError(tr("live_from: oczekiwano „DD/MM/RRRR GG:MM”")) from None
        return value

    @model_validator(mode="after")
    def _check(self) -> "Config":
        coordinators =[n for n, p in self.people.items() if p.role == COORDINATOR_ROLE]
        if len(coordinators) != 1:
            raise ValueError(tr("Dokładnie jedna osoba musi mieć role: koordynacja"))
        for code, leader in self.leaders.items():
            if leader != COORDINATOR_ROLE and leader not in self.people:
                raise ValueError(tr("leaders.{code}: nieznana osoba {name}").format(code=code, name=repr(leader)))
        return self

    @property
    def coordinator(self) -> str:
        return next(n for n, p in self.people.items() if p.role == COORDINATOR_ROLE)


def config_path() -> Path:
    return Path(os.environ.get("MECZYDUPEK_CONFIG") or ROOT / "config" / "config.yaml")


def data_dir() -> Path:
    path = Path(os.environ.get("MECZYDUPEK_DATA") or ROOT / "data")
    path.mkdir(parents=True, exist_ok=True)
    return path


def parse_config(text: str | bytes, source: str = "config.yaml") -> Config:
    """Tekst YAML → Config. Ta sama walidacja dla bota, przeładowania i panelu administratora."""
    if isinstance(text, bytes):
        text = text.decode("utf-8")
    try:
        raw = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(tr("Błąd składni YAML w {path}:\n{error}").format(path=source, error=exc)) from exc
    if not isinstance(raw, dict):
        raise ConfigError(tr("Błąd w {path}: oczekiwano słownika ustawień").format(path=source))
    try:
        return Config.model_validate(raw)
    except ValueError as exc:
        raise ConfigError(tr("Błąd w {path}:\n{error}").format(path=source, error=exc)) from exc


def load_config(path: Path | None = None) -> Config:
    path = path or config_path()
    if not path.exists():
        raise ConfigError(tr("Brak pliku konfiguracji: {path} (wzór: config/config.example.yaml)").format(path=path))
    cfg = parse_config(path.read_text(encoding="utf-8"), str(path))
    set_language(cfg.language)
    return cfg


@dataclass(frozen=True)
class Secrets:
    jira_token: str | None
    discord_token: str | None

    def __repr__(self) -> str:  # sekrety nigdy w logach
        return (
            f"Secrets(jira_token={'***' if self.jira_token else None}, "
            f"discord_token={'***' if self.discord_token else None})"
        )


def env_file() -> Path | None:
    """Pierwszy istniejący: MECZYDUPEK_ENV, ~/.meczydupek/.env, .env w katalogu projektu."""
    candidates = [
        os.environ.get("MECZYDUPEK_ENV"),
        Path.home() / ".meczydupek" / ".env",
        ROOT / ".env",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    return None


def load_secrets() -> Secrets:
    path = env_file()
    if path:
        load_dotenv(path, override=False, encoding="utf-8")
    return Secrets(
        jira_token=os.environ.get("JIRA_TOKEN", "").strip() or None,
        discord_token=os.environ.get("DISCORD_TOKEN", "").strip() or None,
    )
