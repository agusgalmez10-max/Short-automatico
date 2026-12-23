"""Clips animados 3D con IA (PixVerse): convierte cada imagen de Nico en un video corto con movimiento real.

Cada clip se genera una sola vez a partir de la imagen 3D de la escena y queda guardado como
`assets/nico/<topic_id>/escena_01.mp4` (o `assets/nico/generico/gancho.mp4`, ...). El render usa
esos clips en todos los videos: no hacen falta créditos nuevos salvo que se agregue una historia nueva.

API (docs.platform.pixverse.ai):
  1. POST /openapi/v2/image/upload        -> img_id
  2. POST /openapi/v2/video/img/generate  -> video_id
  3. GET  /openapi/v2/video/result/{id}   -> status 1 = listo (url), 5 = en curso, 7/8 = error
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from . import alex
from .topics import load_bank

BASE_URL = "https://app-api.pixverse.ai"
DEFAULT_POLL_INTERVAL = 6.0
DEFAULT_TIMEOUT = 900.0
STATUS_OK = 1
STATUS_PENDING = 5
STATUS_MODERATION = 7
STATUS_FAILED = 8

MOTION_PROMPT = (
    "Animación 3D estilo película: el personaje se mueve de forma natural y fluida, respira, parpadea, "
    "mueve la cabeza, los brazos y las manos como si hablara y gesticulara; la cámara hace un leve "
    "acercamiento con movimiento suave; luz estable, sin cortes, sin texto y sin marcas de agua; "
    "mismo personaje y mismo estilo 3D."
)
NEGATIVE_PROMPT = (
    "texto, subtítulos, marca de agua, logo, cortes, cambio de personaje, estilo dibujo 2D, stickman"
)


class AiVideoError(RuntimeError):
    """Falló la generación de un clip animado con IA."""


class PixVerseClient:
    """Cliente mínimo de la API de PixVerse (imagen a video) con urllib, sin dependencias nuevas."""

    def __init__(self, api_key: str, *, base_url: str = BASE_URL, timeout: float = 90.0) -> None:
        self.api_key = str(api_key or "").strip()
        if not self.api_key:
            raise AiVideoError("Falta la clave PIXVERSE_API_KEY para generar clips animados.")
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)

    def _headers(self, content_type: str | None = None) -> dict[str, str]:
        headers = {
            "API-KEY": self.api_key,
            "Ai-trace-id": str(uuid.uuid4()),
            "User-Agent": "ShortsBot/1.0 (Python; PixVerse client)",
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def _send(self, request: urllib.request.Request) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:600]
            raise AiVideoError(f"PixVerse respondió HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise AiVideoError(f"No se pudo conectar con PixVerse: {exc}") from exc
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AiVideoError(f"PixVerse devolvió una respuesta no válida: {raw[:300]}") from exc
        if not isinstance(data, dict):
            raise AiVideoError(f"PixVerse devolvió una respuesta inesperada: {raw[:300]}")
        if int(data.get("ErrCode", -1) or 0) != 0:
            raise AiVideoError(f"PixVerse error {data.get('ErrCode')}: {data.get('ErrMsg')}")
        return data

    def upload_image(self, image_path: Path | str) -> int:
        """Sube la imagen 3D y devuelve su img_id."""
        path = Path(image_path)
        if not path.is_file():
            raise AiVideoError(f"No existe la imagen para animar: {path}")
        boundary = "----nicoclip" + uuid.uuid4().hex
        data = path.read_bytes()
        head = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="image"; filename="{path.name}"\r\n'
            "Content-Type: image/png\r\n\r\n"
        ).encode("utf-8")
        tail = f"\r\n--{boundary}--\r\n".encode("utf-8")
        request = urllib.request.Request(
            self.base_url + "/openapi/v2/image/upload",
            data=head + data + tail,
            headers=self._headers(f"multipart/form-data; boundary={boundary}"),
            method="POST",
        )
        payload = self._send(request)
        img_id = (payload.get("Resp") or {}).get("img_id")
        if not img_id:
            raise AiVideoError(f"PixVerse no devolvió img_id para {path.name}: {payload}")
        return int(img_id)

    def create_video(
        self, img_id: int, prompt: str, *, model: str = "v4.5", duration: int = 5, quality: str = "540p",
    ) -> int:
        """Crea la tarea de video a partir de una imagen y devuelve el video_id."""
        body = {
            "img_id": int(img_id),
            "model": str(model),
            "prompt": str(prompt),
            "negative_prompt": NEGATIVE_PROMPT,
            "duration": int(duration),
            "quality": str(quality),
            "motion_mode": "normal",
        }
        request = urllib.request.Request(
            self.base_url + "/openapi/v2/video/img/generate",
            data=json.dumps(body).encode("utf-8"),
            headers=self._headers("application/json"),
            method="POST",
        )
        payload = self._send(request)
        video_id = (payload.get("Resp") or {}).get("video_id")
        if not video_id:
            raise AiVideoError(f"PixVerse no devolvió video_id: {payload}")
        return int(video_id)

    def video_result(self, video_id: int) -> dict[str, Any]:
        request = urllib.request.Request(
            f"{self.base_url}/openapi/v2/video/result/{int(video_id)}",
            headers=self._headers(),
            method="GET",
        )
        return dict(self._send(request).get("Resp") or {})

    def wait_for_video(
        self, video_id: int, *, poll_interval: float = DEFAULT_POLL_INTERVAL,
        timeout: float = DEFAULT_TIMEOUT, logger: logging.Logger | None = None,
    ) -> str:
        """Espera a que el video esté listo y devuelve la URL de descarga."""
        log = logger or logging.getLogger("shorts.ai_video")
        started = time.time()
        while True:
            result = self.video_result(video_id)
            status = int(result.get("status") or 0)
            if status == STATUS_OK and result.get("url"):
                return str(result["url"])
            if status == STATUS_MODERATION:
                raise AiVideoError("PixVerse rechazó el clip por moderación de contenido (status 7).")
            if status == STATUS_FAILED:
                raise AiVideoError("PixVerse falló al generar el clip (status 8).")
            if time.time() - started > float(timeout):
                raise AiVideoError(f"PixVerse no terminó el clip {video_id} en {timeout:.0f} s (status {status}).")
            log.info("  Clip %s en generación (status %s); espero %.0f s...", video_id, status, poll_interval)
            time.sleep(max(1.0, float(poll_interval)))

    def download(self, url: str, out_path: Path | str) -> Path:
        """Descarga el MP4 del clip y lo guarda de forma atómica."""
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(out.suffix + ".part")
        request = urllib.request.Request(url, headers={"User-Agent": "ShortsBot/1.0 (Python; PixVerse client)"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response, tmp.open("wb") as fh:
                while True:
                    chunk = response.read(1024 * 256)
                    if not chunk:
                        break
                    fh.write(chunk)
        except (urllib.error.URLError, urllib.error.HTTPError, OSError) as exc:
            if tmp.exists():
                tmp.unlink()
            raise AiVideoError(f"No se pudo descargar el clip de PixVerse: {exc}") from exc
        if not tmp.is_file() or tmp.stat().st_size < 20_000:
            if tmp.exists():
                tmp.unlink()
            raise AiVideoError("El clip descargado de PixVerse está vacío o dañado.")
        tmp.replace(out)
        return out


def make_client(settings: Any) -> PixVerseClient:
    key = str(getattr(settings, "pixverse_api_key", "") or "").strip()
    if not key:
        raise AiVideoError(
            "Falta la clave de PixVerse. Guarda PIXVERSE_API_KEY en .env (local) o como secret del "
            "repositorio en GitHub y vuelve a ejecutar 'python -m shorts clips --all'."
        )
    return PixVerseClient(key)


def generate_clip(
    client: PixVerseClient, image_path: Path | str, out_mp4: Path | str, *,
    prompt: str = MOTION_PROMPT, model: str = "v4.5", duration: int = 5, quality: str = "540p",
    poll_interval: float = DEFAULT_POLL_INTERVAL, timeout: float = DEFAULT_TIMEOUT,
    logger: logging.Logger | None = None,
) -> Path:
    """Anima una imagen 3D y guarda el clip MP4 en out_mp4."""
    log = logger or logging.getLogger("shorts.ai_video")
    out = Path(out_mp4)
    if out.is_file() and out.stat().st_size > 20_000:
        log.info("Clip ya existe: %s", out.name)
        return out
    log.info("Animando %s -> %s ...", Path(image_path).name, out.name)
    img_id = client.upload_image(image_path)
    video_id = client.create_video(img_id, prompt, model=model, duration=duration, quality=quality)
    log.info("  Tarea %s creada; espero el clip...", video_id)
    url = client.wait_for_video(video_id, poll_interval=poll_interval, timeout=timeout, logger=log)
    client.download(url, out)
    log.info("  Clip listo: %s (%.1f MB).", out.name, out.stat().st_size / 1_048_576)
    return out


def clip_targets(
    settings: Any, *, topic_ids: list[str] | None = None, include_generic: bool = False,
    include_long_stories: bool = False,
) -> list[tuple[Path, Path]]:
    """Lista (imagen 3D -> clip MP4) que faltan o que se pueden generar.

    - include_generic: incluye el set genérico (gancho, ideas, cierre).
    - include_long_stories: incluye las carpetas de las historias largas del banco.
    - topic_ids=None: todos los temas del banco de Shorts (solo si no se limita).
    """
    targets: list[tuple[Path, Path]] = []
    if include_generic:
        folder = alex.generic_dir(settings)
        for name in (alex.GENERIC_GANCHO, *alex.GENERIC_IDEAS, alex.GENERIC_CIERRE):
            image = folder / (name + alex.IMAGE_SUFFIX)
            if image.is_file():
                targets.append((image, folder / (name + alex.CLIP_SUFFIX)))
    ids: list[str] = []
    if topic_ids:
        ids.extend(str(t).strip() for t in topic_ids if str(t).strip())
    elif topic_ids is None:
        try:
            ids.extend(t.id for t in load_bank(settings.topics_path))
        except Exception:
            ids = []
    if include_long_stories:
        try:
            from .longform import load_long_stories

            ids.extend(s.id for s in load_long_stories(settings.long_stories_path))
        except Exception:
            pass
    for topic_id in ids:
        folder = alex.topic_dir(settings, topic_id)
        if not folder.is_dir():
            continue
        for image in sorted(folder.glob(alex.SCENE_PREFIX + "*" + alex.IMAGE_SUFFIX)):
            targets.append((image, image.with_suffix(alex.CLIP_SUFFIX)))
    return targets


def generate_missing_clips(
    settings: Any, *, topic_ids: list[str] | None = None, include_generic: bool = False,
    include_long_stories: bool = False, force: bool = False, logger: logging.Logger | None = None,
) -> list[Path]:
    """Genera con PixVerse los clips animados que falten. Devuelve los clips nuevos."""
    log = logger or logging.getLogger("shorts.ai_video")
    client = make_client(settings)
    created: list[Path] = []
    model = str(getattr(settings, "ai_video_model", "v4.5") or "v4.5")
    quality = str(getattr(settings, "ai_video_quality", "540p") or "540p")
    duration = int(getattr(settings, "ai_video_duration", 5) or 5)
    for image, clip in clip_targets(
        settings, topic_ids=topic_ids, include_generic=include_generic,
        include_long_stories=include_long_stories,
    ):
        if clip.is_file() and not force:
            continue
        if force and clip.is_file():
            clip.unlink()
        created.append(
            generate_clip(
                client, image, clip, model=model, duration=duration, quality=quality, logger=log,
            )
        )
    if not created:
        log.info("No falta ningún clip: todas las imágenes ya tienen su versión animada.")
    return created


__all__ = [
    "AiVideoError", "PixVerseClient", "MOTION_PROMPT", "NEGATIVE_PROMPT", "make_client", "generate_clip",
    "clip_targets", "generate_missing_clips",
]
