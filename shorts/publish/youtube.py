"""Publicación real en YouTube con OAuth 2.0 y la YouTube Data API v3 (REST, sin librerías de Google).

Flujo:
  1. Renovar el token de acceso con el refresh token (POST https://oauth2.googleapis.com/token).
  2. Abrir una sesión de subida resumible (POST .../upload/youtube/v3/videos?uploadType=resumable).
  3. Subir el MP4 por PUT, con reanudación y reintentos con backoff.
  4. Guardar el video_id en el registro "inflight" antes de verificar (para no duplicar en reintentos).
  5. Verificar con videos.list (status, snippet, processingDetails) y registrar el estado.

Variables de entorno necesarias: GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN.
Scope OAuth necesario: https://www.googleapis.com/auth/youtube.upload
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import urlencode

from ..config import Settings
from ..history import HistoryStore
from ..utils import now_iso
from .base import (
    Publisher,
    PublishConfigError,
    PublishError,
    PublishMetadata,
    PublishResult,
)
from .http import HttpResponse, NetworkError, Transport, UrllibTransport
from .metadata import ALLOWED_VISIBILITIES, metadata_to_api_body, shorts_url, video_url
from .registry import PublishedRegistry

# Endpoints oficiales de Google (referencia REST de YouTube Data API v3, diciembre de 2026).
OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
YOUTUBE_UPLOAD_URL = "https://youtube.googleapis.com/upload/youtube/v3/videos"
YOUTUBE_THUMBNAIL_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
YOUTUBE_API_URL = "https://youtube.googleapis.com/youtube/v3/videos"
YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
YOUTUBE_READONLY_SCOPE = "https://www.googleapis.com/auth/youtube.readonly"
# Solo se necesita youtube.upload para subir y para videos.list de los videos propios.
# youtube.readonly NO es necesario para el flujo implementado; se documenta por si se amplía.
REQUIRED_ENV_VARS = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")

RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}
RETRYABLE_REASONS = {"quotaExceeded", "rateLimitExceeded", "userRateLimitExceeded", "backendError", "internalError"}


@dataclass
class RetryPolicy:
    """Política de reintentos con espera exponencial (backoff)."""

    max_attempts: int = 5
    base_delay: float = 2.0
    max_delay: float = 60.0

    def delay_for(self, failed_attempt: int) -> float:
        """Espera tras el fallo número `failed_attempt` (1 = primera espera)."""
        exponent = max(0, int(failed_attempt) - 1)
        return max(0.0, min(float(self.max_delay), float(self.base_delay) * (2 ** exponent)))


class OAuthTokenError(PublishError):
    def __init__(self, message: str, *, status: int | None = None, retryable: bool = False) -> None:
        super().__init__(message)
        self.status = status
        self.retryable = retryable


class YouTubeApiError(PublishError):
    def __init__(
        self, message: str, *, status: int | None = None, reasons: tuple[str, ...] | list[str] = (),
        retryable: bool = False, context: str = "",
    ) -> None:
        super().__init__(message)
        self.status = status
        self.reasons = list(reasons)
        self.retryable = retryable
        self.context = context


class UploadSessionExpired(YouTubeApiError):
    """La URL de sesión resumible ya no es válida (HTTP 404/410)."""


def _extract_error(resp: HttpResponse) -> tuple[str, list[str]]:
    message = ""
    reasons: list[str] = []
    try:
        data = resp.json()
    except Exception:
        data = None
    if isinstance(data, dict):
        err = data.get("error", data)
        if isinstance(err, dict):
            message = str(err.get("message") or "")
            for item in err.get("errors") or []:
                if isinstance(item, dict):
                    reason = item.get("reason")
                    if reason:
                        reasons.append(str(reason))
                    if not message and item.get("message"):
                        message = str(item["message"])
            for detail in err.get("details") or []:
                if isinstance(detail, dict) and detail.get("reason"):
                    reasons.append(str(detail["reason"]))
        elif isinstance(err, str):
            message = err
    if not message:
        message = (resp.text() or f"HTTP {resp.status}").strip()[:300]
    return message, list(dict.fromkeys(reasons))


def _is_retryable(status: int, reasons: list[str]) -> bool:
    if status in RETRYABLE_STATUS:
        return True
    if status == 403 and any(r in RETRYABLE_REASONS for r in reasons):
        return True
    return False


def _api_error_from_response(resp: HttpResponse, context: str) -> YouTubeApiError:
    message, reasons = _extract_error(resp)
    retryable = _is_retryable(resp.status, reasons)
    hint = ""
    if "quotaExceeded" in reasons or "dailyLimitExceeded" in reasons:
        hint = " La cuota de la API de YouTube está agotada; se renueva a medianoche, hora del Pacífico."
    elif "uploadLimitExceeded" in reasons:
        hint = " Se alcanzó el límite diario de subidas del canal."
    elif "youtubeSignupRequired" in reasons:
        hint = " La cuenta de Google no tiene un canal de YouTube asociado."
    elif any("insufficient" in r.lower() or "scope" in r.lower() for r in reasons):
        hint = " Revisa que el refresh token se haya creado con el permiso https://www.googleapis.com/auth/youtube.upload."
    elif resp.status == 401:
        hint = " El token de acceso no es válido o caducó; vuelve a autorizar la app si el refresh token fue revocado."
    codes = f" [códigos: {', '.join(reasons)}]" if reasons else ""
    cls = UploadSessionExpired if resp.status in (404, 410) and "subida" in context.lower() else YouTubeApiError
    return cls(
        f"{context} falló (HTTP {resp.status}): {message}{hint}{codes}",
        status=resp.status, reasons=reasons, retryable=retryable, context=context,
    )


def _next_offset_from_range(range_header: str | None, total: int) -> int:
    """Interpreta 'Range: bytes=0-N' de una respuesta 308 y devuelve el siguiente byte a enviar."""
    if not range_header:
        return 0
    match = re.search(r"bytes=(\d+)-(\d+)", str(range_header))
    if not match:
        return 0
    return min(total, int(match.group(2)) + 1)


def upload_state(info: Mapping[str, Any]) -> str:
    """Resume el estado devuelto por videos.list: processing, private, unlisted, published, failed o unknown."""
    upload = info.get("upload_status")
    processing = info.get("processing_status")
    privacy = info.get("privacy_status")
    if upload in ("failed", "rejected") or processing in ("failed", "terminated"):
        return "failed"
    if processing == "processing":
        return "processing"
    if not processing and upload == "uploaded":
        return "processing"
    if privacy == "public":
        return "published"
    if privacy == "private":
        return "private"
    if privacy == "unlisted":
        return "unlisted"
    return "unknown"


def summarize_video_resource(item: Mapping[str, Any]) -> dict[str, Any]:
    status = item.get("status") if isinstance(item.get("status"), dict) else {}
    proc = item.get("processingDetails") if isinstance(item.get("processingDetails"), dict) else {}
    snippet = item.get("snippet") if isinstance(item.get("snippet"), dict) else {}
    info: dict[str, Any] = {
        "video_id": item.get("id"),
        "title": snippet.get("title"),
        "privacy_status": status.get("privacyStatus"),
        "upload_status": status.get("uploadStatus"),
        "publish_at": status.get("publishAt"),
        "self_declared_made_for_kids": status.get("selfDeclaredMadeForKids"),
        "made_for_kids": status.get("madeForKids"),
        "failure_reason": status.get("failureReason"),
        "rejection_reason": status.get("rejectionReason"),
        "processing_status": proc.get("processingStatus"),
        "processing_progress": proc.get("processingProgress"),
        "processing_failure_reason": proc.get("processingFailureReason"),
        "snippet_published_at": snippet.get("publishedAt"),
        "channel_title": snippet.get("channelTitle"),
        "channel_id": snippet.get("channelId"),
        "category_id": snippet.get("categoryId"),
        "default_language": snippet.get("defaultLanguage"),
        "default_audio_language": snippet.get("defaultAudioLanguage"),
        "checked_at": now_iso(),
    }
    info["state"] = upload_state(info)
    if info["video_id"]:
        info["url"] = shorts_url(str(info["video_id"]))
    return info


def _parse_upload_response(resp: HttpResponse) -> dict[str, Any]:
    try:
        data = resp.json()
    except Exception as exc:
        raise YouTubeApiError(f"YouTube devolvió una respuesta inválida al completar la subida (HTTP {resp.status}).") from exc
    if not isinstance(data, dict) or not data.get("id"):
        raise YouTubeApiError("La respuesta final de YouTube no contiene el ID del video.")
    return data


class YouTubeApi:
    """Cliente mínimo de OAuth 2.0 + YouTube Data API v3 con transporte inyectable (para tests)."""

    def __init__(
        self,
        transport: Transport,
        *,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        policy: RetryPolicy | None = None,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = 60.0,
        logger: logging.Logger | None = None,
    ) -> None:
        self.transport = transport
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.policy = policy or RetryPolicy()
        self.sleep = sleep
        self.timeout = float(timeout)
        self.log = logger or logging.getLogger("shorts.publish")
        self.retry_count = 0
        self._access_token: str | None = None
        self._token_expiry: float = 0.0
        self.token_scope: str = ""

    # ------------------------------------------------------------------ #
    # Token OAuth
    # ------------------------------------------------------------------ #
    def _token_call(self) -> tuple[str, int, str]:
        body = urlencode(
            {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": self.refresh_token,
                "grant_type": "refresh_token",
            }
        ).encode("utf-8")
        resp = self.transport.request(
            "POST", OAUTH_TOKEN_URL,
            headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
            data=body, timeout=self.timeout,
        )
        if resp.status != 200:
            error_code = ""
            description = ""
            try:
                data = resp.json()
                if isinstance(data, dict):
                    error_code = str(data.get("error") or "")
                    description = str(data.get("error_description") or data.get("error") or "")
            except Exception:
                description = resp.text()[:250]
            if error_code == "invalid_grant" or "invalid_grant" in description:
                message = (
                    "El refresh token de YouTube no es válido, caducó o fue revocado (invalid_grant). "
                    "Vuelve a autorizar la app con el permiso youtube.upload y actualiza YOUTUBE_REFRESH_TOKEN."
                )
            elif error_code in ("invalid_client", "unauthorized_client"):
                message = (
                    "GOOGLE_CLIENT_ID o GOOGLE_CLIENT_SECRET no son válidos para renovar el token "
                    f"({error_code}). Revisa las credenciales OAuth de Google Cloud."
                )
            else:
                message = f"Google rechazó la renovación del token OAuth (HTTP {resp.status}, {error_code or 'sin código'}): {description}"
            raise OAuthTokenError(message, status=resp.status, retryable=resp.status in RETRYABLE_STATUS)
        try:
            data = resp.json()
        except Exception as exc:
            raise OAuthTokenError("Google devolvió una respuesta no JSON al renovar el token OAuth.") from exc
        token = data.get("access_token") if isinstance(data, dict) else None
        if not token or not isinstance(token, str):
            raise OAuthTokenError("Google no devolvió 'access_token' al renovar el token OAuth.")
        try:
            expires = int(data.get("expires_in") or 3600)
        except (TypeError, ValueError):
            expires = 3600
        return token, expires, str(data.get("scope") or "")

    def get_access_token(self, *, force: bool = False) -> str:
        if not force and self._access_token and time.monotonic() < self._token_expiry:
            return self._access_token
        attempt = 1
        while True:
            try:
                token, expires, scope = self._token_call()
                self._access_token = token
                self.token_scope = scope
                self._token_expiry = time.monotonic() + max(15.0, expires - 60.0)
                return token
            except OAuthTokenError as exc:
                if not exc.retryable or attempt >= self.policy.max_attempts:
                    raise
                self._sleep(self.policy.delay_for(attempt), "Renovación del token OAuth", str(exc), attempt)
                attempt += 1
            except NetworkError as exc:
                if attempt >= self.policy.max_attempts:
                    raise PublishError(f"No se pudo contactar a Google OAuth tras {attempt} intentos: {exc}") from exc
                self._sleep(self.policy.delay_for(attempt), "Renovación del token OAuth", f"error de red: {exc}", attempt)
                attempt += 1

    def _sleep(self, seconds: float, label: str, reason: str, failed_attempt: int) -> None:
        self.retry_count += 1
        delay = max(0.0, float(seconds))
        self.log.warning(
            "%s: %s. Reintento %d/%d en %.2f s (backoff).",
            label, reason, failed_attempt + 1, self.policy.max_attempts, delay,
        )
        if delay > 0:
            self.sleep(delay)

    def _authed_request(
        self, method: str, url: str, *, headers: Mapping[str, str] | None = None, data: bytes | None = None,
        context: str,
    ) -> HttpResponse:
        """Petición con token Bearer, refresco único ante 401 y reintentos con backoff ante 5xx/429/cuota/red."""
        attempt = 1
        refreshed = False
        while True:
            token = self.get_access_token()
            request_headers = dict(headers or {})
            request_headers["Authorization"] = f"Bearer {token}"
            request_headers.setdefault("Accept", "application/json")
            try:
                resp = self.transport.request(method, url, headers=request_headers, data=data, timeout=self.timeout)
            except NetworkError as exc:
                if attempt >= self.policy.max_attempts:
                    raise PublishError(f"{context}: error de red tras {attempt} intentos: {exc}") from exc
                self._sleep(self.policy.delay_for(attempt), context, f"error de red: {exc}", attempt)
                attempt += 1
                continue
            if resp.status == 401 and not refreshed:
                refreshed = True
                self.get_access_token(force=True)
                continue
            if resp.status in (200, 201, 308):
                return resp
            err = _api_error_from_response(resp, context)
            if err.retryable and attempt < self.policy.max_attempts:
                self._sleep(self.policy.delay_for(attempt), context, str(err), attempt)
                attempt += 1
                continue
            return resp

    # ------------------------------------------------------------------ #
    # videos.insert (resumible)
    # ------------------------------------------------------------------ #
    def start_resumable_session(self, metadata: PublishMetadata, file_size: int) -> str:
        params = urlencode(
            [
                ("uploadType", "resumable"),
                ("part", "snippet,status"),
                ("notifySubscribers", "true" if metadata.notify_subscribers else "false"),
            ]
        )
        payload = json.dumps(metadata_to_api_body(metadata), ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(int(file_size)),
            "X-Upload-Content-Type": "video/mp4",
        }
        context = "videos.insert (inicio de la subida)"
        resp = self._authed_request("POST", f"{YOUTUBE_UPLOAD_URL}?{params}", headers=headers, data=payload, context=context)
        if resp.status not in (200, 201):
            raise _api_error_from_response(resp, context)
        location = resp.headers.get("location") or resp.headers.get("Location")
        if not location:
            raise YouTubeApiError("YouTube aceptó la sesión pero no devolvió la cabecera 'Location' con la URL de subida.")
        return str(location)

    def upload_bytes(self, upload_url: str, data: bytes) -> dict[str, Any]:
        """Sube los bytes del MP4 a la URL de sesión. Reanuda desde el último byte confirmado."""
        total = len(data)
        if total <= 0:
            raise PublishError("El archivo del video está vacío.")
        offset = 0
        failures = 0
        need_status = False
        complete_polls = 0
        label = "Subida del video"

        while True:
            max_attempts = max(1, self.policy.max_attempts)
            if need_status:
                try:
                    query = self.transport.request(
                        "PUT", upload_url,
                        headers={"Content-Range": f"bytes */{total}", "Content-Length": "0"},
                        data=b"", timeout=self.timeout,
                    )
                except NetworkError as exc:
                    failures += 1
                    if failures >= max_attempts:
                        raise PublishError(f"{label}: sin conexión al consultar el estado tras {failures} intentos: {exc}") from exc
                    self._sleep(self.policy.delay_for(failures), label, f"error de red al consultar estado: {exc}", failures)
                    continue
                if query.status in (200, 201):
                    return _parse_upload_response(query)
                if query.status == 308:
                    new_offset = _next_offset_from_range(query.headers.get("range"), total)
                    offset = new_offset
                    need_status = False
                    if offset >= total:
                        complete_polls += 1
                        if complete_polls > 6:
                            raise YouTubeApiError(
                                f"{label}: YouTube recibió todos los bytes, pero no confirmó el video tras {complete_polls} consultas.",
                                status=308, retryable=False, context=label,
                            )
                        need_status = True
                    continue
                err = _api_error_from_response(query, f"{label} (consulta de estado)")
                if query.status in (404, 410):
                    raise err
                if not err.retryable:
                    raise err
                failures += 1
                if failures >= max_attempts:
                    raise err
                self._sleep(self.policy.delay_for(failures), label, str(err), failures)
                continue

            headers: dict[str, str] = {"Content-Type": "video/mp4", "Content-Length": str(total - offset)}
            if offset > 0:
                headers["Content-Range"] = f"bytes {offset}-{total - 1}/{total}"
            try:
                resp = self.transport.request("PUT", upload_url, headers=headers, data=data[offset:], timeout=self.timeout)
            except NetworkError as exc:
                failures += 1
                if failures >= max_attempts:
                    raise PublishError(f"{label}: error de red tras {failures} intentos: {exc}") from exc
                self._sleep(self.policy.delay_for(failures), label, f"error de red: {exc}", failures)
                need_status = True  # antes de reenviar, preguntar cuántos bytes recibió YouTube
                continue

            if resp.status in (200, 201):
                return _parse_upload_response(resp)
            if resp.status == 308:
                new_offset = _next_offset_from_range(resp.headers.get("range"), total)
                if new_offset <= offset and new_offset < total:
                    failures += 1
                    if failures >= max_attempts:
                        raise YouTubeApiError(
                            f"{label}: la subida no avanza (byte {offset} de {total}).", status=308, retryable=False, context=label,
                        )
                    self._sleep(self.policy.delay_for(failures), label, "YouTube no confirmó progreso", failures)
                    need_status = True
                    continue
                offset = min(new_offset, total)
                failures = 0
                if offset >= total:
                    complete_polls += 1
                    if complete_polls > 6:
                        raise YouTubeApiError(
                            f"{label}: YouTube recibió todos los bytes, pero no confirmó el video tras {complete_polls} consultas.",
                            status=308, retryable=False, context=label,
                        )
                    need_status = True
                continue

            err = _api_error_from_response(resp, label)
            if resp.status in (404, 410):
                raise err
            if not err.retryable:
                raise err
            failures += 1
            if failures >= max_attempts:
                raise err
            self._sleep(self.policy.delay_for(failures), label, str(err), failures)
            need_status = True

    # ------------------------------------------------------------------ #
    # videos.list
    # ------------------------------------------------------------------ #
    def fetch_video_status(self, video_id: str) -> dict[str, Any]:
        context = "videos.list (consulta de estado)"
        attempts = ("status,snippet,processingDetails", "status,snippet")
        resp: HttpResponse | None = None
        for parts in attempts:
            params = urlencode({"part": parts, "id": video_id})
            resp = self._authed_request("GET", f"{YOUTUBE_API_URL}?{params}", context=context)
            if resp.status == 200:
                break
            err = _api_error_from_response(resp, context)
            # processingDetails es exclusivo del propietario; si la API lo rechaza, se consulta sin esa parte.
            if parts == attempts[0] and resp.status in (400, 403) and not err.retryable:
                self.log.warning("videos.list con processingDetails falló (HTTP %s). Reintento solo con status y snippet.", resp.status)
                continue
            raise err
        assert resp is not None
        try:
            data = resp.json()
        except Exception as exc:
            raise YouTubeApiError(f"{context}: respuesta JSON inválida.") from exc
        items = data.get("items") if isinstance(data, dict) else None
        if not items:
            raise YouTubeApiError(
                f"{context}: la API no devolvió el video '{video_id}'. Puede estar recién creado o no pertenecer a esta cuenta.",
                retryable=False, context=context,
            )
        return summarize_video_resource(items[0])

    def video_exists(self, video_id: str) -> bool:
        """True si el video sigue en YouTube; False si videos.list no lo devuelve (fue borrado)."""
        context = "videos.list (verificar video ya publicado)"
        params = urlencode({"part": "status", "id": video_id})
        resp = self._authed_request("GET", f"{YOUTUBE_API_URL}?{params}", context=context)
        if resp.status != 200:
            raise _api_error_from_response(resp, context)
        try:
            data = resp.json()
        except Exception as exc:
            raise YouTubeApiError(f"{context}: respuesta JSON inválida.") from exc
        items = data.get("items") if isinstance(data, dict) else None
        return bool(items)

    def set_thumbnail(self, video_id: str, image_path: Path | str) -> None:
        """Sube la miniatura personalizada de un video (thumbnails.set, JPEG o PNG de hasta 2 MB)."""
        path = Path(image_path)
        if not path.is_file():
            raise PublishError(f"No existe la imagen de la miniatura: {path}")
        data = path.read_bytes()
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        params = urlencode({"videoId": video_id})
        context = "thumbnails.set (miniatura)"
        headers = {"Content-Type": mime, "Content-Length": str(len(data))}
        resp = self._authed_request("POST", f"{YOUTUBE_THUMBNAIL_URL}?{params}", headers=headers, data=data, context=context)
        if resp.status not in (200, 201):
            raise _api_error_from_response(resp, context)

    def verify_upload(self, video_id: str, *, attempts: int = 3, interval: float = 3.0, is_short: bool = True) -> dict[str, Any]:
        """Consulta videos.list hasta que el video deje de estar 'processing' o se agoten los intentos."""
        polls = max(1, int(attempts))
        info: dict[str, Any] = {}
        state = "unknown"
        used = 0
        for i in range(polls):
            used = i + 1
            info = self.fetch_video_status(video_id)
            state = str(info.get("state") or "unknown")
            if state != "processing":
                break
            if i < polls - 1 and interval > 0:
                self.sleep(float(interval))
        info["state"] = state
        info["poll_attempts"] = used
        info["video_id"] = info.get("video_id") or video_id
        info["url"] = video_url(video_id, is_short=is_short)
        return info


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class YouTubePublisher(Publisher):
    """Publicador real de YouTube. No sube nada si el video o el tema ya están publicados."""

    name = "youtube"

    def __init__(
        self,
        settings: Settings,
        *,
        transport: Transport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        logger: logging.Logger | None = None,
        history: HistoryStore | None = None,
        registry: PublishedRegistry | None = None,
        api: YouTubeApi | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.settings = settings
        self.log = logger or logging.getLogger("shorts.publish")
        self.sleep = sleep
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.policy = RetryPolicy(
            max_attempts=max(1, int(settings.yt_retries)),
            base_delay=float(settings.yt_backoff_base),
            max_delay=float(settings.yt_backoff_max),
        )
        self.transport: Transport = transport or UrllibTransport()
        self.history = history or HistoryStore(settings.history_path)
        self.registry = registry or PublishedRegistry(settings.state_dir)
        self.api = api or YouTubeApi(
            self.transport,
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret,
            refresh_token=settings.youtube_refresh_token,
            policy=self.policy,
            sleep=sleep,
            timeout=settings.yt_timeout,
            logger=self.log,
        )

    # ------------------------------------------------------------------ #
    # Validación y deduplicación
    # ------------------------------------------------------------------ #
    def validate(self, video_path: Path | str, metadata: PublishMetadata) -> None:
        path = Path(video_path)
        if not path.is_file():
            raise PublishError(f"No existe el video que se quiere publicar: {path}")
        if path.stat().st_size <= 0:
            raise PublishError(f"El archivo del video está vacío: {path}")
        if path.suffix.lower() != ".mp4":
            raise PublishError(f"El video debe ser un archivo .mp4: {path}")
        if not metadata.title or len(metadata.title) > 100:
            raise PublishConfigError("El título de YouTube debe tener entre 1 y 100 caracteres.")
        if metadata.privacy_status not in ALLOWED_VISIBILITIES:
            raise PublishConfigError(f"Visibilidad inválida: '{metadata.privacy_status}'.")
        if metadata.publish_at and metadata.privacy_status != "private":
            raise PublishConfigError("Para programar 'publishAt', la visibilidad debe ser private.")
        missing = self.settings.missing_youtube_credentials()
        if missing:
            raise PublishConfigError(
                "Faltan variables de entorno para publicar en YouTube: "
                + ", ".join(missing)
                + ". Añádelas a tu .env local o a los secrets del repositorio en GitHub Actions. "
                "Nunca las guardes en el repositorio."
            )

    def _existing_from_history(self, sha256: str, topic_id: str | None) -> dict[str, Any] | None:
        try:
            entries = self.history.entries()
        except Exception:
            return None
        for entry in entries:
            yt = entry.get("youtube") if isinstance(entry.get("youtube"), dict) else None
            if not yt or not yt.get("video_id"):
                continue
            if yt.get("status") not in ("uploaded", "duplicate"):
                continue
            matched = None
            if sha256 and yt.get("sha256") == sha256:
                matched = "history_sha256"
            elif topic_id and entry.get("topic_id") == topic_id:
                matched = "history_topic_id"
            if matched:
                return {
                    "video_id": yt.get("video_id"),
                    "url": yt.get("url") or shorts_url(str(yt.get("video_id"))),
                    "topic_id": entry.get("topic_id"),
                    "run_id": entry.get("run_id"),
                    "title": yt.get("title") or entry.get("title"),
                    "privacy_status": yt.get("visibility") or yt.get("privacy_status"),
                    "publish_at": yt.get("publish_at"),
                    "state": yt.get("state"),
                    "sha256": yt.get("sha256"),
                    "matched_by": matched,
                }
        return None

    def _topic_duplicate_was_deleted(self, existing: Mapping[str, Any]) -> bool:
        """True si el duplicado es por tema y el video anterior ya no existe en YouTube (fue borrado).

        Un video borrado no debe bloquear la publicación de un video nuevo del mismo tema.
        El duplicado por hash del MP4 nunca pasa por acá: el mismo archivo no se sube dos veces.
        Si la consulta a la API falla, se mantiene la deduplicación por seguridad.
        """
        if "topic" not in str(existing.get("matched_by") or ""):
            return False
        video_id = str(existing.get("video_id") or "")
        if not video_id:
            return False
        try:
            still_exists = self.api.video_exists(video_id)
        except Exception as exc:
            self.log.warning(
                "No se pudo verificar si el video %s del registro sigue en YouTube (%s). Se mantiene la deduplicación.",
                video_id, exc,
            )
            return False
        if still_exists:
            return False
        self.log.info(
            "El video %s del tema '%s' ya no existe en YouTube (borrado). Se publica de nuevo.",
            video_id, existing.get("topic_id"),
        )
        return True

    def _duplicate_result(self, existing: Mapping[str, Any], sha256: str, metadata: PublishMetadata) -> PublishResult:
        video_id = str(existing.get("video_id") or "")
        result = PublishResult(
            ok=True,
            platform="youtube",
            status="duplicate",
            video_id=video_id,
            url=existing.get("url") or video_url(video_id, is_short=metadata.is_short),
            title=metadata.title,
            visibility=existing.get("privacy_status") or existing.get("visibility") or metadata.privacy_status,
            publish_at=existing.get("publish_at"),
            sha256=sha256,
            duplicate=True,
            state=existing.get("state") or "unknown",
            verification={
                "matched_by": existing.get("matched_by") or "registry",
                "existing_run_id": existing.get("run_id"),
                "existing_topic_id": existing.get("topic_id"),
                "existing_video_id": video_id,
            },
            error=None,
            attempts=0,
            raw={},
        )
        return result

    # ------------------------------------------------------------------ #
    # Publicación
    # ------------------------------------------------------------------ #
    def publish(
        self, video_path: Path | str, metadata: PublishMetadata, *, context: Mapping[str, Any] | None = None,
    ) -> PublishResult:
        self.validate(video_path, metadata)
        path = Path(video_path)
        ctx = dict(context or {})
        data = path.read_bytes()
        sha256 = sha256_bytes(data)
        topic_id = str(ctx.get("topic_id") or "")
        run_id = str(ctx.get("run_id") or path.parent.name or path.stem)

        # 1) Dedupe por hash del MP4 y por tema/ID ya publicado (registro + historial).
        existing = self.registry.find(sha256=sha256, topic_id=topic_id or None)
        if existing is None:
            existing = self._existing_from_history(sha256, topic_id or None)
        if existing is not None and self._topic_duplicate_was_deleted(existing):
            existing = None
        if existing is not None:
            self.log.info(
                "Video ya publicado: no se sube de nuevo (coincide por %s; video_id=%s).",
                existing.get("matched_by"), existing.get("video_id"),
            )
            return self._duplicate_result(existing, sha256, metadata)

        # 2) ¿Quedó una subida en curso de un intento anterior? Se verifica, no se vuelve a subir.
        inflight = self.registry.get_inflight(sha256)
        if inflight and inflight.get("video_id"):
            video_id = str(inflight["video_id"])
            url = str(inflight.get("url") or video_url(video_id, is_short=metadata.is_short))
            self.log.info("Existe una subida previa sin verificar (%s). Verifico su estado sin volver a subir.", video_id)
            try:
                info = self.api.verify_upload(
                    video_id,
                    attempts=self.settings.yt_verify_attempts,
                    interval=self.settings.yt_verify_interval,
                    is_short=metadata.is_short,
                )
            except PublishError as exc:
                exc.video_id = exc.video_id or video_id
                exc.url = exc.url or url
                raise
            result = self._finalize_upload(
                {"id": video_id, "reused_inflight": True}, info, metadata, sha256, topic_id, run_id,
                attempts=1 + max(0, self.api.retry_count), reused=True,
            )
            self._apply_thumbnail(result, metadata, ctx.get("thumbnail_path"))
            return result

        # 3) Subida nueva. Si la sesión resumible caduca, se abre otra (máximo 2 sesiones).
        video: dict[str, Any] | None = None
        start_retries = self.api.retry_count
        last_expired: UploadSessionExpired | None = None
        for session_attempt in (1, 2):
            try:
                upload_url = self.api.start_resumable_session(metadata, len(data))
                video = self.api.upload_bytes(upload_url, data)
                break
            except UploadSessionExpired as exc:
                last_expired = exc
                self.log.warning(
                    "La sesión de subida caducó (%s). Abro una sesión nueva (intento %d/2).", exc, session_attempt,
                )
        if video is None:
            raise PublishError(f"No se pudo completar la subida: la sesión resumible caducó dos veces. {last_expired}") from last_expired

        video_id = str(video.get("id") or "")
        if not video_id:
            raise YouTubeApiError("YouTube no devolvió el ID del video.")
        url = video_url(video_id, is_short=metadata.is_short)
        # Guardar ANTES de verificar: si la verificación falla, el siguiente intento no vuelve a subir.
        self.registry.set_inflight(
            {
                "sha256": sha256,
                "video_id": video_id,
                "url": url,
                "topic_id": topic_id,
                "run_id": run_id,
                "title": metadata.title,
                "privacy_status": metadata.privacy_status,
                "publish_at": metadata.publish_at,
                "uploaded_at": now_iso(),
            }
        )
        try:
            info = self.api.verify_upload(
                video_id, attempts=self.settings.yt_verify_attempts, interval=self.settings.yt_verify_interval,
                is_short=metadata.is_short,
            )
        except PublishError as exc:
            exc.video_id = video_id
            exc.url = url
            raise
        attempts = 1 + max(0, self.api.retry_count - start_retries)
        result = self._finalize_upload(video, info, metadata, sha256, topic_id, run_id, attempts=attempts, reused=False)
        self._apply_thumbnail(result, metadata, ctx.get("thumbnail_path"))
        return result

    def _apply_thumbnail(self, result: PublishResult, metadata: PublishMetadata, thumbnail_path: Any) -> None:
        """Sube la miniatura personalizada si corresponde. Nunca hace fallar la publicación."""
        if result.status != "uploaded" or metadata.is_short or not thumbnail_path:
            return
        path = Path(str(thumbnail_path))
        if not path.is_file():
            return
        try:
            self.api.set_thumbnail(str(result.video_id), path)
        except Exception as exc:  # miniatura opcional: se avisa y el video queda publicado igual
            result.verification = {**(result.verification or {}), "thumbnail": f"error: {exc}"}
            self.log.warning(
                "No se pudo subir la miniatura de %s: %s. El video quedó publicado igual.", result.video_id, exc,
            )
            return
        result.verification = {**(result.verification or {}), "thumbnail": "uploaded"}
        self.log.info("Miniatura personalizada subida para el video %s (%s).", result.video_id, path.name)

    def _finalize_upload(
        self, video: Mapping[str, Any], info: Mapping[str, Any], metadata: PublishMetadata,
        sha256: str, topic_id: str, run_id: str, *, attempts: int, reused: bool,
    ) -> PublishResult:
        video_id = str(info.get("video_id") or video.get("id") or "")
        url = str(info.get("url") or video_url(video_id, is_short=metadata.is_short))
        state = str(info.get("state") or "unknown")
        if state == "failed":
            reason = (
                info.get("processing_failure_reason") or info.get("failure_reason")
                or info.get("rejection_reason") or "motivo desconocido"
            )
            message = (
                f"YouTube recibió el video {video_id}, pero el procesamiento falló ({reason}). "
                f"No se volverá a subir automáticamente; revisa el video en YouTube Studio: {url}"
            )
            err = PublishError(message, video_id=video_id, url=url, state=state)
            err.verification = dict(info)  # type: ignore[attr-defined]
            raise err

        privacy = str(info.get("privacy_status") or metadata.privacy_status)
        publish_at = info.get("publish_at") or metadata.publish_at
        timestamp = now_iso()
        record = {
            "sha256": sha256,
            "video_id": video_id,
            "url": url,
            "topic_id": topic_id or f"video-{video_id}",
            "run_id": run_id,
            "title": metadata.title,
            "visibility": privacy,
            "privacy_status": privacy,
            "publish_at": publish_at,
            "state": state,
            "upload_status": info.get("upload_status"),
            "processing_status": info.get("processing_status"),
            "published_at": timestamp,
            "uploaded_at": timestamp,
        }
        self.registry.record_published(record)
        self.registry.clear_inflight(sha256)
        self.log.info(
            "Video subido a YouTube: id=%s url=%s estado=%s visibilidad=%s%s",
            video_id, url, state, privacy, f" programado={publish_at}" if publish_at else "",
        )
        return PublishResult(
            ok=True,
            platform="youtube",
            status="uploaded",
            video_id=video_id,
            url=url,
            title=metadata.title,
            visibility=privacy,
            publish_at=publish_at,
            sha256=sha256,
            duplicate=False,
            state=state,
            verification=dict(info),
            error=None,
            attempts=max(1, int(attempts)),
            raw={"video": dict(video), "reused_inflight": reused},
        )


__all__ = [
    "OAUTH_TOKEN_URL", "YOUTUBE_UPLOAD_URL", "YOUTUBE_API_URL", "YOUTUBE_THUMBNAIL_URL", "YOUTUBE_UPLOAD_SCOPE",
    "YOUTUBE_READONLY_SCOPE", "REQUIRED_ENV_VARS", "RetryPolicy", "OAuthTokenError", "YouTubeApiError",
    "UploadSessionExpired", "YouTubeApi", "YouTubePublisher", "upload_state", "summarize_video_resource",
    "sha256_file", "sha256_bytes",
]
