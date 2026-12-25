#!/usr/bin/env python3
"""Aplica la miniatura stickman 2D actual a los videos ya publicados del canal.

Recorre las ultimas subidas publicas, genera la miniatura con el codigo actual y
la sube con thumbnails.set. Si YouTube responde HTTP 429 (limite de miniaturas
por dia), corta sin error y sigue en la proxima corrida: lo ya subido queda en
state/thumbs_applied.json. Los videos publicados en las ultimas horas se saltan
porque los workflows de publicacion ya les ponen su miniatura al subirlos.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THUMB_VERSION = "v4"
STATE_PATH = ROOT / "state" / "thumbs_applied.json"
RECENT_HOURS = 1
MAX_VIDEOS = 40

YOUTUBE = "https://www.googleapis.com/youtube/v3"


def _get(url: str, token: str) -> dict:
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read())


def _uploads_playlist(token: str) -> str:
    data = _get(f"{YOUTUBE}/channels?part=contentDetails&mine=true", token)
    return str(data["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"])


def _list_uploads(token: str, playlist: str) -> list[dict]:
    items: list[dict] = []
    page: str | None = None
    while True:
        url = f"{YOUTUBE}/playlistItems?part=snippet,contentDetails&maxResults=50&playlistId={playlist}"
        if page:
            url += "&pageToken=" + urllib.parse.quote(page)
        data = _get(url, token)
        for it in data.get("items", []):
            sn = it.get("snippet", {})
            items.append({
                "video_id": str(it["contentDetails"]["videoId"]),
                "title": str(sn.get("title") or ""),
                "published_at": str(sn.get("publishedAt") or ""),
            })
        page = data.get("nextPageToken")
        if not page:
            break
    return items


def _video_meta(token: str, ids: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for i in range(0, len(ids), 50):
        url = f"{YOUTUBE}/videos?part=snippet,contentDetails,status&id=" + ",".join(ids[i:i + 50])
        for it in _get(url, token).get("items", []):
            out[str(it["id"])] = {
                "title": str(it.get("snippet", {}).get("title") or ""),
                "privacy": str(it.get("status", {}).get("privacyStatus") or ""),
                "duration": str(it.get("contentDetails", {}).get("duration") or ""),
            }
    return out


def _duration_seconds(iso: str) -> int:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def _is_short(meta: dict) -> bool:
    return _duration_seconds(meta.get("duration", "")) <= 65 or "#shorts" in meta.get("title", "").lower()


def _clean_title(title: str, short: bool) -> str:
    title = str(title or "").strip()
    if short:
        title = re.sub(r"\s*#Shorts\s*$", "", title, flags=re.IGNORECASE).strip()
    return title


def _load_state() -> dict:
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("applied"), dict):
            return data
    except Exception:
        pass
    return {"version": THUMB_VERSION, "applied": {}}


def _save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _registry_index() -> dict[str, dict]:
    """video_id -> {run_id, topic_id} para regenerar la misma miniatura que al publicar."""
    try:
        data = json.loads((ROOT / "state" / "published.json").read_text(encoding="utf-8"))
    except Exception:
        return {}
    out: dict[str, dict] = {}
    for rec in (data.get("videos") or {}).values():
        vid = str(rec.get("video_id") or "")
        if vid:
            out[vid] = {"run_id": str(rec.get("run_id") or ""), "topic_id": str(rec.get("topic_id") or "")}
    return out


def _parse_time(iso: str) -> datetime | None:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except Exception:
        return None


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from shorts.config import Settings
    from shorts.publish.youtube import YouTubePublisher
    from shorts.thumbnail import make_thumbnail

    settings = Settings.from_env(ROOT)
    publisher = YouTubePublisher(settings)
    token = publisher.api.get_access_token()

    state = _load_state()
    if state.get("version") != THUMB_VERSION:
        state = {"version": THUMB_VERSION, "applied": {}}
    applied: dict[str, str] = state["applied"]
    registry = _registry_index()

    uploads = _list_uploads(token, _uploads_playlist(token))[:MAX_VIDEOS]
    meta = _video_meta(token, [u["video_id"] for u in uploads])
    now = datetime.now(timezone.utc)
    done = 0
    with tempfile.TemporaryDirectory() as tmp:
        for item in uploads:
            vid = item["video_id"]
            info = meta.get(vid)
            if not info or info.get("privacy") not in ("public", "unlisted"):
                continue
            if applied.get(vid) == THUMB_VERSION:
                continue
            published = _parse_time(item.get("published_at", ""))
            if published and now - published < timedelta(hours=RECENT_HOURS):
                continue
            short = _is_short(info)
            title = _clean_title(item.get("title") or info.get("title") or "", short)
            if not title:
                continue
            reg = registry.get(vid, {})
            out = Path(tmp) / f"{vid}.jpg"
            try:
                make_thumbnail(
                    settings,
                    title=title,
                    subtitle="",
                    out_path=out,
                    layout="short" if short else "wide",
                    seed=reg.get("run_id") or vid,
                    topic_id=reg.get("topic_id") or "",
                )
                publisher.api.set_thumbnail(vid, out)
            except Exception as exc:  # limite de miniaturas o error de red: seguir en otra corrida
                print(f"No se pudo subir la miniatura de {vid}: {exc}", flush=True)
                if "429" in str(exc) or "uploadRateLimitExceeded" in str(exc):
                    print("Limite de miniaturas de YouTube alcanzado; se reintenta en la proxima corrida.", flush=True)
                    break
                continue
            applied[vid] = THUMB_VERSION
            done += 1
            _save_state(state)
            print(f"Miniatura nueva subida para {vid} ({item.get('title', '')[:60]}).", flush=True)

    _save_state(state)
    print(f"Listo: {done} miniaturas subidas, {len(applied)} videos ya actualizados.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
