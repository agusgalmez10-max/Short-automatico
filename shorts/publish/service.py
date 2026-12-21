"""Servicio de alto nivel: publicar un MP4 en YouTube y registrar el resultado en historial y manifiesto."""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Callable, Mapping

from .. import __version__
from ..config import Settings
from ..history import HistoryStore
from ..utils import atomic_write_json, now_iso, read_json, slugify
from .base import PublishError, PublishMetadata
from .http import Transport
from .metadata import build_publish_metadata, load_run_context
from .youtube import YouTubePublisher, sha256_file


def _rel(settings: Settings, path: Path) -> str:
    try:
        return str(path.resolve().relative_to(settings.root))
    except ValueError:
        return str(path)


def _resolve_video(settings: Settings, video_path: str | Path) -> Path:
    raw = Path(video_path).expanduser()
    candidates = [raw] if raw.is_absolute() else [Path.cwd() / raw, Path(settings.root) / raw, Path(settings.output_dir) / raw]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return candidates[0].resolve()


def _same_video(settings: Settings, entry: Mapping[str, Any], path: Path) -> bool:
    value = entry.get("video_path")
    if not value:
        return False
    candidate = Path(str(value)).expanduser()
    if not candidate.is_absolute():
        candidate = Path(settings.root) / candidate
    try:
        return candidate.resolve() == path.resolve()
    except OSError:
        return False


def _find_entry(history: HistoryStore, settings: Settings, path: Path) -> dict[str, Any] | None:
    for entry in history.entries():
        if _same_video(settings, entry, path):
            return dict(entry)
    return None


def _update_manifest(run_dir: Path, record: Mapping[str, Any]) -> None:
    manifest_path = run_dir / "manifest.json"
    data = read_json(manifest_path, None)
    if isinstance(data, dict):
        data["publish"] = dict(record)
        try:
            atomic_write_json(manifest_path, data)
        except OSError:
            pass


def _success_record(result: Any) -> dict[str, Any]:
    matched_by = None
    if result.duplicate:
        matched_by = (result.verification or {}).get("matched_by")
    return {
        "status": result.status,  # uploaded | duplicate
        "video_id": result.video_id,
        "url": result.url,
        "title": result.title,
        "visibility": result.visibility,
        "privacy_status": result.visibility,
        "publish_at": result.publish_at,
        "state": result.state,
        "sha256": result.sha256,
        "duplicate": bool(result.duplicate),
        "matched_by": matched_by,
        "attempts": result.attempts,
        "verification": result.verification or {},
        "error": None,
        "updated_at": now_iso(),
    }


def _failure_record(exc: BaseException, metadata: PublishMetadata, sha256: str | None) -> dict[str, Any]:
    return {
        "status": "failed",
        "video_id": getattr(exc, "video_id", None),
        "url": getattr(exc, "url", None),
        "title": metadata.title,
        "visibility": metadata.privacy_status,
        "privacy_status": metadata.privacy_status,
        "publish_at": metadata.publish_at,
        "state": getattr(exc, "state", None),
        "sha256": sha256,
        "duplicate": False,
        "matched_by": None,
        "attempts": None,
        "verification": getattr(exc, "verification", {}) or {},
        "error": f"{type(exc).__name__}: {exc}",
        "error_type": type(exc).__name__,
        "updated_at": now_iso(),
    }


