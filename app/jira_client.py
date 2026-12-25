"""Klient REST Jiry Cloud (wspólny dla importu i bota).

Synchroniczny; bot wywołuje go w osobnym wątku. Token nigdy nie trafia do logów ani wyjątków.
"""

from __future__ import annotations

import logging
import ssl
import time
from typing import Any, Callable, Iterable

import httpx

from .i18n import tr

log = logging.getLogger(__name__)

MAX_RETRIES = 5


class JiraError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(f"Jira {status}: {message}" if status else f"Jira: {message}")
        self.status = status
        self.message = message


class JiraAuthError(JiraError):
    """401/403 – token nieważny, wygasły albo bez uprawnień."""


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.reason_phrase or tr("błąd")
    messages = list(body.get("errorMessages") or [])
    messages += [f"{k}: {v}" for k, v in (body.get("errors") or {}).items()]
    if body.get("message"):
        messages.append(str(body["message"]))
    return "; ".join(messages)[:500] or response.reason_phrase or tr("błąd")


class JiraClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not token:
            raise JiraAuthError(401, "Brak tokenu Jiry (JIRA_TOKEN w .env)")
        self._sleep = sleep
        # Certyfikaty z magazynu systemu (antywirus albo proxy skanujące HTTPS)
        # albo z SSL_CERT_FILE. Weryfikacja zawsze włączona.
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=timeout,
            transport=transport,
            verify=ssl.create_default_context(),
        )

    def close(self) -> None:
        self._http.close()

    # --- niskopoziomowo -------------------------------------------------

    def request(self, method: str, path: str, *, params: dict | None = None, json: Any = None) -> Any:
        retriable = method.upper() == "GET"
        for attempt in range(MAX_RETRIES):
            try:
                response = self._http.request(method, path, params=params, json=json)
            except httpx.TransportError as exc:
                if retriable and attempt < MAX_RETRIES - 1:
                    self._sleep(2**attempt)
                    continue
                raise JiraError(0, tr("błąd połączenia ({error})").format(error=type(exc).__name__)) from None
            if response.status_code == 429 and attempt < MAX_RETRIES - 1:
                # 429 = żądanie odrzucone, więc ponowienie jest bezpieczne także dla POST.
                try:
                    wait = float(response.headers.get("Retry-After", 2**attempt))
                except ValueError:
                    wait = float(2**attempt)
                log.warning("Limit zapytań Jiry, czekam %.0f s", wait)
                self._sleep(min(max(wait, 1.0), 120.0))
                continue
            if response.status_code >= 500 and retriable and attempt < MAX_RETRIES - 1:
                self._sleep(2**attempt)
                continue
            if response.status_code in (401, 403):
                raise JiraAuthError(response.status_code, _error_message(response))
            if response.status_code >= 400:
                raise JiraError(response.status_code, _error_message(response))
            if response.status_code == 204 or not response.content:
                return None
            return response.json()
        raise JiraError(429, tr("limit zapytań – spróbuj później"))

    # --- odczyt ----------------------------------------------------------

    def myself(self) -> dict:
        return self.request("GET", "/rest/api/3/myself")

    def project(self, key: str) -> dict:
        return self.request("GET", f"/rest/api/3/project/{key}")

    def project_statuses(self, key: str) -> list[dict]:
        return self.request("GET", f"/rest/api/3/project/{key}/statuses")

    def createmeta_fields(self, key: str, issue_type_id: str) -> list[dict]:
        fields: list[dict] = []
        start = 0
        while True:
            page = self.request(
                "GET",
                f"/rest/api/3/issue/createmeta/{key}/issuetypes/{issue_type_id}",
                params={"startAt": start, "maxResults": 100},
            )
            batch = page.get("fields") or page.get("values") or []
            fields.extend(batch)
            start += len(batch)
            if not batch or start >= page.get("total", start):
                return fields

    def assignable_users(self, project_key: str) -> list[dict]:
        """Konta, którym można przypisywać zadania w projekcie."""
        return self.request("GET", "/rest/api/3/user/assignable/search", params={"project": project_key, "maxResults": 200})

    def link_types(self) -> list[dict]:
        return self.request("GET", "/rest/api/3/issueLinkType")["issueLinkTypes"]

    def search(self, jql: str, fields: Iterable[str]) -> list[dict]:
        issues: list[dict] = []
        token: str | None = None
        while True:
            body: dict[str, Any] = {"jql": jql, "fields": list(fields), "maxResults": 100}
            if token:
                body["nextPageToken"] = token
            page = self.request("POST", "/rest/api/3/search/jql", json=body)
            issues.extend(page.get("issues", []))
            token = page.get("nextPageToken")
            if page.get("isLast", token is None) or not token:
                return issues

    def get_issue(self, key: str, fields: Iterable[str]) -> dict:
        return self.request("GET", f"/rest/api/3/issue/{key}", params={"fields": ",".join(fields)})

    def transitions(self, key: str) -> list[dict]:
        return self.request("GET", f"/rest/api/3/issue/{key}/transitions")["transitions"]

    def last_comment(self, key: str) -> dict | None:
        page = self.request(
            "GET", f"/rest/api/3/issue/{key}/comment", params={"orderBy": "-created", "maxResults": 1}
        )
        comments = page.get("comments") or []
        return comments[0] if comments else None

    # --- zapis (nic nie usuwamy) ----------------------------------------

    def create_issue(self, fields: dict) -> dict:
        return self.request("POST", "/rest/api/3/issue", json={"fields": fields})

    def edit_issue(
        self, key: str, *, fields: dict | None = None, update: dict | None = None, notify: bool = True
    ) -> None:
        """notify=False przy zmianach masowych – bez e-maili do zespołu (wymaga uprawnień administratora projektu)."""
        body: dict[str, Any] = {}
        if fields:
            body["fields"] = fields
        if update:
            body["update"] = update
        params = None if notify else {"notifyUsers": "false"}
        self.request("PUT", f"/rest/api/3/issue/{key}", params=params, json=body)

    def transition(self, key: str, transition_id: str) -> None:
        self.request("POST", f"/rest/api/3/issue/{key}/transitions", json={"transition": {"id": transition_id}})

    def transition_to(self, key: str, status_id: str) -> None:
        """Przejście do statusu o podanym ID."""
        for item in self.transitions(key):
            if str(item.get("to", {}).get("id")) == str(status_id):
                self.transition(key, item["id"])
                return
        raise JiraError(0, tr("{key}: brak przejścia do statusu {status}").format(key=key, status=status_id))

    def create_link(self, type_name: str, *, inward: str, outward: str) -> None:
        self.request(
            "POST",
            "/rest/api/3/issueLink",
            json={"type": {"name": type_name}, "inwardIssue": {"key": inward}, "outwardIssue": {"key": outward}},
        )

    def add_comment(self, key: str, adf: dict) -> None:
        self.request("POST", f"/rest/api/3/issue/{key}/comment", json={"body": adf})
