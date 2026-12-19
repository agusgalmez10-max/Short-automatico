"""Registro persistente de videos publicados y subidas en curso para no duplicar en YouTube."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..utils import atomic_write_json, read_json


class PublishedRegistry:
    """Guarda state/published.json (por hash SHA-256 y por topic_id) y state/publish_inflight.json."""

    def __init__(self, state_dir: Path | str) -> None:
        self.state_dir = Path(state_dir)
        self.registry_path = self.state_dir / "published.json"
        self.inflight_path = self.state_dir / "publish_inflight.json"

    # --- publicados ---------------------------------------------------- #
    def _load_registry(self) -> dict[str, Any]:
        data = read_json(self.registry_path, None)
        if not isinstance(data, dict):
            data = {"version": 1, "videos": {}, "topics": {}}
        videos = data.get("videos") if isinstance(data.get("videos"), dict) else {}
        topics = data.get("topics") if isinstance(data.get("topics"), dict) else {}
        return {"version": 1, "videos": videos, "topics": topics}

    def find(self, *, sha256: str | None = None, topic_id: str | None = None) -> dict[str, Any] | None:
        """Busca un video ya publicado por hash del MP4 o por id de tema."""
        data = self._load_registry()
        if sha256 and sha256 in data["videos"]:
            record = dict(data["videos"][sha256])
            record["matched_by"] = "sha256"
            return record
        if topic_id and topic_id in data["topics"]:
            record = dict(data["topics"][topic_id])
            record["matched_by"] = "topic_id"
            return record
        return None

    def record_published(self, record: dict[str, Any]) -> None:
        """Registra una subida completada. Requiere sha256 y video_id."""
        data = self._load_registry()
        entry = dict(record)
        entry.pop("matched_by", None)
        sha = entry.get("sha256")
        if sha:
            data["videos"][str(sha)] = entry
        topic_id = entry.get("topic_id")
        if topic_id:
            data["topics"][str(topic_id)] = {**entry, "video_id": entry.get("video_id"), "url": entry.get("url")}
        elif sha:
            # Sin topic_id, indexa por hash para que el registro de temas siga siendo consultable.
            data["topics"][f"sha256:{sha}"] = entry
        atomic_write_json(self.registry_path, data)

    def all_published(self) -> list[dict[str, Any]]:
        return list(self._load_registry()["videos"].values())

    # --- subidas en curso (inflight) ------------------------------------ #
    def _load_inflight(self) -> dict[str, Any]:
        data = read_json(self.inflight_path, None)
        if not isinstance(data, dict) or not isinstance(data.get("uploads"), dict):
            return {"version": 1, "uploads": {}}
        return data

    def get_inflight(self, sha256: str) -> dict[str, Any] | None:
        record = self._load_inflight()["uploads"].get(str(sha256))
        return dict(record) if isinstance(record, dict) else None

    def set_inflight(self, record: dict[str, Any]) -> None:
        sha = str(record.get("sha256") or "")
        if not sha:
            raise ValueError("La subida en curso necesita sha256.")
        data = self._load_inflight()
        data["uploads"][sha] = dict(record)
        atomic_write_json(self.inflight_path, data)

    def clear_inflight(self, sha256: str) -> None:
        data = self._load_inflight()
        if sha256 in data["uploads"]:
            del data["uploads"][sha256]
            atomic_write_json(self.inflight_path, data)


__all__ = ["PublishedRegistry"]
