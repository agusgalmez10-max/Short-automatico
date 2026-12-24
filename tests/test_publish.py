"""Pruebas de la publicación en YouTube con la API simulada (sin red ni credenciales reales).

Cubren: metadatos, flujo de subida resumible, verificación con videos.list, dedupe por hash y por tema,
reintentos con backoff (5xx, 429, cuota, red), reanudación tras corte de conexión, credenciales faltantes,
errores OAuth y que un reintento no vuelva a subir un video ya creado (inflight).
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

import pytest

from shorts.publish import (
    OAUTH_TOKEN_URL,
    YOUTUBE_API_URL,
    YOUTUBE_UPLOAD_URL,
    OAuthTokenError,
    PublishConfigError,
    PublishError,
    PublishedRegistry,
    YouTubeApiError,
    build_publish_metadata,
    build_youtube_title,
    metadata_to_api_body,
    normalize_publish_at,
    publish_video,
    sha256_file,
    shorts_url,
)
from shorts.publish.http import HttpResponse, NetworkError
from shorts.history import HistoryStore
from shorts.publish import youtube as yt_module

TOKEN_URL = OAUTH_TOKEN_URL
UPLOAD_BASE = YOUTUBE_UPLOAD_URL
API_BASE = YOUTUBE_API_URL
SESSION_URL = "https://upload.example/session/1"
NOW = datetime(2026, 12, 19, 12, 0, 0, tzinfo=timezone.utc)


# --------------------------------------------------------------------------- #
# Utilidades de simulación
# --------------------------------------------------------------------------- #
def jresp(status: int, payload: Any, headers: dict[str, str] | None = None) -> HttpResponse:
    return HttpResponse(status, {k.lower(): v for k, v in (headers or {}).items()}, json.dumps(payload).encode("utf-8"))


def google_error(status: int, reason: str | None = None, message: str = "error de prueba") -> HttpResponse:
    payload: dict[str, Any] = {"error": {"code": status, "message": message}}
    if reason:
        payload["error"]["errors"] = [{"reason": reason, "message": message}]
    return jresp(status, payload)


def status_resource(
    video_id: str = "VID123", *, privacy: str = "public", upload: str = "processed",
    processing: str = "succeeded", publish_at: str | None = None, failure_reason: str | None = None,
) -> dict[str, Any]:
    status: dict[str, Any] = {"privacyStatus": privacy, "uploadStatus": upload, "selfDeclaredMadeForKids": False}
    if publish_at:
        status["publishAt"] = publish_at
    if upload == "failed":
        status["failureReason"] = failure_reason or "codec"
    return {
        "id": video_id,
        "snippet": {"title": "Título de prueba #Shorts", "channelTitle": "Canal de prueba", "categoryId": "24"},
        "status": status,
        "processingDetails": {"processingStatus": processing},
    }


class FakeTransport:
    """Transporte HTTP simulado: OAuth, sesión resumible, subida por PUT y videos.list."""

    def __init__(self, *, video_id: str = "VID123") -> None:
        self.calls: list[dict[str, Any]] = []
        self.queues: dict[str, list[Any]] = {}
        self.video_id = video_id
        self.privacy = "public"
        self.upload_status = "processed"
        self.processing_status = "succeeded"
        self.publish_at: str | None = None
        self.items: list[dict[str, Any]] | None = None
        self.upload_buffers: dict[str, bytearray] = {}
        self.status_queries: list[dict[str, list[str]]] = []

    def queue(self, stage: str, *actions: Any) -> None:
        self.queues.setdefault(stage, []).extend(actions)

    def stage_calls(self, stage: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["stage"] == stage]

    @staticmethod
    def _stage(method: str, url: str) -> str:
        if url.startswith(TOKEN_URL):
            return "token"
        if method == "POST" and url.split("?")[0] == UPLOAD_BASE:
            return "init"
        if method == "PUT" and url.startswith("https://upload.example/"):
            return "upload"
        if method == "POST" and "/upload/youtube/v3/thumbnails/set" in url:
            return "thumbnail"
        if method == "GET" and url.startswith(API_BASE):
            return "status"
        return "other"

    def request(self, method: str, url: str, *, headers=None, data=None, timeout: float = 60.0) -> HttpResponse:
        hdrs = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
        stage = self._stage(method, url)
        self.calls.append({"stage": stage, "method": method, "url": url, "headers": hdrs, "data": data or b""})
        if stage == "status":
            self.status_queries.append(parse_qs(urlparse(url).query))
        queue = self.queues.get(stage)
        if queue:
            action = queue.pop(0)
            if isinstance(action, BaseException):
                raise action
            if callable(action):
                return action(method, url, hdrs, data or b"")
            return action
        if stage == "token":
            return jresp(200, {"access_token": "access-token-1", "expires_in": 3600, "scope": yt_module.YOUTUBE_UPLOAD_SCOPE})
        if stage == "init":
            return jresp(200, {}, headers={"location": SESSION_URL})
        if stage == "upload":
            return self._upload_default(url, hdrs, data or b"")
        if stage == "thumbnail":
            return jresp(200, {"kind": "youtube#thumbnailSetResponse", "items": [{"default": {"url": "https://i.ytimg.com/vi/x/hqdefault.jpg"}}]})
        if stage == "status":
            items = self.items
            if items is None:
                items = [status_resource(
                    self.video_id, privacy=self.privacy, upload=self.upload_status,
                    processing=self.processing_status, publish_at=self.publish_at,
                )]
            return jresp(200, {"items": items})
        raise AssertionError(f"Petición inesperada: {method} {url}")

    def _upload_default(self, url: str, hdrs: dict[str, str], data: bytes) -> HttpResponse:
        content_range = hdrs.get("content-range")
        if content_range:
            match = re.match(r"bytes (\d+)-(\d+)/(\d+)", content_range)
            if match:
                start, end, total = (int(match.group(i)) for i in (1, 2, 3))
                if end + 1 == total and len(data) == end - start + 1:
                    return jresp(200, {"id": self.video_id})
        elif data:
            return jresp(200, {"id": self.video_id})
        buffer = self.upload_buffers.setdefault(url, bytearray())
        buffer.extend(data)
        return jresp(308, {}, headers={"range": f"bytes=0-{len(buffer) - 1}"} if buffer else {})


# --------------------------------------------------------------------------- #
# Helpers de configuración y videos
# --------------------------------------------------------------------------- #
def configure(settings, **overrides):
    settings.google_client_id = "client-id-de-prueba"
    settings.google_client_secret = "client-secret-de-prueba"
    settings.youtube_refresh_token = "refresh-token-de-prueba"
    settings.yt_visibility = "public"
    settings.yt_publish_at = ""
    settings.yt_retries = 3
    settings.yt_backoff_base = 0.5
    settings.yt_backoff_max = 4.0
    settings.yt_verify_attempts = 2
    settings.yt_verify_interval = 0.0
    for key, value in overrides.items():
        setattr(settings, key, value)
    return settings


def make_run(
    settings, topic_id: str = "hipo", *, data: bytes | None = None, run_name: str | None = None,
    title: str = "¿Para qué sirve el hipo?",
):
    run_dir = Path(settings.output_dir) / (run_name or f"2026-12-19_{topic_id}")
    run_dir.mkdir(parents=True, exist_ok=True)
    payload = data if data is not None else (b"\x00\x00\x00\x18ftypmp42" + b"video-de-prueba-" * 200)
    video = run_dir / f"{run_dir.name}.mp4"
    video.write_bytes(payload)
    topic = {"id": topic_id, "subject": "El hipo", "title": title, "category": "ciencia"}
    script = {
        "topic_id": topic_id, "title": title, "category": "ciencia",
        "hook": "¿Sabías que el hipo es un reflejo?",
        "ideas": [{"text": "El diafragma se contrae de golpe."}, {"text": "Sirve para expulsar aire."}],
        "closing": "¡Sigue aprendiendo!",
        "full_text": "¿Sabías que el hipo es un reflejo? El diafragma se contrae de golpe y sirve para expulsar aire del estómago. ¡Sigue aprendiendo!",
    }
    manifest = {"run_id": run_dir.name, "topic": topic, "script": script, "publish": {"status": "pending"}}
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    (run_dir / "guion.json").write_text(json.dumps({"topic": topic, "script": script}, ensure_ascii=False), encoding="utf-8")
    return video, run_dir


# --------------------------------------------------------------------------- #
# Metadatos
# --------------------------------------------------------------------------- #
def test_metadata_from_guion_builds_youtube_payload():
    script = {
        "title": "¿Para qué sirve el hipo?",
        "category": "familia",
        "hook": "Gancho.",
        "ideas": [{"text": "Idea uno."}, {"text": "Idea dos."}],
        "closing": "Cierre.",
        "full_text": "Gancho. Idea uno. Idea dos. Cierre.",
    }
    topic = {"id": "hipo", "subject": "El hipo", "title": "¿Para qué sirve el hipo?", "category": "familia"}
    meta = build_publish_metadata(script, topic, visibility="public", brand="Bit Curioso")
    assert len(meta.title) <= 100 and meta.title.endswith("#Shorts")
    assert meta.title == "¿Para qué sirve el hipo? #Shorts"
    assert "Gancho. Idea uno. Idea dos. Cierre." in meta.description
    assert "#Shorts" in meta.description and "#Familia" in meta.description
    assert meta.category_id == "24"
    assert meta.privacy_status == "public"
    assert meta.made_for_kids is False
    assert meta.language == "es-419" and meta.default_audio_language == "es-419"
    assert meta.notify_subscribers is True
    assert meta.publish_at is None
    assert "Shorts" in meta.tags and any(t.casefold() == "familia" for t in meta.tags)
    assert any("#" in t for t in meta.tags) is False
    body = metadata_to_api_body(meta)
    assert body["snippet"]["title"] == meta.title
    assert body["snippet"]["description"] == meta.description
    assert body["snippet"]["tags"] == meta.tags
    assert body["snippet"]["categoryId"] == "24"
    assert body["snippet"]["defaultLanguage"] == "es-419"
    assert body["snippet"]["defaultAudioLanguage"] == "es-419"
    assert body["status"] == {"privacyStatus": "public", "selfDeclaredMadeForKids": False}
    assert "publishAt" not in body["status"]


def test_long_video_metadata_has_no_shorts_and_uses_watch_url(settings):
    configure(settings)
    video, run_dir = make_run(settings, run_name="2026-12-19_compilado-32-historias")
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest["format"] = "long"
    manifest["script"]["title"] = "32 historias con giro final #Shorts"
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    meta = build_publish_metadata(manifest["script"], manifest["topic"], visibility="public", shorts=False)
    assert "#Shorts" not in meta.title and len(meta.title) <= 100
    assert meta.title == "32 historias con giro final"
    assert "#Shorts" not in meta.description and "#Historia" in meta.description
    assert "Shorts" not in meta.tags and meta.is_short is False
    fake = FakeTransport()
    result = publish_video(settings, video, transport=fake, sleep=lambda s: None)
    assert result["status"] == "uploaded"
    assert result["url"] == "https://www.youtube.com/watch?v=VID123"
    body = json.loads(fake.stage_calls("init")[0]["data"].decode("utf-8"))
    assert "#Shorts" not in body["snippet"]["title"]


def test_long_and_short_videos_upload_thumbnail(settings):
    configure(settings)
    video, run_dir = make_run(settings, run_name="2026-12-21_compilado-33-historias")
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest["format"] = "long"
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    thumb = run_dir / "thumbnail.jpg"
    thumb.write_bytes(b"\xff\xd8\xff\xe0" + b"miniatura" * 200)

    fake = FakeTransport()
    result = publish_video(settings, video, transport=fake, sleep=lambda s: None)
    assert result["status"] == "uploaded"
    calls = fake.stage_calls("thumbnail")
    assert len(calls) == 1
    assert calls[0]["method"] == "POST" and "videoId=VID123" in calls[0]["url"]
    assert calls[0]["headers"]["content-type"] == "image/jpeg"
    assert calls[0]["data"] == thumb.read_bytes()
    assert result["verification"]["thumbnail"] == "uploaded"

    # En un Short la miniatura personalizada tambien se sube.
    short_video, short_dir = make_run(
        settings, topic_id="hipo-corto", run_name="2026-12-21_hipo-corto",
        data=b"\x00\x00\x00\x18ftypmp42" + b"otro-video-de-prueba-" * 200,
    )
    (short_dir / "thumbnail.jpg").write_bytes(thumb.read_bytes())
    fake_short = FakeTransport(video_id="VID124")
    short_result = publish_video(settings, short_video, transport=fake_short, sleep=lambda s: None)
    assert short_result["status"] == "uploaded"
    short_calls = fake_short.stage_calls("thumbnail")
    assert len(short_calls) == 1 and "videoId=VID124" in short_calls[0]["url"]
    assert short_result["verification"]["thumbnail"] == "uploaded"


def test_title_is_limited_to_100_chars_and_keeps_shorts():
    long_title = "Una pregunta larguísima sobre el universo " * 5
    title = build_youtube_title(long_title)
    assert len(title) <= 100 and title.endswith("#Shorts") and title.count("#Shorts") == 1
    already = build_youtube_title("Título con #shorts incluido", )
    assert already.lower().count("#shorts") == 1 and len(already) <= 100
    exact = build_youtube_title("x" * 100)
    assert len(exact) <= 100 and exact.endswith("#Shorts")


def test_publish_at_normalizes_and_forces_private():
    meta = build_publish_metadata(
        {"title": "T", "category": "ciencia", "full_text": "Resumen."}, {"id": "t", "title": "Tema"},
        visibility="public", publish_at="2026-12-20T09:00:00-06:00", now=NOW,
    )
    assert meta.publish_at == "2026-12-20T15:00:00Z"
    assert meta.privacy_status == "private"
    body = metadata_to_api_body(meta)
    assert body["status"]["privacyStatus"] == "private"
    assert body["status"]["publishAt"] == "2026-12-20T15:00:00Z"
    assert normalize_publish_at("2026-12-20T15:00:00Z", now=NOW) == "2026-12-20T15:00:00Z"
    with pytest.raises(PublishConfigError, match="zona horaria"):
        normalize_publish_at("2026-12-20T15:00:00", now=NOW)
    with pytest.raises(PublishConfigError, match="futura"):
        normalize_publish_at("2026-12-19T11:00:00Z", now=NOW)
    with pytest.raises(PublishConfigError, match="Visibilidad inválida"):
        build_publish_metadata({"title": "T"}, {}, visibility="oculto")


# --------------------------------------------------------------------------- #
# Flujo completo de subida
# --------------------------------------------------------------------------- #
def test_full_upload_flow_payload_status_and_history(settings):
    configure(settings)
    video, run_dir = make_run(settings)
    fake = FakeTransport()
    result = publish_video(settings, video, transport=fake, sleep=lambda s: None, now=lambda: NOW)

    assert result["ok"] is True and result["status"] == "uploaded" and result["duplicate"] is False
    assert result["video_id"] == "VID123"
    assert result["url"] == "https://youtube.com/shorts/VID123" == shorts_url("VID123")
    assert result["state"] == "published"
    assert result["visibility"] == "public"
    assert result["attempts"] == 1
    assert result["sha256"] == hashlib.sha256(video.read_bytes()).hexdigest()

    # 1) Token OAuth: refresh_token, sin secretos en la URL.
    token_calls = fake.stage_calls("token")
    assert len(token_calls) == 1
    token_body = parse_qs(token_calls[0]["data"].decode("utf-8"))
    assert token_body["grant_type"] == ["refresh_token"]
    assert token_body["refresh_token"] == ["refresh-token-de-prueba"]
    assert token_body["client_id"] == ["client-id-de-prueba"]
    assert token_body["client_secret"] == ["client-secret-de-prueba"]
    assert token_calls[0]["method"] == "POST" and token_calls[0]["url"] == OAUTH_TOKEN_URL

    # 2) Inicio de la sesión resumible: parámetros oficiales y cuerpo correcto.
    init_calls = fake.stage_calls("init")
    assert len(init_calls) == 1
    parsed = urlparse(init_calls[0]["url"])
    assert parsed.scheme == "https" and parsed.netloc == "youtube.googleapis.com"
    assert parsed.path == "/upload/youtube/v3/videos"
    query = parse_qs(parsed.query)
    assert query["uploadType"] == ["resumable"]
    assert query["part"] == ["snippet,status"]
    assert query["notifySubscribers"] == ["true"]
    body = json.loads(init_calls[0]["data"].decode("utf-8"))
    assert body["snippet"]["title"].endswith("#Shorts") and len(body["snippet"]["title"]) <= 100
    assert body["snippet"]["categoryId"] == "24"
    assert body["snippet"]["defaultLanguage"] == "es-419"
    assert body["snippet"]["defaultAudioLanguage"] == "es-419"
    assert body["snippet"]["tags"] and "Shorts" in body["snippet"]["tags"]
    assert "¿Sabías que el hipo es un reflejo?" in body["snippet"]["description"]
    assert "#Shorts" in body["snippet"]["description"]
    assert body["status"] == {"privacyStatus": "public", "selfDeclaredMadeForKids": False}
    assert init_calls[0]["headers"]["authorization"] == "Bearer access-token-1"
    assert init_calls[0]["headers"]["x-upload-content-length"] == str(video.stat().st_size)
    assert init_calls[0]["headers"]["x-upload-content-type"] == "video/mp4"

    # 3) Subida del MP4 por PUT a la URL de sesión devuelta en Location.
    upload_calls = fake.stage_calls("upload")
    assert len(upload_calls) == 1
    assert upload_calls[0]["method"] == "PUT" and upload_calls[0]["url"] == SESSION_URL
    assert upload_calls[0]["data"] == video.read_bytes()
    assert upload_calls[0]["headers"]["content-type"] == "video/mp4"
    assert "content-range" not in upload_calls[0]["headers"]

    # 4) Verificación con videos.list (status, snippet, processingDetails).
    status_calls = fake.stage_calls("status")
    assert len(status_calls) == 1
    status_query = parse_qs(urlparse(status_calls[0]["url"]).query)
    assert status_query["id"] == ["VID123"]
    assert status_query["part"] == ["status,snippet,processingDetails"]
    assert status_calls[0]["headers"]["authorization"] == "Bearer access-token-1"

    # 5) Registro en historial, manifiesto, registro de publicados e inflight limpio.
    entry = HistoryStore(settings.history_path).get(result["entry"]["run_id"])
    yt = entry["youtube"]
    assert yt["status"] == "uploaded" and yt["video_id"] == "VID123"
    assert yt["url"] == "https://youtube.com/shorts/VID123"
    assert yt["state"] == "published" and yt["error"] is None
    assert yt["sha256"] == result["sha256"] and yt["privacy_status"] == "public"
    assert yt["verification"]["processing_status"] == "succeeded"
    assert yt["verification"]["upload_status"] == "processed"
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["publish"]["status"] == "uploaded" and manifest["publish"]["video_id"] == "VID123"
    registry = PublishedRegistry(settings.state_dir)
    assert registry.find(sha256=result["sha256"])["video_id"] == "VID123"
    assert registry.find(topic_id="hipo")["video_id"] == "VID123"
    assert registry.get_inflight(result["sha256"]) is None


def test_upload_resumes_with_content_range_after_network_error(settings):
    configure(settings, yt_backoff_base=0.75)
    video, _ = make_run(settings)
    data = video.read_bytes()
    fake = FakeTransport()
    sleeps: list[float] = []
    first_put = True

    def upload_action(method, url, hdrs, body):
        nonlocal first_put
        if first_put:
            first_put = False
            raise NetworkError("conexión cortada a mitad de subida")
        if hdrs.get("content-range") == f"bytes */{len(data)}":
            return jresp(308, {}, headers={"range": "bytes=0-4"})
        raise AssertionError(f"PUT inesperado: {hdrs}")

    fake.queue("upload", upload_action, upload_action)
    result = publish_video(settings, video, transport=fake, sleep=sleeps.append)

    assert result["status"] == "uploaded" and result["video_id"] == "VID123"
    upload_calls = fake.stage_calls("upload")
    assert len(upload_calls) == 3
    assert upload_calls[0]["headers"].get("content-range") is None
    assert upload_calls[1]["headers"]["content-range"] == f"bytes */{len(data)}"
    assert upload_calls[1]["data"] == b""
    # Reanuda exactamente desde el byte 5 confirmado por el Range del 308.
    assert upload_calls[2]["headers"]["content-range"] == f"bytes 5-{len(data) - 1}/{len(data)}"
    assert upload_calls[2]["data"] == data[5:]
    assert upload_calls[2]["headers"]["content-length"] == str(len(data) - 5)
    assert sleeps == [0.75]  # backoff tras el fallo de red
    assert result["attempts"] == 2
    entry = HistoryStore(settings.history_path).get(result["entry"]["run_id"])
    assert entry["youtube"]["status"] == "uploaded" and entry["youtube"]["video_id"] == "VID123"


def test_retries_with_backoff_on_503_and_429(settings):
    configure(settings, yt_retries=4, yt_backoff_base=0.25, yt_backoff_max=4.0)
    video, _ = make_run(settings)
    fake = FakeTransport()
    fake.queue("init", google_error(503, "backendError", "servicio no disponible"), google_error(429, "rateLimitExceeded", "demasiadas peticiones"))
    sleeps: list[float] = []
    result = publish_video(settings, video, transport=fake, sleep=sleeps.append)

    assert result["status"] == "uploaded" and result["video_id"] == "VID123"
    assert len(fake.stage_calls("init")) == 3  # 503, 429 y éxito
    # Espera exponencial: base*2^0 y base*2^1. El token se renueva una sola vez.
    assert sleeps == [0.25, 0.5]
    assert len(fake.stage_calls("token")) == 1
    # El cuerpo de la subida no cambió entre reintentos.
    bodies = [json.loads(c["data"].decode("utf-8")) for c in fake.stage_calls("init")]
    assert bodies[0] == bodies[1] == bodies[2]


def test_retry_on_server_error_during_upload_uses_status_query(settings):
    configure(settings, yt_backoff_base=0.5)
    video, _ = make_run(settings)
    fake = FakeTransport()
    calls = {"n": 0}

    def upload_action(method, url, hdrs, body):
        calls["n"] += 1
        if calls["n"] == 1:
            return google_error(500, "internalError", "error interno")
        return FakeTransport()._upload_default(url, hdrs, body)

    fake.queue("upload", upload_action)
    sleeps: list[float] = []
    result = publish_video(settings, video, transport=fake, sleep=sleeps.append)
    assert result["status"] == "uploaded"
    upload_calls = fake.stage_calls("upload")
    # 1) PUT -> 500; 2) consulta 'bytes */total' -> 308 (0 bytes recibidos); 3) reenvío completo -> 200.
    assert len(upload_calls) == 3
    assert upload_calls[1]["headers"]["content-range"] == f"bytes */{video.stat().st_size}"
    assert upload_calls[2]["headers"].get("content-range") is None
    assert upload_calls[2]["data"] == video.read_bytes()
    assert sleeps == [0.5]


def test_quota_exceeded_403_retries_then_fails_with_clear_message(settings):
    configure(settings, yt_retries=2, yt_backoff_base=0.4)
    video, run_dir = make_run(settings)
    fake = FakeTransport()
    fake.queue("init", google_error(403, "quotaExceeded", "The request cannot be completed because you have exceeded your quota."),
               google_error(403, "quotaExceeded", "The request cannot be completed because you have exceeded your quota."))
    sleeps: list[float] = []
    with pytest.raises(YouTubeApiError) as excinfo:
        publish_video(settings, video, transport=fake, sleep=sleeps.append)
    message = str(excinfo.value)
    assert "cuota" in message and "HTTP 403" in message and "quotaExceeded" in message
    assert len(fake.stage_calls("init")) == 2
    assert sleeps == [0.4]  # un solo reintento (max_attempts=2)
    assert fake.stage_calls("upload") == []
    entry = HistoryStore(settings.history_path).entries()[0]
    assert entry["youtube"]["status"] == "failed" and "cuota" in entry["youtube"]["error"]
    assert entry["youtube"]["video_id"] is None
    assert json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))["publish"]["status"] == "failed"


def test_non_retryable_400_does_not_retry(settings):
    configure(settings, yt_retries=4)
    video, _ = make_run(settings)
    fake = FakeTransport()
    fake.queue("init", google_error(400, "invalidTitle", "El título no es válido"))
    sleeps: list[float] = []
    with pytest.raises(YouTubeApiError) as excinfo:
        publish_video(settings, video, transport=fake, sleep=sleeps.append)
    assert "HTTP 400" in str(excinfo.value) and "invalidTitle" in str(excinfo.value)
    assert len(fake.stage_calls("init")) == 1
    assert sleeps == []
    assert fake.stage_calls("upload") == []


def test_oauth_invalid_grant_gives_actionable_message(settings):
    configure(settings)
    video, _ = make_run(settings)
    fake = FakeTransport()
    fake.queue("token", jresp(400, {"error": "invalid_grant", "error_description": "Token has been expired or revoked."}))
    with pytest.raises(OAuthTokenError) as excinfo:
        publish_video(settings, video, transport=fake, sleep=lambda s: None)
    message = str(excinfo.value)
    assert "invalid_grant" in message and "YOUTUBE_REFRESH_TOKEN" in message
    assert "client-secret-de-prueba" not in message and "refresh-token-de-prueba" not in message
    assert fake.stage_calls("init") == []
    entry = HistoryStore(settings.history_path).entries()[0]
    assert entry["youtube"]["status"] == "failed" and "invalid_grant" in entry["youtube"]["error"]


def test_missing_credentials_fail_clearly_and_record_failure(settings):
    configure(settings, google_client_id="", google_client_secret="", youtube_refresh_token="")
    video, run_dir = make_run(settings)
    fake = FakeTransport()
    with pytest.raises(PublishConfigError) as excinfo:
        publish_video(settings, video, transport=fake, sleep=lambda s: None)
    message = str(excinfo.value)
    for name in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        assert name in message
    assert fake.calls == []  # ni siquiera se intenta renovar el token
    entry = HistoryStore(settings.history_path).entries()[0]
    assert entry["youtube"]["status"] == "failed" and "GOOGLE_CLIENT_ID" in entry["youtube"]["error"]
    assert entry["topic_id"] == "hipo" and entry["mode"] == "publish-only"
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["publish"]["status"] == "failed"


# --------------------------------------------------------------------------- #
# Dedupe y reintentos sin resubir
# --------------------------------------------------------------------------- #
def test_daily_long_compilations_with_same_topic_id_are_not_blocked(settings):
    """Cada compilacion diaria comparte el id "compilado-historias": la de otro dia no debe quedar como duplicada."""
    configure(settings)

    def make_long(run_name: str, data: bytes):
        video, run_dir = make_run(settings, "compilado-historias", data=data, run_name=run_name, title="32 historias con giro final")
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        manifest["format"] = "long"
        (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        return video

    day1 = make_long("2026-12-20_compilado-32-historias", b"compilado-dia-uno" * 100)
    day2 = make_long("2026-12-21_compilado-33-historias", b"compilado-dia-dos" * 100)
    first = publish_video(settings, day1, transport=FakeTransport(), sleep=lambda s: None)
    assert first["status"] == "uploaded" and first["duplicate"] is False
    second = publish_video(settings, day2, transport=FakeTransport(), sleep=lambda s: None)
    assert second["status"] == "uploaded" and second["duplicate"] is False
    # El mismo MP4 del mismo dia sigue deduplicado por hash (no se resube).
    again = publish_video(settings, day2, transport=FakeTransport(), sleep=lambda s: None)
    assert again["status"] == "duplicate" and again["matched_by"] == "sha256"


def test_dedupe_by_hash_and_topic_never_uploads_twice(settings):
    configure(settings)
    video, _ = make_run(settings, "hipo")
    fake = FakeTransport()
    first = publish_video(settings, video, transport=fake, sleep=lambda s: None)
    assert first["status"] == "uploaded"
    calls_after_first = len(fake.calls)

    # Mismo MP4 (mismo hash): duplicado, sin ninguna llamada a la API.
    again = publish_video(settings, video, transport=FakeTransport(), sleep=lambda s: None)
    assert again["status"] == "duplicate" and again["duplicate"] is True and again["ok"] is True
    assert again["video_id"] == "VID123" and again["url"] == "https://youtube.com/shorts/VID123"
    assert again["matched_by"] == "sha256" and again["attempts"] == 0
    assert again["sha256"] == first["sha256"]

    # Otro MP4 (hash distinto) pero mismo tema: duplicado por topic_id.
    other_video, _ = make_run(settings, "hipo", data=b"otro-video-con-mismo-tema" * 50, run_name="2026-12-19_hipo-2")
    by_topic = publish_video(settings, other_video, transport=FakeTransport(), sleep=lambda s: None)
    assert by_topic["status"] == "duplicate" and by_topic["matched_by"] == "topic_id"
    assert by_topic["video_id"] == "VID123"
    assert len(fake.calls) == calls_after_first

    # Tema distinto y bytes distintos: sí se sube.
    third_video, _ = make_run(settings, "venus-dia-largo", data=b"video-de-venus" * 120)
    third = publish_video(settings, third_video, transport=fake, sleep=lambda s: None)
    assert third["status"] == "uploaded" and third["video_id"] == "VID123"
    assert third["entry"]["topic_id"] == "venus-dia-largo"
    assert len(fake.stage_calls("init")) == 2

    # Si se pierde state/published.json, el historial sigue impidiendo duplicados (por hash y por tema).
    (Path(settings.state_dir) / "published.json").unlink()
    fake2 = FakeTransport()
    # Mismos bytes que el primer video, pero en otro tema: coincide por hash del MP4 en el historial.
    copy_video, _ = make_run(settings, "copia-del-hipo", data=video.read_bytes())
    from_history = publish_video(settings, copy_video, transport=fake2, sleep=lambda s: None)
    assert from_history["status"] == "duplicate" and from_history["matched_by"] == "history_sha256"
    assert from_history["video_id"] == "VID123"
    assert fake2.calls == []
    # Bytes nuevos con un tema ya publicado (hipo): coincide por topic_id en el historial.
    fresh_hipo, _ = make_run(settings, "hipo", data=b"otro-video-diferente-del-hipo" * 40, run_name="2026-12-19_hipo-3")
    from_history_topic = publish_video(settings, fresh_hipo, transport=fake2, sleep=lambda s: None)
    assert from_history_topic["status"] == "duplicate" and from_history_topic["matched_by"] == "history_topic_id"
    assert from_history_topic["video_id"] == "VID123"
    # Para un duplicado por tema se consulta una vez si el video anterior sigue en YouTube.
    assert [c["stage"] for c in fake2.calls] == ["token", "status"]
    status_call = fake2.stage_calls("status")[0]
    assert parse_qs(urlparse(status_call["url"]).query)["id"] == ["VID123"]
    # El historial tiene una entrada por video (la del primer video se actualizó, no se duplicó).
    entries = HistoryStore(settings.history_path).entries()
    assert len(entries) == 5
    assert all(e["youtube"]["status"] in ("uploaded", "duplicate") for e in entries)
    assert len([e for e in entries if e["topic_id"] == "hipo" and e["youtube"]["status"] == "uploaded"]) == 1


def test_deleted_previous_video_by_topic_allows_publishing_the_new_one(settings):
    """Si el video anterior de un tema fue borrado de YouTube, un video nuevo del mismo tema se publica."""
    configure(settings)
    video, _ = make_run(settings, "luna-teaser")
    first = publish_video(settings, video, transport=FakeTransport(), sleep=lambda s: None)
    assert first["status"] == "uploaded"

    fresh, _ = make_run(
        settings, "luna-teaser", data=b"video-nuevo-del-mismo-tema" * 60, run_name="2026-12-24_luna-teaser",
    )
    fake = FakeTransport(video_id="VID999")
    # videos.list no devuelve el video viejo (VID123): fue borrado del canal.
    fake.queue("status", jresp(200, {"items": []}))
    second = publish_video(settings, fresh, transport=fake, sleep=lambda s: None)
    assert second["status"] == "uploaded" and second["duplicate"] is False
    assert second["video_id"] == "VID999"
    assert len(fake.stage_calls("init")) == 1
    assert PublishedRegistry(settings.state_dir).find(topic_id="luna-teaser")["video_id"] == "VID999"


def test_retry_after_verification_failure_does_not_resubmit_inflight(settings):
    configure(settings, yt_retries=2, yt_backoff_base=0.5, yt_verify_attempts=1)
    video, _ = make_run(settings)
    sha = sha256_file(video)
    fake = FakeTransport()
    # La subida va bien, pero videos.list falla siempre (500): el video YA existe en YouTube.
    fake.queue("status", google_error(500, "internalError", "fallo temporal"), google_error(500, "internalError", "fallo temporal"))
    with pytest.raises(YouTubeApiError) as excinfo:
        publish_video(settings, video, transport=fake, sleep=lambda s: None)
    assert getattr(excinfo.value, "video_id", None) == "VID123"
    assert getattr(excinfo.value, "url", None) == "https://youtube.com/shorts/VID123"
    assert len(fake.stage_calls("init")) == 1 and len(fake.stage_calls("upload")) == 1
    registry = PublishedRegistry(settings.state_dir)
    inflight = registry.get_inflight(sha)
    assert inflight and inflight["video_id"] == "VID123"
    assert registry.find(sha256=sha) is None
    entry = HistoryStore(settings.history_path).entries()[0]
    assert entry["youtube"]["status"] == "failed" and entry["youtube"]["video_id"] == "VID123"
    assert entry["youtube"]["url"] == "https://youtube.com/shorts/VID123"

    # Segundo intento: NO se vuelve a subir; solo se verifica el video_id guardado.
    fake2 = FakeTransport()
    result = publish_video(settings, video, transport=fake2, sleep=lambda s: None)
    assert result["status"] == "uploaded" and result["video_id"] == "VID123"
    assert result["result"].raw["reused_inflight"] is True
    assert fake2.stage_calls("init") == [] and fake2.stage_calls("upload") == []
    status_calls = fake2.stage_calls("status")
    assert len(status_calls) == 1 and parse_qs(urlparse(status_calls[0]["url"]).query)["id"] == ["VID123"]
    assert registry.get_inflight(sha) is None
    assert registry.find(sha256=sha)["video_id"] == "VID123"
    entry = HistoryStore(settings.history_path).entries()[0]
    assert entry["youtube"]["status"] == "uploaded" and entry["youtube"]["video_id"] == "VID123"


def test_failed_processing_keeps_video_id_and_does_not_resubmit(settings):
    configure(settings, yt_verify_attempts=1)
    video, _ = make_run(settings)
    fake = FakeTransport()
    fake.upload_status = "failed"
    fake.processing_status = "failed"
    with pytest.raises(PublishError) as excinfo:
        publish_video(settings, video, transport=fake, sleep=lambda s: None)
    message = str(excinfo.value)
    assert "VID123" in message and "https://youtube.com/shorts/VID123" in message and "procesamiento falló" in message
    entry = HistoryStore(settings.history_path).entries()[0]
    assert entry["youtube"]["status"] == "failed" and entry["youtube"]["state"] == "failed"
    assert entry["youtube"]["video_id"] == "VID123" and entry["youtube"]["url"] == "https://youtube.com/shorts/VID123"
    sha = sha256_file(video)
    assert PublishedRegistry(settings.state_dir).get_inflight(sha)["video_id"] == "VID123"
    assert PublishedRegistry(settings.state_dir).find(sha256=sha) is None
    # Un reintento tampoco vuelve a subir: vuelve a verificar y falla de nuevo.
    fake2 = FakeTransport()
    fake2.upload_status = "failed"
    fake2.processing_status = "failed"
    with pytest.raises(PublishError):
        publish_video(settings, video, transport=fake2, sleep=lambda s: None)
    assert fake2.stage_calls("init") == [] and fake2.stage_calls("upload") == []


# --------------------------------------------------------------------------- #
# Verificación, programación y modos de fallo de videos.list
# --------------------------------------------------------------------------- #
def test_verification_polls_processing_until_private_and_reports_publish_at(settings):
    configure(settings, yt_verify_attempts=4, yt_verify_interval=0.7)
    video, _ = make_run(settings)
    fake = FakeTransport()
    fake.privacy = "private"
    fake.publish_at = "2026-12-20T15:00:00Z"
    fake.queue(
        "status",
        jresp(200, {"items": [status_resource("VID123", privacy="private", upload="uploaded", processing="processing")]}),
        jresp(200, {"items": [status_resource("VID123", privacy="private", upload="processed", processing="succeeded", publish_at="2026-12-20T15:00:00Z")]}),
    )
    sleeps: list[float] = []
    result = publish_video(
        settings, video, visibility="public", publish_at="2026-12-20T09:00:00-06:00",
        transport=fake, sleep=sleeps.append, now=lambda: NOW,
    )
    assert result["state"] == "private" and result["visibility"] == "private"
    assert result["publish_at"] == "2026-12-20T15:00:00Z"
    assert result["verification"]["poll_attempts"] == 2
    assert sleeps == [0.7]
    init_body = json.loads(fake.stage_calls("init")[0]["data"].decode("utf-8"))
    assert init_body["status"] == {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "publishAt": "2026-12-20T15:00:00Z"}
    assert len(fake.stage_calls("status")) == 2
    entry = HistoryStore(settings.history_path).entries()[0]
    assert entry["youtube"]["state"] == "private"
    assert entry["youtube"]["publish_at"] == "2026-12-20T15:00:00Z"
    assert entry["youtube"]["verification"]["poll_attempts"] == 2


def test_verification_processing_timeout_still_records_uploaded_processing(settings):
    configure(settings, yt_verify_attempts=2, yt_verify_interval=0.0)
    video, _ = make_run(settings)
    fake = FakeTransport()
    fake.queue(
        "status",
        jresp(200, {"items": [status_resource("VID123", privacy="unlisted", upload="uploaded", processing="processing")]}),
        jresp(200, {"items": [status_resource("VID123", privacy="unlisted", upload="uploaded", processing="processing")]}),
    )
    result = publish_video(settings, video, visibility="unlisted", transport=fake, sleep=lambda s: None)
    assert result["status"] == "uploaded" and result["state"] == "processing"
    assert result["visibility"] == "unlisted"
    assert result["verification"]["poll_attempts"] == 2
    assert result["url"] == "https://youtube.com/shorts/VID123"


def test_videos_list_falls_back_without_processing_details_when_rejected(settings):
    configure(settings, yt_verify_attempts=1)
    video, _ = make_run(settings)
    fake = FakeTransport()
    fake.queue("status", google_error(403, "forbidden", "processingDetails no permitido"))
    result = publish_video(settings, video, transport=fake, sleep=lambda s: None)
    assert result["status"] == "uploaded" and result["state"] == "published"
    parts = [q["part"][0] for q in fake.status_queries]
    assert parts == ["status,snippet,processingDetails", "status,snippet"]
    assert len(fake.stage_calls("status")) == 2


def test_verify_with_default_interval_uses_verification_sleep(settings):
    """La espera entre consultas de videos.list usa yt_verify_interval, no el backoff de errores."""
    configure(settings, yt_verify_attempts=2, yt_verify_interval=1.25)
    video, _ = make_run(settings)
    fake = FakeTransport()
    fake.queue(
        "status",
        jresp(200, {"items": [status_resource("VID123", upload="uploaded", processing="processing")]}),
        jresp(200, {"items": [status_resource("VID123", upload="processed", processing="succeeded")]}),
    )
    sleeps: list[float] = []
    result = publish_video(settings, video, transport=fake, sleep=sleeps.append)
    assert result["state"] == "published"
    assert sleeps == [1.25]


def test_publish_only_unknown_video_derives_metadata(settings, tmp_path):
    """Un MP4 suelto sin guion.json ni manifest.json se puede publicar con metadatos derivados del nombre."""
    configure(settings)
    loose = Path(settings.output_dir) / "suelto" / "2026-12-19_mi-video-suelto.mp4"
    loose.parent.mkdir(parents=True, exist_ok=True)
    loose.write_bytes(b"mp4-suelto" * 100)
    fake = FakeTransport()
    result = publish_video(settings, loose, transport=fake, sleep=lambda s: None)
    assert result["status"] == "uploaded"
    body = json.loads(fake.stage_calls("init")[0]["data"].decode("utf-8"))
    assert body["snippet"]["title"] == "Mi Video Suelto #Shorts"
    assert body["snippet"]["categoryId"] == "24"
    entry = result["entry"]
    assert entry["mode"] == "publish-only" and entry["title"] == "Mi Video Suelto"


def test_nonexistent_video_raises_clear_error(settings):
    configure(settings)
    with pytest.raises(PublishError, match="No existe el video"):
        publish_video(settings, Path(settings.output_dir) / "no-existe.mp4", transport=FakeTransport(), sleep=lambda s: None)


def test_retry_policy_backoff_is_exponential_and_capped():
    policy = yt_module.RetryPolicy(max_attempts=6, base_delay=2.0, max_delay=10.0)
    assert [policy.delay_for(n) for n in (1, 2, 3, 4, 5)] == [2.0, 4.0, 8.0, 10.0, 10.0]
    assert policy.delay_for(0) == 2.0


def test_transport_secret_not_logged_on_network_error(settings, caplog):
    configure(settings, yt_retries=1)
    video, _ = make_run(settings)
    fake = FakeTransport()
    fake.queue("init", NetworkError("timeout de prueba"))
    with caplog.at_level("WARNING"):
        with pytest.raises(PublishError, match="error de red"):
            publish_video(settings, video, transport=fake, sleep=lambda s: None)
    assert all("refresh-token-de-prueba" not in r.getMessage() and "client-secret-de-prueba" not in r.getMessage() for r in caplog.records)
