#!/usr/bin/env python3
"""Publica el MP4 del dia cuyo manifiesto tenga el formato indicado (short o long).

Se usa desde los workflows publish_short.yml / publish_long.yml: descargan el
artefacto a output/ y publican solo el video largo o solo el Short avance.
Publica como maximo UN video por corrida: el del run_id mas reciente, y solo si
su manifiesto declara arte stickman 2D dibujado por codigo (nunca 3D ni imagenes
de personas). Evita republicar videos viejos que queden en output/.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WANTED = {"short", "long"}
STICKMAN_MODE = "stickman"


def _video_for_manifest(run_dir: Path, data: dict) -> Path | None:
    video_file = None
    video = data.get("video") if isinstance(data.get("video"), dict) else {}
    if isinstance(video, dict):
        video_file = video.get("file")
    if video_file:
        mp4 = run_dir / str(video_file)
        if mp4.is_file():
            return mp4
    # Respaldo: cualquier MP4 de la carpeta.
    mp4s = sorted(run_dir.glob("*.mp4"))
    return mp4s[0] if mp4s else None


def candidates(fmt: str, root: Path | None = None) -> list[Path]:
    """Devuelve los MP4 del formato pedido con arte stickman 2D, del mas viejo al mas nuevo."""
    base = root or ROOT
    out: list[tuple[str, Path]] = []
    for manifest in (base / "output").rglob("manifest.json"):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except Exception:
            continue
        if str(data.get("format") or "").lower() != fmt:
            continue
        art = data.get("art") if isinstance(data.get("art"), dict) else {}
        if str(art.get("mode") or "").strip().lower() != STICKMAN_MODE:
            continue
        mp4 = _video_for_manifest(manifest.parent, data)
        if mp4 is None:
            continue
        out.append((str(data.get("run_id") or manifest.parent.name), mp4))
    out.sort(key=lambda item: (item[0], item[1].name))
    return [mp4 for _, mp4 in out]


def latest(fmt: str, root: Path | None = None) -> Path | None:
    """Devuelve solo el candidato mas reciente del formato pedido (o None)."""
    items = candidates(fmt, root)
    return items[-1] if items else None


def refresh_thumbnail(mp4: Path, fmt: str) -> Path | None:
    """Regenera la miniatura con el codigo actual antes de publicar (cada una original)."""
    manifest_path = mp4.parent / "manifest.json"
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    topic = data.get("topic") if isinstance(data.get("topic"), dict) else {}
    script = data.get("script") if isinstance(data.get("script"), dict) else {}
    script_title = str(script.get("title") or topic.get("title") or "").strip()
    if fmt == "long":
        title = str(topic.get("subject") or script_title).strip()
        subtitle = script_title if script_title and script_title != title else ""
    else:
        title = re.sub(r"\s*#Shorts\s*$", "", script_title, flags=re.IGNORECASE).strip() or script_title
        subtitle = ""
    if not title:
        return None
    try:
        sys.path.insert(0, str(ROOT))
        from shorts.config import Settings
        from shorts.thumbnail import make_thumbnail

        out = mp4.parent / "thumbnail.jpg"
        make_thumbnail(
            Settings.from_env(ROOT),
            title=title,
            subtitle=subtitle,
            out_path=out,
            layout="short" if fmt == "short" else "wide",
            seed=str(data.get("run_id") or mp4.parent.name),
            topic_id=str(topic.get("id") or ""),
        )
        return out
    except Exception as exc:  # la miniatura es opcional: no frena la publicacion
        print(f"No se pudo regenerar la miniatura: {exc}", flush=True)
        return None


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in WANTED:
        print("Uso: publish_by_format.py {short|long}", file=sys.stderr)
        return 2
    fmt = sys.argv[1]
    mp4 = latest(fmt)
    if mp4 is None:
        print(f"No hay MP4 con formato '{fmt}' y arte stickman 2D en output/.")
        return 0
    print(f"Publicando ({fmt}): {mp4}", flush=True)
    refresh_thumbnail(mp4, fmt)
    result = subprocess.run(
        [sys.executable, "-m", "shorts", "publish", "--video", str(mp4), "--visibility", "public"],
        cwd=ROOT,
    )
    print(f"Resultado de {mp4.name}: codigo {result.returncode}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
