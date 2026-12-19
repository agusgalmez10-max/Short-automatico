"""Utilidades comunes: errores, reintentos, JSON atómico, slug y comandos externos."""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import tempfile
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, TypeVar

T = TypeVar("T")


class ShortsError(RuntimeError):
    """Error base del sistema con mensaje claro para el usuario."""


class ToolMissingError(ShortsError):
    """Falta un binario o recurso del sistema (FFmpeg, fuentes, Piper...)."""


class ExternalCommandError(ShortsError):
    """Un comando externo terminó con código distinto de cero."""

    def __init__(self, message: str, returncode: int | None = None, stderr: str = "") -> None:
        super().__init__(message)
        self.returncode = returncode
        self.stderr = stderr


def now_iso() -> str:
    """Marca de tiempo local con zona horaria, en formato ISO 8601."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def today_str() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d")


def slugify(text: str, max_length: int = 48) -> str:
    """Convierte un texto en un slug ASCII seguro para rutas y nombres de archivo."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    if len(slug) > max_length:
        slug = slug[:max_length].rstrip("-")
    return slug or "video"


def read_json(path: Path | str, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def atomic_write_json(path: Path | str, data: Any) -> None:
    """Escribe JSON de forma atómica (archivo temporal + reemplazo)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def retry_call(
    func: Callable[[], T],
    *,
    attempts: int = 3,
    delay: float = 1.0,
    label: str = "operación",
    logger: logging.Logger | None = None,
    retry_on: Iterable[type[BaseException]] = (Exception,),
) -> T:
    """Ejecuta func con reintentos y espera creciente. Relanza el último error."""
    attempts = max(1, int(attempts))
    retry_types = tuple(retry_on)
    last_exc: BaseException | None = None
    for attempt in range(1, attempts + 1):
        try:
            return func()
        except retry_types as exc:  # type: ignore[misc]
            last_exc = exc
            if attempt >= attempts:
                break
            wait = max(0.0, delay * attempt)
            if logger:
                logger.warning(
                    "%s falló (intento %d/%d): %s. Reintento en %.1f s.",
                    label, attempt, attempts, exc, wait,
                )
            if wait:
                time.sleep(wait)
    assert last_exc is not None
    if logger:
        logger.error("%s falló definitivamente tras %d intentos: %s", label, attempts, last_exc)
    raise last_exc


def run_command(
    cmd: list[str],
    *,
    logger: logging.Logger | None = None,
    cwd: Path | str | None = None,
    timeout: float | None = None,
    log_stderr_to: Path | str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Ejecuta un comando y lanza ExternalCommandError con un mensaje legible si falla."""
    if logger:
        logger.debug("Comando: %s", " ".join(str(c) for c in cmd))
    try:
        proc = subprocess.run(
            [str(c) for c in cmd],
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ToolMissingError(
            f"No se encontró el ejecutable '{cmd[0]}'. Instálalo o configura la variable de entorno adecuada."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise ExternalCommandError(
            f"El comando '{cmd[0]}' superó el tiempo límite de {timeout} s.", stderr=str(exc)
        ) from exc
    if log_stderr_to is not None and proc.stderr:
        target = Path(log_stderr_to)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(proc.stderr, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()[-1200:]
        raise ExternalCommandError(
            f"El comando '{Path(str(cmd[0])).name}' falló con código {proc.returncode}: {tail}",
            returncode=proc.returncode,
            stderr=proc.stderr or "",
        )
    return proc


def ensure_executable(path: str | None, name: str) -> str:
    """Valida que un binario exista y sea ejecutable; devuelve su ruta."""
    if not path or not Path(path).is_file():
        raise ToolMissingError(
            f"No se encontró {name}. Ejecuta 'bash scripts/setup.sh' o instálalo con apt (ver README)."
        )
    if not os.access(path, os.X_OK):
        raise ToolMissingError(f"El archivo {path} no tiene permiso de ejecución. Ejecuta: chmod +x {path}")
    return path


def unique_directory(base: Path, stem: str) -> Path:
    """Devuelve base/stem, o base/stem-2, -3... si ya existe."""
    candidate = base / stem
    counter = 2
    while candidate.exists():
        candidate = base / f"{stem}-{counter}"
        counter += 1
    return candidate
