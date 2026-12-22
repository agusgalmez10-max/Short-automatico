#!/usr/bin/env python3
"""Reintenta publicar los videos que quedaron con youtube.status='failed' (cupo diario).

Se usa desde el workflow publish_pending.yml: corre cuando YouTube ya liberó cupo,
busca en state/history.json las entradas de video largo / Short avance pendientes
cuyo MP4 ya está en output/ y las publica. Si YouTube todavía rechaza, no falla.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "state" / "history.json"
WANTED_MODES = ("long", "teaser")


def pending() -> list[tuple[str, str]]:
    try:
        data = json.loads(HISTORY.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"No se pudo leer {HISTORY}: {exc}")
        return []
    out: list[tuple[str, str]] = []
    for entry in data.get("entries", []):
        youtube = entry.get("youtube") or {}
        if youtube.get("status") != "failed":
            continue
        if str(entry.get("mode") or "") not in WANTED_MODES:
            continue
        video_path = str(entry.get("video_path") or "")
        if video_path and (ROOT / video_path).is_file():
            out.append((str(entry.get("run_id") or ""), video_path))
    return out


def main() -> int:
    items = pending()
    if not items:
        print("No hay videos pendientes en output/.")
        return 0
    for run_id, video_path in items:
        print(f"Reintentando subida: {run_id} -> {video_path}", flush=True)
        result = subprocess.run(
            [sys.executable, "-m", "shorts", "publish", "--video", video_path, "--visibility", "public"],
            cwd=ROOT,
        )
        print(f"Resultado de {run_id}: codigo {result.returncode}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
