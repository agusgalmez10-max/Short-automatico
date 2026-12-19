"""Historial persistente de ejecuciones en JSON (state/history.json)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .utils import atomic_write_json, now_iso, read_json


class HistoryStore:
    """Lista de ejecuciones con estado, errores, guion, ruta del video y duración."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, Any]:
        data = read_json(self.path, None)
        if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
            data = {"version": 1, "entries": []}
        return data

    def entries(self) -> list[dict[str, Any]]:
        return list(self.load()["entries"])

    def get(self, run_id: str) -> dict[str, Any] | None:
        for entry in self.entries():
            if entry.get("run_id") == run_id:
                return entry
        return None

    def upsert(self, entry: dict[str, Any]) -> None:
        """Inserta o actualiza una entrada identificada por run_id (la más reciente primero)."""
        data = self.load()
        record = dict(entry)
        record["updated_at"] = now_iso()
        entries = data["entries"]
        for i, existing in enumerate(entries):
            if existing.get("run_id") == record.get("run_id"):
                entries[i] = record
                break
        else:
            entries.insert(0, record)
        atomic_write_json(self.path, data)

    def last(self) -> dict[str, Any] | None:
        entries = self.entries()
        return entries[0] if entries else None
