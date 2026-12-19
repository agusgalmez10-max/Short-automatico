"""Contrato de publicación y errores comunes de la FASE 2."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class PublishMetadata:
    """Metadatos que se envían a la plataforma."""

    title: str
    description: str
    tags: list[str] = field(default_factory=list)
    category_id: str = "24"  # Entertainment en YouTube (historias)
    privacy_status: str = "public"
    made_for_kids: bool = False
    language: str = "es-419"
    default_audio_language: str = "es-419"
    notify_subscribers: bool = True
    publish_at: str | None = None
    is_short: bool = True  # False en videos largos: sin #Shorts y con URL normal de YouTube

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PublishResult:
    ok: bool
    platform: str = "youtube"
    status: str = "failed"  # uploaded | duplicate | failed
    video_id: str | None = None
    url: str | None = None
    title: str | None = None
    visibility: str | None = None
    publish_at: str | None = None
    sha256: str | None = None
    duplicate: bool = False
    state: str | None = None  # processing | private | unlisted | published | failed | unknown
    verification: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    attempts: int = 0
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def external_id(self) -> str | None:
        return self.video_id

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PublishError(RuntimeError):
    """Error de publicación. Puede llevar adjuntos video_id/url si la subida ya existía."""

    def __init__(self, message: str, *, video_id: str | None = None, url: str | None = None, state: str | None = None) -> None:
        super().__init__(message)
        self.video_id = video_id
        self.url = url
        self.state = state


class PublishConfigError(PublishError):
    """Faltan credenciales o la configuración de publicación no es válida."""


class PublishTransientError(PublishError):
    """Error temporal de red o del servicio (se reintenta con espera)."""

    def __init__(self, message: str, *, status: int | None = None, retryable: bool = True, **kwargs: Any) -> None:
        super().__init__(message, **kwargs)
        self.status = status
        self.retryable = retryable


class PublishingNotConfigured(PublishError):
    """Compatibilidad: publicación no habilitada."""


class Publisher(ABC):
    """Interfaz común para publicadores."""

    name: str = "base"

    @abstractmethod
    def validate(self, video_path: Path | str, metadata: PublishMetadata) -> None:
        """Comprueba video y metadatos antes de subir."""

    @abstractmethod
    def publish(self, video_path: Path | str, metadata: PublishMetadata) -> PublishResult:
        """Publica el video y devuelve el resultado."""
