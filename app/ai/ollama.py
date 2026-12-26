"""Minimalny klient Ollamy (tylko w sieci wewnętrznej Compose)."""

from __future__ import annotations

import json
from collections.abc import Iterator

import httpx

from ..i18n import tr


class OllamaError(Exception):
    pass


class OllamaClient:
    def __init__(
        self, url: str, *, timeout: float = 300.0, transport: httpx.BaseTransport | None = None, keep_alive: str = "20m"
    ):
        self.keep_alive = keep_alive  # po tym czasie bez pytań Ollama zwalnia model z pamięci GPU
        self._http = httpx.Client(base_url=url.rstrip("/"), timeout=timeout, transport=transport, trust_env=False)

    def _post(self, path: str, body: dict) -> dict:
        try:
            response = self._http.post(path, json=body)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise OllamaError(tr("Ollama niedostępna ({error})").format(error=type(exc).__name__)) from None
        return response.json()

    def _chat_body(self, model: str, system: str, user: str, temperature: float, num_ctx: int, stream: bool) -> dict:
        return {
            "model": model,
            "stream": stream,
            "keep_alive": self.keep_alive,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "options": {"temperature": temperature, "num_ctx": num_ctx},
        }

    def chat(self, model: str, system: str, user: str, *, temperature: float = 0.2, num_ctx: int = 8192) -> str:
        body = self._chat_body(model, system, user, temperature, num_ctx, stream=False)
        return self._post("/api/chat", body).get("message", {}).get("content", "").strip()

    def chat_stream(
        self, model: str, system: str, user: str, *, temperature: float = 0.2, num_ctx: int = 8192
    ) -> Iterator[str]:
        """Kolejne kawałki odpowiedzi, w miarę jak model je pisze."""
        body = self._chat_body(model, system, user, temperature, num_ctx, stream=True)
        try:
            with self._http.stream("POST", "/api/chat", json=body) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line.strip():
                        continue
                    part = json.loads(line)
                    if part.get("error"):
                        raise OllamaError(tr("Ollama: błąd generowania"))
                    piece = part.get("message", {}).get("content", "")
                    if piece:
                        yield piece
                    if part.get("done"):
                        return
        except httpx.HTTPError as exc:
            raise OllamaError(tr("Ollama niedostępna ({error})").format(error=type(exc).__name__)) from None

    def is_loaded(self, model: str) -> bool:
        """Czy model jest już w pamięci GPU (wtedy odpowiedź zaczyna się od razu)."""
        try:
            response = self._http.get("/api/ps", timeout=5.0)
            response.raise_for_status()
        except httpx.HTTPError:
            return True  # nie wiemy – bez komunikatu o wczytywaniu
        names = {m.get(k, "") for m in response.json().get("models", []) for k in ("name", "model")}
        return model in names

    def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), 32):
            batch = texts[start : start + 32]
            found = self._post("/api/embed", {"model": model, "input": batch, "keep_alive": self.keep_alive}).get("embeddings") or []
            if len(found) != len(batch):  # inaczej reszta dokumentów wypadłaby z indeksu bez śladu
                raise OllamaError(tr("Ollama: niepełna odpowiedź"))
            vectors += found
        return vectors
