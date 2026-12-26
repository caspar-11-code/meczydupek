"""Warstwa Discorda: komendy slash (tylko na serwerze zespołu) i wysyłka wiadomości."""

from __future__ import annotations

import asyncio
import inspect
import logging
from datetime import date, datetime, timedelta
from typing import Any, Awaitable, Callable

import discord
from discord import app_commands

from . import __version__
from .actions import ActionError, Actions, Actor, Result
from .i18n import N_, bot_name, choice, cmd, language, param, tr
from .jira_client import JiraAuthError, JiraError
from .messages import fmt_date, split_message
from .service import CHANNEL, Outgoing, Service, sanitize

log = logging.getLogger(__name__)

NOT_TEAM = N_("Ten bot działa tylko dla zespołu {project}.")  # w użyciu: tr(NOT_TEAM).format(project=…)
ADMIN_ONLY = N_("Tę komendę ma tylko koordynacja.")


class MeczydupekBot(discord.Client):
    def __init__(
        self,
        service: Service,
        actions: Actions,
        *,
        assistant: Any = None,
        on_first_ready: Callable[[], Awaitable[None]] | None = None,
    ):
        intents = discord.Intents.none()
        intents.guilds = True  # wystarczy: komendy slash i wysyłka, bez treści wiadomości
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        if not service.cfg.discord.guild_id:
            raise ValueError(tr("Uzupełnij discord.guild_id w config.yaml"))
        self.service = service
        self.actions = actions
        self.assistant = assistant
        self.on_first_ready = on_first_ready
        self.write_lock = asyncio.Lock()
        self.recent_errors: list[str] = []
        self._ready_once = False
        self.guild_object = discord.Object(id=service.cfg.discord.guild_id)
        self.tree = app_commands.CommandTree(self)
        register_commands(self)

    async def setup_hook(self) -> None:
        await self.tree.sync(guild=self.guild_object)

    async def on_ready(self) -> None:
        log.info("Zalogowany na Discordzie jako %s", self.user)
        if not self._ready_once:
            self._ready_once = True
            if self.on_first_ready:
                await self.on_first_ready()

    def note_error(self, text: str) -> None:
        self.recent_errors = (self.recent_errors + [f"{self.service.now():%d/%m %H:%M} {text}"])[-5:]

    # --- kto pisze -----------------------------------------------------------

    def identify(self, interaction: discord.Interaction) -> Actor | None:
        """Tylko serwer zespołu; osoby z config albo z rolą zespołu (serwer jest firmowy)."""
        if interaction.guild_id != self.service.cfg.discord.guild_id:
            return None
        name = self.service.people.by_discord(interaction.user.id)
        if name:
            return Actor(name)
        role = self.service.cfg.discord.team_role
        roles = getattr(interaction.user, "roles", [])
        if role and any(r.name.lower() == role.lower() for r in roles):
            # Nazwę na serwerze każdy zmienia sam, więc obok stoi nazwa konta – nikt nie podpisze się jako ktoś z zespołu.
            account = getattr(interaction.user, "name", None) or interaction.user.id
            return Actor(f"{interaction.user.display_name} (@{account})", known=False)
        return None

    def is_admin(self, actor: Actor) -> bool:
        return actor.known and self.service.people.is_coordinator(actor.name)

    # --- wykonanie komendy ------------------------------------------------------

    async def execute(
        self,
        interaction: discord.Interaction,
        command: str,
        call: Callable[..., Result],
        *,
        write: bool = False,
        admin: bool = False,
        live: bool = False,
    ) -> None:
        """live=True: komenda dostaje funkcję progress(text) i pokazuje odpowiedź w trakcie (AI)."""
        actor = self.identify(interaction)
        if actor is None:
            await interaction.response.send_message(
                tr(NOT_TEAM).format(project=self.service.cfg.jira.project_key), ephemeral=True
            )
            return
        self.service.store.log_command(actor.name, interaction.user.id, command, self.service.now())
        if admin and not self.is_admin(actor):
            await interaction.response.send_message(tr(ADMIN_ONLY), ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        shown = False
        if live:
            loop = asyncio.get_running_loop()
            base = call

            def progress(text: str) -> None:
                nonlocal shown
                shown = True
                future = asyncio.run_coroutine_threadsafe(
                    interaction.edit_original_response(content=split_message(sanitize(text))[0]), loop
                )
                try:
                    future.result(timeout=10)
                except Exception:  # podgląd nie może przerwać odpowiedzi
                    log.debug("Nie udało się odświeżyć odpowiedzi", exc_info=True)

            def call(actor: Actor) -> Result:
                return base(actor, progress)

        try:
            if write:
                async with self.write_lock:
                    result = await asyncio.to_thread(call, actor)
            else:
                result = await asyncio.to_thread(call, actor)
        except ActionError as exc:
            result = Result(str(exc))
        except JiraAuthError:
            self.note_error(tr("Jira: odrzucony token"))
            await self.alert_auth()
            result = Result(tr("Jira odrzuciła połączenie (token). Koordynacja dostała informację."))
        except JiraError as exc:
            log.warning("Błąd Jiry w /%s: %s", command, exc)
            self.note_error(f"/{cmd(command)}: {exc}")
            result = Result(tr("Jira nie przyjęła zmiany. Spróbuj za chwilę albo zrób to w Jirze."))
        except RuntimeError as exc:
            log.warning("/%s: %s", command, exc)
            result = Result(tr("Bot jeszcze łączy się z Jirą – spróbuj za chwilę."))
        except Exception as exc:  # komenda nie może wywrócić bota
            log.exception("Błąd w /%s", command)
            self.note_error(f"/{cmd(command)}: {type(exc).__name__}")
            result = Result(tr("Coś poszło nie tak – koordynacja zajrzy do logów."))
        chunks = split_message(sanitize(result.reply))[:8]
        if shown and chunks:
            await interaction.edit_original_response(content=chunks.pop(0))  # podgląd zamienia się w odpowiedź
        for chunk in chunks:
            await interaction.followup.send(chunk, ephemeral=True)
        for out in result.notify:
            await self.dispatch_outgoing(out)

    # --- wysyłka -------------------------------------------------------------------

    async def dispatch_outgoing(self, out: Outgoing, day: date | None = None) -> bool:
        delivered = True
        for recipient, text in self.service.route(out):
            if recipient == CHANNEL:
                delivered = await self.send_channel(text) and delivered
            else:
                delivered = await self.send_person(recipient, text) and delivered
        if delivered:
            self.service.mark_delivered(out, day or self.service.today())
        return delivered

    async def send_channel(self, text: str) -> bool:
        channel_id = self.service.cfg.discord.channel_id
        if not channel_id:
            log.warning("Brak discord.channel_id – wiadomość na kanał pominięta")
            return False
        try:
            channel = self.get_channel(channel_id) or await self.fetch_channel(channel_id)
            for chunk in split_message(text):
                await channel.send(chunk, suppress_embeds=True)
        except discord.HTTPException as exc:
            log.error("Nie udało się wysłać na kanał: %s", exc)
            self.note_error(tr("kanał: {status}").format(status=exc.status))
            return False
        return True

    async def send_person(self, name: str, text: str) -> bool:
        discord_id = self.service.people.discord_id(name)
        if not discord_id:
            log.warning("Brak discord_id w config: %s", name)
            await self.report_unreachable(name, tr("brak ID Discorda w konfiguracji"))
            return False
        try:
            user = self.get_user(discord_id) or await self.fetch_user(discord_id)
            for chunk in split_message(text):
                await user.send(chunk, suppress_embeds=True)
            return True
        except discord.Forbidden:
            # Wiadomości prywatne zablokowane: oznaczenie na kanale bez szczegółów.
            log.warning("DM zablokowane: %s", name)
            self.note_error(tr("DM zablokowane: {name}").format(name=name))
            if self.service.mode == "live":
                await self._mention(discord_id)
            await self.report_unreachable(name, tr("zablokowane wiadomości prywatne od członków serwera"))
            return True
        except discord.HTTPException as exc:
            log.error("DM do %s nieudany: %s", name, exc)
            self.note_error(f"DM {name}: {exc.status}")
            return False

    async def _mention(self, discord_id: int) -> None:
        channel_id = self.service.cfg.discord.channel_id
        if not channel_id:
            return
        try:
            channel = self.get_channel(channel_id) or await self.fetch_channel(channel_id)
            await channel.send(
                tr("<@{id}> – masz przypomnienie, wpisz /moje").format(id=discord_id),
                allowed_mentions=discord.AllowedMentions(users=[discord.Object(id=discord_id)]),
            )
        except discord.HTTPException as exc:
            log.error("Nie udało się oznaczyć na kanale: %s", exc)

    async def report_unreachable(self, name: str, why: str) -> None:
        if self.service.people.is_coordinator(name):
            return
        key = f"unreachable:{name}:{self.service.today().isoformat()}"
        if self.service.store.was_sent(key):
            return
        self.service.store.mark_sent(key, self.service.today())
        await self.send_person(self.service.people.coordinator, tr("Nie mogę napisać do {name}: {why}.").format(name=name, why=why))

    async def notify_coordinator(self, text: str) -> None:
        await self.send_person(self.service.people.coordinator, text)

    async def alert_auth(self) -> None:
        """401/403 z Jiry → wiadomość do koordynacji najwyżej co 30 minut."""
        now = self.service.now()
        last = self.service.store.get("last_auth_alert")
        if last and now - datetime.fromisoformat(last) < timedelta(minutes=30):
            return
        self.service.store.set("last_auth_alert", now.isoformat())
        await self.notify_coordinator(
            tr("Jira odrzuca token bota (401/403). Pracuję na ostatnim odczytanym stanie – sprawdź token w .env.")
        )

    # --- teksty administracyjne -------------------------------------------------

    def status_text(self) -> str:
        cfg = self.service.cfg
        lines = [tr("{bot} {version} · tryb: {mode} · język: {language}").format(
            bot=bot_name(), version=__version__, mode=self.service.mode, language=language()
        )]
        planned = self.service.live_planned()
        if planned and self.service.mode != "live":
            lines.append(tr("Przejście na tryb live zaplanowane: {date} {time}").format(
                date=fmt_date(planned.date()), time=f"{planned:%H:%M}"
            ))
        last = self.service.store.get("last_sync")
        when = f"{datetime.fromisoformat(last):%d/%m/%Y %H:%M}" if last else tr("jeszcze nie było")
        lines.append(tr("Ostatni odczyt Jiry: {when} ({count} elementów)").format(when=when, count=len(self.service.items)))
        if cfg.jira.token_expires:
            left = (cfg.jira.token_expires - self.service.today()).days
            lines.append(tr("Token Jiry ważny do {date} (za {days} dni)").format(date=fmt_date(cfg.jira.token_expires), days=left))
        else:
            lines.append(tr("Token Jiry: brak daty wygaśnięcia w config"))
        missing = [n for n, p in cfg.people.items() if not p.discord_id]
        if missing:
            lines.append(tr("Brak ID Discorda: {names}").format(names=", ".join(missing)))
        missing_jira = [n for n, p in cfg.people.items() if p.assign_tasks and not p.jira_account_id]
        if missing_jira:
            lines.append(tr("Brak konta Jiry: {names}").format(names=", ".join(missing_jira)))
        lines.append(tr("AI: włączone") if self.assistant else tr("AI: wyłączone"))
        if self.recent_errors:
            lines += [tr("Ostatnie błędy:"), *[f"• {e}" for e in self.recent_errors]]
        return "\n".join(lines)

    # --- działania wspólne dla komend /mdk-* i panelu administratora ---------------

    def sync_text(self) -> str:
        return tr("Odczytano elementów: {count}").format(count=self.service.sync())

    def switch_mode(self, tryb: str) -> Result:
        previous = self.service.mode
        self.service.set_mode(tryb)
        notify = self.service.launch(self.service.today()) if tryb == "live" and previous != "live" else []
        extra = tr(" Wysyłam jednorazowe listy zadań: {count}.").format(count=len(notify)) if notify else ""
        return Result(tr("Tryb: {mode}.").format(mode=tryb) + extra, notify)

    def reindex_text(self, approve: bool = False, names: list[str] | None = None) -> str:
        if self.assistant is None:
            return tr("AI jest wyłączone (ai.enabled: false).")
        return self.assistant.approve_and_reindex(names) if approve else self.assistant.reindex()

    async def member_status(self, discord_id: int | None) -> str:
        """Czy osoba jest na serwerze zespołu: ok | missing | not_set | unknown (bez uprzywilejowanych intencji)."""
        if not discord_id:
            return "not_set"
        try:
            guild_id = self.service.cfg.discord.guild_id
            guild = self.get_guild(guild_id) or await self.fetch_guild(guild_id)
            await guild.fetch_member(discord_id)
            return "ok"
        except discord.NotFound:
            return "missing"
        except discord.HTTPException:
            return "unknown"

    async def set_avatar(self, image: bytes) -> None:
        """Awatar konta bota (prośba z panelu). Discord ogranicza częstość zmian – wtedy czytelny powód zamiast błędu."""
        if self.user is None:
            raise ValueError(tr("Bot nie jest jeszcze połączony z Discordem – spróbuj za chwilę."))
        try:
            await asyncio.wait_for(self.user.edit(avatar=image), timeout=30)
        except (discord.HTTPException, asyncio.TimeoutError) as exc:
            reason = getattr(exc, "text", "") or type(exc).__name__
            raise ValueError(
                tr("Discord nie przyjął nowego awatara – spróbuj później ({reason}).").format(reason=reason[:200])
            ) from None

    def preview_text(self, days: int) -> str:
        batch = self.service.preview(self.service.today(), days)
        if not batch:
            return tr("W tym okresie nie ma nic do wysłania.")
        parts = []
        for day, out in batch:
            parts.append(f"**{fmt_date(day)} → {tr('kanał') if out.to == CHANNEL else out.to}**\n{out.text}")
        return "\n\n".join(parts)


def localized(func):
    """Nazwy pól na Discordzie w języku bota (parametry funkcji mają nazwy polskie; `ref` = pole „id”)."""
    if language() == "pl":
        return func
    names = [p for p in inspect.signature(func).parameters if p not in ("interaction", "ref")]
    renames = {p: param(p) for p in names if param(p) != p}
    return app_commands.rename(**renames)(func) if renames else func


def options(*values: str) -> list[app_commands.Choice[str]]:
    """Wybór z listy: wartość wewnętrzna (polska), nazwa w języku bota."""
    return [app_commands.Choice(name=choice(v), value=v) for v in values]


def register_commands(bot: MeczydupekBot) -> None:
    tree = bot.tree
    guild = bot.guild_object
    actions = bot.actions
    service = bot.service
    admin_permissions = discord.Permissions(administrator=True)

    def command(name: str, description: str):
        """Komenda zespołu: nazwa wewnętrzna (polska) → nazwa w języku bota."""
        def decorator(func):
            return tree.command(name=cmd(name), description=tr(description), guild=guild)(localized(func))

        return decorator

    async def ref_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        if bot.identify(interaction) is None:
            return []
        wanted = current.lower()
        found = [
            i for i in service.items.values()
            if i.kind != "epic" and (wanted in i.ref.lower() or wanted in i.summary.lower())
        ]
        found.sort(key=lambda i: (not i.ref.lower().startswith(wanted), i.done, i.ref))
        return [app_commands.Choice(name=sanitize(i.summary)[:100], value=i.ref) for i in found[:25]]

    def with_ref(command):
        command = app_commands.rename(ref="id")(command)
        command = app_commands.describe(ref=tr("ID z planu (np. R1-02) albo klucz Jiry"))(command)
        return app_commands.autocomplete(ref=ref_autocomplete)(command)

    @command("moje", N_("Moje zadania i decyzje"))
    @app_commands.choices(zakres=options("tydzien", "miesiac", "wszystko"))
    async def moje(interaction: discord.Interaction, zakres: str = "miesiac"):
        await bot.execute(interaction, "moje", lambda a: actions.moje(a, zakres))

    @command("zadanie", N_("Szczegóły zadania albo decyzji"))
    @with_ref
    async def zadanie(interaction: discord.Interaction, ref: str):
        await bot.execute(interaction, "zadanie", lambda a: actions.zadanie(ref))

    @command("wtoku", N_("Ustaw status W toku"))
    @with_ref
    async def wtoku(interaction: discord.Interaction, ref: str):
        await bot.execute(interaction, "wtoku", lambda a: actions.wtoku(a, ref), write=True)

    @command("zrobione", N_("Ustaw status Gotowe"))
    @with_ref
    async def zrobione(interaction: discord.Interaction, ref: str, komentarz: str | None = None):
        await bot.execute(interaction, "zrobione", lambda a: actions.zrobione(a, ref, komentarz), write=True)

    @command("blokada", N_("Zgłoś blokadę"))
    @with_ref
    async def blokada(interaction: discord.Interaction, ref: str, opis: str):
        await bot.execute(interaction, "blokada", lambda a: actions.blokada(a, ref, opis), write=True)

    @command("odblokuj", N_("Z Zablokowane do W toku"))
    @with_ref
    async def odblokuj(interaction: discord.Interaction, ref: str):
        await bot.execute(interaction, "odblokuj", lambda a: actions.odblokuj(a, ref), write=True)

    @command("nieaktualne", N_("Zamknij coś, co straciło sens (nie liczy się jako zrobione)"))
    @with_ref
    async def nieaktualne(interaction: discord.Interaction, ref: str, powod: str):
        await bot.execute(interaction, "nieaktualne", lambda a: actions.nieaktualne(a, ref, powod), write=True)

    @command("przesun", N_("Poproś o inny termin (decyduje lider albo koordynacja)"))
    @with_ref
    async def przesun(interaction: discord.Interaction, ref: str, miesiac: str, powod: str):
        await bot.execute(interaction, "przesun", lambda a: actions.przesun(a, ref, miesiac, powod), write=True)

    @command("pomysl", N_("Zapisz pomysł w Jirze"))
    async def pomysl(interaction: discord.Interaction, tekst: str):
        await bot.execute(interaction, "pomysl", lambda a: actions.pomysl(a, tekst), write=True)

    @command("dodaj", N_("Nowe zadanie (do akceptacji przez kogoś z zespołu)"))
    @app_commands.describe(
        epik=tr("Obszar planu, np. R3, ORG, P8 – można zostawić puste"),
        termin=tr("Oczekiwany termin: DD/MM/RRRR albo MM/RRRR"),
    )
    async def dodaj(
        interaction: discord.Interaction, tytul: str, epik: str | None = None, opis: str | None = None,
        termin: str | None = None,
    ):
        await bot.execute(interaction, "dodaj", lambda a: actions.dodaj(a, tytul, epik, opis, termin), write=True)

    @command("akceptuj", N_("Akceptacja nowego zadania (każdy z zespołu)"))
    @app_commands.describe(okno=tr("MM/RRRR–MM/RRRR; puste = od dziś do terminu z /dodaj"))
    async def akceptuj(interaction: discord.Interaction, klucz: str, osoba: str, okno: str | None = None):
        await bot.execute(interaction, "akceptuj", lambda a: actions.akceptuj(a, klucz, osoba, okno), write=True)

    @command("ustalenia", N_("Otwarte decyzje"))
    async def ustalenia(interaction: discord.Interaction):
        await bot.execute(interaction, "ustalenia", lambda a: actions.ustalenia())

    @command("ustalone", N_("Ustalenia (Z)"))
    async def ustalone(interaction: discord.Interaction, szukaj: str | None = None):
        await bot.execute(interaction, "ustalone", lambda a: actions.ustalone(szukaj))

    @command("podsumowanie", N_("Podsumowanie na żądanie"))
    @app_commands.choices(zakres=options("tydzien", "miesiac"))
    async def podsumowanie(interaction: discord.Interaction, zakres: str = "tydzien"):
        await bot.execute(interaction, "podsumowanie", lambda a: actions.podsumowanie(zakres))

    @command("urlop", N_("Wstrzymaj przypomnienia (DD/MM/RRRR)"))
    async def urlop(interaction: discord.Interaction, od: str, do: str, osoba: str | None = None):
        await bot.execute(interaction, "urlop", lambda a: actions.urlop(a, od, do, osoba), write=True)

    @command("plan", N_("Linki do tablicy i osi czasu"))
    async def plan(interaction: discord.Interaction):
        await bot.execute(interaction, "plan", lambda a: actions.plan())

    @command("pomoc", N_("Lista komend"))
    async def pomoc(interaction: discord.Interaction):
        await bot.execute(
            interaction, "pomoc", lambda a: actions.pomoc(admin=bot.is_admin(a), ai=bot.assistant is not None)
        )

    def admin_command(name: str, description: str):
        def decorator(func):
            func = app_commands.default_permissions(admin_permissions)(localized(func))
            return tree.command(name=cmd(name), description=tr(description), guild=guild)(func)

        return decorator

    @admin_command("mdk-status", N_("Stan bota"))
    async def mdk_status(interaction: discord.Interaction):
        await bot.execute(interaction, "mdk-status", lambda a: Result(bot.status_text()), admin=True)

    @admin_command("mdk-sync", N_("Odczyt Jiry teraz"))
    async def mdk_sync(interaction: discord.Interaction):
        await bot.execute(interaction, "mdk-sync", lambda a: Result(bot.sync_text()), write=True, admin=True)

    @admin_command("mdk-podglad", N_("Co bot wyśle w najbliższych dniach"))
    async def mdk_podglad(interaction: discord.Interaction, dni: app_commands.Range[int, 1, 31] = 7):
        await bot.execute(interaction, "mdk-podglad", lambda a: Result(bot.preview_text(dni)), admin=True)

    @admin_command("mdk-oglos", N_("Ogłoś ostatnie zmiany w planie na kanale"))
    async def mdk_oglos(interaction: discord.Interaction):
        await bot.execute(interaction, "mdk-oglos", lambda a: actions.oglos(), admin=True)

    @admin_command("mdk-tryb", N_("Tryb próbny (shadow) albo normalny (live)"))
    @app_commands.choices(tryb=options("shadow", "live"))
    async def mdk_tryb(interaction: discord.Interaction, tryb: str):
        await bot.execute(interaction, "mdk-tryb", lambda a: bot.switch_mode(tryb), write=True, admin=True)

    @admin_command("mdk-reindeks", N_("Przebuduj indeks wiedzy AI (Jira i dokumenty)"))
    @app_commands.describe(nowe=tr("Nowe pliki w katalogu dokumentów: pokaz (domyślnie) albo zatwierdz do indeksu"))
    @app_commands.choices(nowe=options("pokaz", "zatwierdz"))
    async def mdk_reindeks(interaction: discord.Interaction, nowe: str = "pokaz"):
        await bot.execute(
            interaction, "mdk-reindeks", lambda a: Result(bot.reindex_text(nowe == "zatwierdz")), admin=True
        )

    if bot.assistant is None:
        return

    @command("zapytaj", N_("Pytanie o projekt (AI lokalnie na serwerze)"))
    async def zapytaj(interaction: discord.Interaction, pytanie: str):
        await bot.execute(
            interaction, "zapytaj", lambda a, progress: Result(bot.assistant.ask(a.name, pytanie, progress)), live=True
        )

    @command("podpowiedz", N_("Propozycje kolejnych kroków (AI)"))
    @with_ref
    async def podpowiedz(interaction: discord.Interaction, ref: str):
        await bot.execute(
            interaction,
            "podpowiedz",
            lambda a, progress: Result(bot.assistant.suggest(a.name, actions.find(ref), progress)),
            live=True,
        )
