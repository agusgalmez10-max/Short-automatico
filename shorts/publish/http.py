"""Transporte HTTP mínimo con urllib (sin dependencias externas) para la API de YouTube."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol


class NetworkError(RuntimeError):
    """No se pudo completar la petición HTTP (DNS, timeout, conexión cortada...)."""


@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


class Transport(Protocol):
    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        data: bytes | None = None,
        timeout: float = 60.0,
    ) -> HttpResponse: ...


class UrllibTransport:
    """Transporte real basado en urllib.request. Los errores HTTP se devuelven como HttpResponse."""

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        data: bytes | None = None,
        timeout: float = 60.0,
    ) -> HttpResponse:
        request = urllib.request.Request(
            url,
            data=data,
            headers={str(k): str(v) for k, v in (headers or {}).items()},
            method=method.upper(),
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read()
                return HttpResponse(
                    int(getattr(response, "status", response.getcode())),
                    {str(k).lower(): str(v) for k, v in response.headers.items()},
                    body,
                )
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read()
            except Exception:
                body = b""
            return HttpResponse(
                int(exc.code),
                {str(k).lower(): str(v) for k, v in (exc.headers.items() if exc.headers else [])},
                body or b"",
            )
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            raise NetworkError(f"Error de red hacia {url.split('?')[0]}: {exc}") from exc


__all__ = ["HttpResponse", "NetworkError", "Transport", "UrllibTransport"]
