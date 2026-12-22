#!/usr/bin/env python3
"""Publica el MP4 del dia cuyo manifiesto tenga el formato indicado (short o long).

Se usa desde los workflows publish_short.yml / publish_long.yml: descargan el
artefacto del dia a output/ y publican solo el video largo o solo el Short avance.
Evita publicaciones duplicadas porque `python -m shorts publish` deduplica por sha256.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WANTED = {"short", "long"}


def candidates(fmt: str) -> list[Path]:
    out: list[Path] = []
    for manifest in (ROOT / "output").rglob("manifest.json"):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except Exception:
            continue
        if str(data.get("format") or "").lower() != fmt:
            continue
        video_file = None
        video = data.get("video") if isinstance(data.get("video"), dict) else {}
        if isinstance(video, dict):
            video_file = video.get("file")
        run_dir = manifest.parent
        if video_file:
            mp4 = run_dir / str(video_file)
            if mp4.is_file():
                out.append(mp4)
                continue
        # Respaldo: cualquier MP4 de la carpeta.
        mp4s = sorted(run_dir.glob("*.mp4"))
        if mp4s:
            out.append(mp4s[0])
    return out


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in WANTED:
        print("Uso: publish_by_format.py {short|long}", file=sys.stderr)
        return 2
    fmt = sys.argv[1]
    items = candidates(fmt)
    if not items:
        print(f"No hay MP4 con formato '{fmt}' en output/.")
        return 0
    for mp4 in items:
        print(f"Publicando ({fmt}): {mp4}", flush=True)
        result = subprocess.run(
            [sys.executable, "-m", "shorts", "publish", "--video", str(mp4), "--visibility", "public"],
            cwd=ROOT,
        )
        print(f"Resultado de {mp4.name}: codigo {result.returncode}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
