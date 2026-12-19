"""Prueba REAL opcional contra la API de YouTube (no se ejecuta por defecto).

Requiere credenciales reales en el entorno o en .env:
  GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN
y un MP4 ya generado (por defecto el de muestra de output/2026-12-19_hipo/).

Uso recomendado (empezar en privado para no publicar por accidente):
  SHORTS_RUN_LIVE_PUBLISH=1 SHORTS_LIVE_VISIBILITY=private \\
    python -m pytest -q tests/test_publish_live.py

Variables opcionales:
  SHORTS_LIVE_VIDEO=RUTA_AL_MP4   (si no, usa el primer output/*/*.mp4 que encuentre)
  SHORTS_LIVE_VISIBILITY=private  (public | private | unlisted; por defecto private)
  SHORTS_LIVE_PUBLISH_AT=ISO8601  (opcional; si se define, se sube privado y programado)
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from shorts.config import Settings
from shorts.publish import publish_video

ROOT = Path(__file__).resolve().parents[1]
RUN_LIVE = os.environ.get("SHORTS_RUN_LIVE_PUBLISH") == "1"


def _live_video() -> Path | None:
    explicit = os.environ.get("SHORTS_LIVE_VIDEO")
    if explicit:
        candidate = Path(explicit).expanduser()
        return candidate if candidate.is_file() else None
    matches = sorted((ROOT / "output").glob("*/*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    return matches[0] if matches else None


@pytest.mark.skipif(not RUN_LIVE, reason="Prueba real opcional. Actívala con SHORTS_RUN_LIVE_PUBLISH=1 (requiere credenciales reales).")
def test_live_youtube_publish():
    settings = Settings.from_env(ROOT)
    missing = settings.missing_youtube_credentials()
    if missing:
        pytest.skip("Faltan credenciales reales para la prueba en vivo: " + ", ".join(missing))
    video = _live_video()
    if video is None:
        pytest.skip("No hay ningún MP4 en output/. Genera uno con: python -m shorts make --auto")
    result = publish_video(
        settings, video,
        visibility=os.environ.get("SHORTS_LIVE_VISIBILITY", "private"),
        publish_at=os.environ.get("SHORTS_LIVE_PUBLISH_AT") or None,
    )
    assert result["ok"] is True
    assert result["status"] in ("uploaded", "duplicate")
    assert result["video_id"], "YouTube debe devolver un ID de video"
    assert result["url"] == f"https://youtube.com/shorts/{result['video_id']}"
    assert result["state"] in ("processing", "private", "unlisted", "published", "unknown")
    print("\nResultado real:", {k: result[k] for k in ("status", "video_id", "url", "state", "visibility", "publish_at")})
