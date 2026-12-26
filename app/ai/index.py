"""Indeks fragmentów: SQLite + numpy (podobieństwo cosinusowe)."""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Fragment:
    ref: str  # klucz Jiry / ID albo nazwa pliku
    text: str


class Index:
    def __init__(self, path: Path | str):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS chunks (ref TEXT, text TEXT, vector BLOB)")
        self._db.commit()

    @staticmethod
    def _normalize(vector: list[float]) -> np.ndarray:
        array = np.asarray(vector, dtype=np.float32)
        norm = float(np.linalg.norm(array))
        return array / norm if norm else array

    def replace(self, fragments: list[Fragment], vectors: list[list[float]]) -> None:
        rows = [(f.ref, f.text, self._normalize(v).tobytes()) for f, v in zip(fragments, vectors, strict=True)]
        with self._lock, self._db:
            self._db.execute("DELETE FROM chunks")
            self._db.executemany("INSERT INTO chunks VALUES (?, ?, ?)", rows)

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]

    def search(self, vector: list[float], limit: int = 6) -> list[tuple[float, Fragment]]:
        with self._lock:
            rows = self._db.execute("SELECT ref, text, vector FROM chunks").fetchall()
        if not rows:
            return []
        matrix = np.vstack([np.frombuffer(blob, dtype=np.float32) for _, _, blob in rows])
        scores = matrix @ self._normalize(vector)
        best = np.argsort(scores)[::-1][:limit]
        return [(float(scores[i]), Fragment(rows[i][0], rows[i][1])) for i in best]
