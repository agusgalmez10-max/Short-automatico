"""Metadatos de YouTube: título con #Shorts, descripción, tags, programación y cuerpo de la API."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .base import PublishConfigError, PublishMetadata

CATEGORY_ID = "24"  # Entertainment
YOUTUBE_TITLE_MAX = 100
YOUTUBE_DESCRIPTION_MAX = 5000
YOUTUBE_TAGS_MAX_CHARS = 500
DEFAULT_VISIBILITY = "public"
ALLOWED_VISIBILITIES = ("public", "private", "unlisted")

CATEGORY_NAMES = {
    "trabajo": "Trabajo",
    "amor": "Amor y pareja",
    "familia": "Familia",
    "escuela": "Escuela",
    "dinero": "Dinero",
    "vecinos": "Vecinos",
    "amistad": "Amistad",
    "misterio": "Misterio",
    "suspenso": "Suspenso",
    "aventura": "Aventura",
    "ciencia-ficcion": "Ciencia ficción",
    "ciencia": "Ciencia",
    "personalizado": "Historia",
}

HASHTAGS_BY_CATEGORY: dict[str, list[str]] = {
    "trabajo": ["#Shorts", "#Historia", "#Trabajo", "#HistoriasReales"],
    "amor": ["#Shorts", "#Historia", "#Amor", "#HistoriasReales"],
    "familia": ["#Shorts", "#Historia", "#Familia", "#HistoriasReales"],
    "escuela": ["#Shorts", "#Historia", "#Escuela", "#HistoriasReales"],
    "dinero": ["#Shorts", "#Historia", "#Dinero", "#HistoriasReales"],
    "vecinos": ["#Shorts", "#Historia", "#Vecinos", "#HistoriasReales"],
    "amistad": ["#Shorts", "#Historia", "#Amistad", "#HistoriasReales"],
    "misterio": ["#Shorts", "#Historia", "#Misterio", "#HistoriasReales"],
    "suspenso": ["#Shorts", "#Historia", "#Suspenso", "#HistoriasReales"],
    "aventura": ["#Shorts", "#Historia", "#Aventura", "#HistoriasReales"],
    "ciencia-ficcion": ["#Shorts", "#Historia", "#CienciaFiccion", "#HistoriasReales"],
    "ciencia": ["#Shorts", "#Curiosidades", "#Ciencia", "#HistoriasReales"],
    "personalizado": ["#Shorts", "#Historia", "#HistoriasReales"],
}

BASE_TAGS = ["Shorts", "historias", "historias en español", "español latino", "relatos"]

TAGS_BY_CATEGORY: dict[str, list[str]] = {
    "trabajo": ["trabajo", "jefe", "oficina", "historia de vida"],
    "amor": ["amor", "pareja", "novia", "historia de vida"],
    "familia": ["familia", "hermanos", "abuela", "historia de vida"],
    "escuela": ["escuela", "colegio", "maestra", "historia de vida"],
    "dinero": ["dinero", "historias", "suerte", "historia de vida"],
    "vecinos": ["vecinos", "barrio", "misterio", "historia de vida"],
    "amistad": ["amistad", "amigos", "traición", "historia de vida"],
    "misterio": ["misterio", "historia", "secreto", "historia de vida"],
    "suspenso": ["suspenso", "historia", "sobrevivir", "apocalipsis"],
    "aventura": ["aventura", "historia", "supervivencia", "isla"],
    "ciencia-ficcion": ["ciencia ficcion", "historia", "alienigenas", "invasión"],
    "ciencia": ["curiosidades", "ciencia", "astronomía", "qué pasaría si", "cuerpo humano", "historia de vida"],
    "personalizado": ["historia", "relato", "historias en español"],
}


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def build_youtube_title(raw_title: Any, *, max_length: int = YOUTUBE_TITLE_MAX, hashtag: str = "#Shorts") -> str:
    """Crea un título <= 100 caracteres que termina con #Shorts (sin duplicar el hashtag).

    Si hashtag es vacío, el título es para un video largo: se quita cualquier #Shorts y no se agrega.
    """
    title = _clean_text(raw_title).replace("<", "").replace(">", "").strip("\"'")
    if not title:
        title = "Historia increíble"
    hashtag = str(hashtag or "").strip()
    if not hashtag or hashtag == "#":
        title = re.sub(r"\s*#shorts\b", "", title, flags=re.IGNORECASE).strip() or "Historia increíble"
        if len(title) > max_length:
            cut = title[:max_length].rstrip()
            if " " in cut:
                candidate = cut.rsplit(" ", 1)[0].rstrip(" -–—,;:")
                if len(candidate) >= max_length * 0.6:
                    cut = candidate
            title = cut.rstrip(" -–—,;:") or "Historia increíble"
        return title
    if not hashtag.startswith("#"):
        hashtag = f"#{hashtag}"
    match = re.search(r"#shorts\b", title, flags=re.IGNORECASE)
    if match:
        # Ya tiene #Shorts: si sobra longitud, recorta solo la parte anterior.
        before = title[: match.start()].rstrip(" -–—,;:")
        after = title[match.end() :].strip()
        core = f"{before} {hashtag}" + (f" {after}" if after else "")
        if len(core) <= max_length:
            return core.strip()
        room = max_length - len(hashtag) - 1
        return f"{before[:room].rstrip(' -–—,;:')} {hashtag}".strip()
    suffix = f" {hashtag}"
    room = max_length - len(suffix)
    if len(title) > room:
        cut = title[:room].rstrip()
        if " " in cut:
            candidate = cut.rsplit(" ", 1)[0].rstrip(" -–—,;:")
            if len(candidate) >= room * 0.6:
                cut = candidate
        title = cut.rstrip(" -–—,;:")
    return f"{title}{suffix}".strip()[:max_length]


def normalize_publish_at(value: str | None, *, now: datetime | None = None) -> str | None:
    """Valida una hora ISO 8601 con zona horaria, futura, y la normaliza a UTC (Z)."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    iso = text[:-1] + "+00:00" if text[-1] in ("Z", "z") else text
    try:
        parsed = datetime.fromisoformat(iso)
    except ValueError as exc:
        raise PublishConfigError(
            f"publish_at inválido ('{text}'). Usa ISO 8601 con zona horaria, por ejemplo 2026-12-20T15:00:00Z o 2026-12-20T09:00:00-06:00."
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PublishConfigError(
            f"publish_at ('{text}') debe incluir zona horaria (Z o -06:00), por ejemplo 2026-12-20T15:00:00Z."
        )
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    utc = parsed.astimezone(timezone.utc)
    if utc <= current + timedelta(seconds=60):
        raise PublishConfigError(
            f"publish_at ('{text}') debe ser una hora futura. Ahora (UTC): {current.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}."
        )
    return utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def shorts_url(video_id: str) -> str:
    return f"https://youtube.com/shorts/{video_id}"


def watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def video_url(video_id: str, *, is_short: bool = True) -> str:
    """URL del video en YouTube: /shorts/... para Shorts y /watch?v=... para videos largos."""
    return shorts_url(video_id) if is_short else watch_url(video_id)


def _sanitize_tags(candidates: list[str]) -> list[str]:
    seen: set[str] = set()
    tags: list[str] = []
    total = 0
    for raw in candidates:
        tag = _clean_text(raw).replace(",", " ").replace('"', "").strip()
        if not tag:
            continue
        key = tag.casefold()
        if key in seen:
            continue
        extra = len(tag) + (1 if tags else 0)
        if total + extra > YOUTUBE_TAGS_MAX_CHARS - 5 or len(tags) >= 15:
            break
        seen.add(key)
        tags.append(tag[:100])
        total += extra
    return tags


def build_publish_metadata(
    script: dict[str, Any],
    topic: dict[str, Any] | None,
    *,
    visibility: str = DEFAULT_VISIBILITY,
    publish_at: str | None = None,
    brand: str = "Mundo Stickman",
    now: datetime | None = None,
    shorts: bool = True,
    related_video_url: str | None = None,
    related_video_id: str | None = None,
) -> PublishMetadata:
    """Construye los metadatos de YouTube a partir del guion y el tema.

    `shorts=False` es para videos largos: sin #Shorts en título, descripción ni tags.
    """
    topic = topic or {}
    visibility = (visibility or DEFAULT_VISIBILITY).strip().lower()
    if visibility not in ALLOWED_VISIBILITIES:
        raise PublishConfigError(
            f"Visibilidad inválida: '{visibility}'. Valores permitidos: {', '.join(ALLOWED_VISIBILITIES)}."
        )
    publish_at_utc = normalize_publish_at(publish_at, now=now)
    # YouTube exige privacyStatus=private cuando se programa publishAt.
    effective_privacy = "private" if publish_at_utc else visibility

    category = str(script.get("category") or topic.get("category") or "personalizado")
    category_label = CATEGORY_NAMES.get(category, category.title())
    base_title = script.get("title") or topic.get("title") or topic.get("subject") or "Historia increíble"
    title = build_youtube_title(base_title) if shorts else build_youtube_title(base_title, hashtag="")

    hashtags = list(HASHTAGS_BY_CATEGORY.get(category, HASHTAGS_BY_CATEGORY["personalizado"]))
    if shorts:
        if "#Shorts" not in hashtags:
            hashtags.insert(0, "#Shorts")
    else:
        hashtags = [h for h in hashtags if h.lower() != "#shorts"]

    summary = _clean_text(script.get("full_text"))
    if not summary:
        ideas = script.get("ideas") or []
        idea_texts = [i.get("text", "") if isinstance(i, dict) else str(i) for i in ideas]
        summary = _clean_text(" ".join([script.get("hook", ""), *idea_texts, script.get("closing", "")]))

    topic_title = _clean_text(topic.get("title") or script.get("topic") or title)
    description_parts: list[str] = []
    if summary:
        description_parts.append(summary)
        description_parts.append("")
    description_parts.append(f"Historia: {topic_title}")
    description_parts.append("Voz: narración neural en español latino (es-419). Música: CC0 1.0, sintetizada por código.")
    if related_video_url or related_video_id:
        url = related_video_url or (f"https://www.youtube.com/watch?v={related_video_id}" if related_video_id else None)
        if url:
            description_parts.append("")
            description_parts.append(f"Vídeo completo: {url}")
            description_parts.append("¡MIRÁ EL VÍDEO COMPLETO EN NUESTRO CANAL!")
    description_parts.append("")
    if shorts:
        description_parts.append("Suscribite al canal para más curiosidades de ciencia y astronomía.")
    else:
        description_parts.append("Suscribite al canal para más videos de ciencia y astronomía.")
    description_parts.append("")
    description_parts.append(" ".join(hashtags))
    description = "\n".join(description_parts).strip()[:YOUTUBE_DESCRIPTION_MAX]

    subject = _clean_text(topic.get("subject"))
    base_tags = BASE_TAGS if shorts else [t for t in BASE_TAGS if t.lower() != "shorts"]
    candidates = [*hashtags, *base_tags, brand, subject, category_label, *TAGS_BY_CATEGORY.get(category, [])]
    # Quita el '#' de los hashtags para usarlos como tags normales.
    candidates = [c.lstrip("#") if c.startswith("#") else c for c in candidates]
    tags = _sanitize_tags(candidates)

    return PublishMetadata(
        title=title,
        description=description,
        tags=tags,
        category_id=CATEGORY_ID,
        privacy_status=effective_privacy,
        made_for_kids=False,
        language="es-419",
        default_audio_language="es-419",
        notify_subscribers=True,
        publish_at=publish_at_utc,
        is_short=shorts,
    )


def metadata_to_api_body(metadata: PublishMetadata) -> dict[str, Any]:
    """Cuerpo JSON de videos.insert (part=snippet,status)."""
    status: dict[str, Any] = {
        "privacyStatus": metadata.privacy_status,
        "selfDeclaredMadeForKids": bool(metadata.made_for_kids),
    }
    if metadata.publish_at:
        status["publishAt"] = metadata.publish_at
    return {
        "snippet": {
            "title": metadata.title,
            "description": metadata.description,
            "tags": list(metadata.tags),
            "categoryId": metadata.category_id,
            "defaultLanguage": metadata.language,
            "defaultAudioLanguage": metadata.default_audio_language,
        },
        "status": status,
    }


def load_run_context(video_path: Path | str) -> dict[str, Any]:
    """Busca guion/tema/manifiesto junto al MP4. Si no existen, deriva metadatos mínimos del nombre."""
    path = Path(video_path).expanduser().resolve()
    parent = path.parent
    manifest: dict[str, Any] | None = None
    script_doc: dict[str, Any] | None = None
    for name in ("manifest.json", "guion.json"):
        candidate = parent / name
        if candidate.is_file():
            try:
                import json

                data = json.loads(candidate.read_text(encoding="utf-8"))
            except Exception:
                data = None
            if isinstance(data, dict):
                if name == "manifest.json":
                    manifest = data
                else:
                    script_doc = data
    script: dict[str, Any] | None = None
    topic: dict[str, Any] = {}
    run_id: str | None = None
    if manifest:
        if isinstance(manifest.get("script"), dict):
            script = manifest["script"]
        if isinstance(manifest.get("topic"), dict):
            topic = manifest["topic"]
        run_id = manifest.get("run_id")
    if script is None and script_doc:
        if isinstance(script_doc.get("script"), dict):
            script = script_doc["script"]
        if not topic and isinstance(script_doc.get("topic"), dict):
            topic = script_doc["topic"]
    if script is None:
        from ..utils import slugify

        stem = re.sub(r"^\d{4}-\d{2}-\d{2}[_-]", "", path.stem)
        readable = re.sub(r"[-_]+", " ", stem).strip().title() or "Historia increíble"
        script = {
            "topic_id": topic.get("id") or f"video-{slugify(stem)}",
            "title": readable,
            "category": topic.get("category") or "personalizado",
            "hook": "",
            "ideas": [],
            "closing": "",
            "full_text": "",
        }
    if not topic:
        topic = {
            "id": script.get("topic_id") or f"video-{path.stem}",
            "title": script.get("topic") or script.get("title") or path.stem,
            "subject": script.get("topic") or script.get("title") or path.stem,
            "category": script.get("category") or "personalizado",
        }
    return {
        "video_path": str(path),
        "run_dir": str(parent),
        "run_id": run_id or parent.name or path.stem,
        "script": script,
        "topic": topic,
        "manifest": manifest,
    }


__all__ = [
    "CATEGORY_ID", "ALLOWED_VISIBILITIES", "HASHTAGS_BY_CATEGORY", "YOUTUBE_TITLE_MAX",
    "build_youtube_title", "normalize_publish_at", "shorts_url", "watch_url", "video_url",
    "build_publish_metadata", "metadata_to_api_body", "load_run_context",
]