def publish_video(
    settings: Settings,
    video_path: str | Path,
    *,
    visibility: str | None = None,
    publish_at: str | None = None,
    transport: Transport | None = None,
    sleep: Callable[[float], None] = time.sleep,
    logger: logging.Logger | None = None,
    now: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    """Publica un MP4 en YouTube (o detecta que ya estaba publicado) y lo registra en state/history.json.

    `visibility` y `publish_at` sobrescriben SHORTS_YT_VISIBILITY / SHORTS_YT_PUBLISH_AT cuando no son None.
    Lanza PublishError (o subclase) si la publicación falla; el historial queda con youtube.status='failed'.
    """
    log = logger or logging.getLogger("shorts.publish")
    path = _resolve_video(settings, video_path)
    if not path.is_file():
        raise PublishError(f"No existe el video: {video_path}")
    Path(settings.state_dir).mkdir(parents=True, exist_ok=True)

    context = load_run_context(path)
    script: dict[str, Any] = context["script"]
    topic: dict[str, Any] = context["topic"]
    run_id = str(context.get("run_id") or path.parent.name or path.stem)
    topic_id = str(topic.get("id") or script.get("topic_id") or f"video-{slugify(path.stem)}")
    topic["id"] = topic_id
    script.setdefault("topic_id", topic_id)
    run_dir = path.parent

    effective_visibility = visibility if visibility is not None else (settings.yt_visibility or "public")
    effective_publish_at = publish_at if publish_at is not None else (settings.yt_publish_at or None)
    current_time = now() if callable(now) else now
    manifest = context.get("manifest")
    is_short = not (isinstance(manifest, dict) and str(manifest.get("format") or "").lower() == "long")
    # Las compilaciones diarias comparten el id fijo "compilado-historias": cada día es un video nuevo.
    # Se usa una clave única por corrida para que el dedupe por tema no bloquee las de otros días
    # (el mismo MP4 se sigue deduplicando por sha256 y por subida en curso).
    if topic_id == "compilado-historias" or not is_short:
        topic_id = f"{topic_id or 'compilado-historias'}-{slugify(run_id)}"
    metadata = build_publish_metadata(
        script, topic, visibility=effective_visibility, publish_at=effective_publish_at, brand=settings.brand,
        now=current_time, shorts=is_short,
    )
    if metadata.publish_at:
        log.info(
            "Publicación programada: se subirá como privada y se hará pública en %s (publishAt).", metadata.publish_at,
        )

    history = HistoryStore(settings.history_path)
    entry = _find_entry(history, settings, path)
    if entry is None:
        entry = {
            "run_id": run_id if not history.get(run_id) else f"{run_id}-publish",
            "created_at": now_iso(),
            "finished_at": now_iso(),
            "status": "success",
            "mode": "publish-only",
            "topic_id": topic_id,
            "topic": topic.get("subject") or script.get("topic") or path.stem,
            "category": script.get("category") or topic.get("category"),
            "title": script.get("title") or path.stem,
            "video_path": _rel(settings, path),
            "run_dir": _rel(settings, run_dir),
            "duration_seconds": None,
            "errors": [],
            "app_version": __version__,
        }

    sha256: str | None = None
    try:
        sha256 = sha256_file(path)
        publisher = YouTubePublisher(
            settings, transport=transport, sleep=sleep, logger=log, history=history, now=now,
        )
        thumbnail = run_dir / "thumbnail.jpg"
        result = publisher.publish(
            path, metadata,
            context={
                "topic_id": topic_id, "run_id": entry.get("run_id") or run_id, "title": script.get("title"),
                "thumbnail_path": str(thumbnail) if thumbnail.is_file() else None,
            },
        )
    except Exception as exc:
        wrapped: PublishError
        if isinstance(exc, PublishError):
            wrapped = exc
        else:
            wrapped = PublishError(f"Error inesperado al publicar en YouTube: {type(exc).__name__}: {exc}")
        record = _failure_record(exc, metadata, sha256)
        entry["youtube"] = record
        try:
            history.upsert(entry)
        except Exception:
            log.exception("No se pudo guardar el fallo de publicación en el historial.")
        _update_manifest(run_dir, record)
        log.error("Publicación en YouTube fallida para %s: %s", path.name, exc)
        if wrapped is exc:
            raise
        raise wrapped from exc

    record = _success_record(result)
    previous = entry.get("youtube") if isinstance(entry.get("youtube"), dict) else None
    already_recorded = (
        bool(result.duplicate) and previous is not None
        and previous.get("status") in ("uploaded", "duplicate")
        and previous.get("video_id") == result.video_id
    )
    # Si el video ya estaba subido en esta misma entrada, no se pisa el registro original
    # (el historial conserva uploaded como estado de auditoría); el duplicado se informa en la salida.
    if not already_recorded:
        entry["youtube"] = record
        history.upsert(entry)
        _update_manifest(run_dir, record)
    return {
        "ok": True,
        "status": result.status,
        "video_id": result.video_id,
        "url": result.url,
        "duplicate": bool(result.duplicate),
        "matched_by": record.get("matched_by"),
        "state": result.state,
        "title": metadata.title,
        "visibility": result.visibility,
        "publish_at": result.publish_at,
        "sha256": result.sha256,
        "attempts": result.attempts,
        "verification": result.verification,
        "youtube": record,
        "entry": entry,
        "video_path": str(path),
        "result": result,
    }


__all__ = ["publish_video"]
