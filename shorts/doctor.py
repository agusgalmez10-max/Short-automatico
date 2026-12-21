"""Diagnóstico del entorno: comprueba binarios, paquetes, fuentes, voz y carpetas con mensajes claros."""
from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Settings
from .topics import load_bank
from .utils import ShortsError


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    required: bool = True


def _module_installed(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _version_of(dist: str) -> str:
    try:
        return importlib.metadata.version(dist)
    except importlib.metadata.PackageNotFoundError:
        return "?"


def run_doctor(settings: Settings) -> list[Check]:
    checks: list[Check] = []

    # Python y arquitectura.
    py_ok = sys.version_info >= (3, 10)
    checks.append(Check("Python", py_ok, f"{platform.python_version()} en {platform.machine()} ({sys.executable})"))

    # FFmpeg.
    ffmpeg = settings.ffmpeg
    if ffmpeg and Path(ffmpeg).is_file() and os.access(ffmpeg, os.X_OK):
        try:
            proc = subprocess.run([ffmpeg, "-hide_banner", "-version"], capture_output=True, text=True, timeout=20)
            first = (proc.stdout or "").splitlines()[0] if proc.stdout else "sin versión"
            enc = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=20)
            enc_text = (enc.stdout or "") + (enc.stderr or "")
            missing = [e for e in ("libx264", "aac") if e not in enc_text]
            if missing:
                checks.append(Check("FFmpeg", False, f"{first}; faltan codificadores: {', '.join(missing)}. Instala ffmpeg completo con libx264 y AAC."))
            else:
                checks.append(Check("FFmpeg", True, f"{first} (libx264 y AAC disponibles) en {ffmpeg}"))
        except Exception as exc:
            checks.append(Check("FFmpeg", False, f"No se pudo ejecutar {ffmpeg}: {exc}"))
    else:
        checks.append(Check("FFmpeg", False, "No encontrado. Ejecuta 'bash scripts/setup.sh' o instala ffmpeg con apt."))

    # ffprobe.
    ffprobe = settings.ffprobe
    if ffprobe and Path(ffprobe).is_file() and os.access(ffprobe, os.X_OK):
        try:
            proc = subprocess.run([ffprobe, "-hide_banner", "-version"], capture_output=True, text=True, timeout=20)
            first = (proc.stdout or "").splitlines()[0] if proc.stdout else "sin versión"
            checks.append(Check("ffprobe", True, f"{first} en {ffprobe}"))
        except Exception as exc:
            checks.append(Check("ffprobe", False, f"No se pudo ejecutar {ffprobe}: {exc}"))
    else:
        checks.append(Check("ffprobe", False, "No encontrado. Ejecuta 'bash scripts/setup.sh' o instala ffmpeg con apt."))

    # Paquetes Python.
    for module, dist, required in (("PIL", "pillow", True), ("numpy", "numpy", True), ("piper", "piper-tts", True), ("pytest", "pytest", False)):
        installed = _module_installed(module)
        if installed:
            checks.append(Check(f"Paquete {dist}", True, f"versión {_version_of(dist)}"))
        else:
            checks.append(Check(f"Paquete {dist}", False, f"no instalado (pip install -r requirements.txt)", required=required))

    # Fuentes.
    missing_fonts = [f for f in ("Bangers-Regular.ttf", "Lato-Black.ttf", "Lato-Bold.ttf", "Lato-Regular.ttf") if not (Path(settings.fonts_dir) / f).is_file()]
    if missing_fonts:
        checks.append(Check("Fuentes OFL", False, "Faltan en assets/fonts: " + ", ".join(missing_fonts) + ". Ejecuta 'bash scripts/setup.sh'."))
    else:
        checks.append(Check("Fuentes OFL", True, f"Bangers y Lato presentes en {settings.fonts_dir}"))

    # Voz Piper.
    model = Path(settings.piper_model)
    config = Path(str(model) + ".json")
    if not model.is_file() or not config.is_file():
        checks.append(Check("Voz Piper", False, f"Falta el modelo '{model}' o su '.json'. Ejecuta 'bash scripts/setup.sh'."))
    elif not _module_installed("piper"):
        checks.append(Check("Voz Piper", False, "El modelo existe, pero el paquete piper-tts no está instalado."))
    else:
        try:
            proc = subprocess.run([sys.executable, "-m", "piper", "--version"], capture_output=True, text=True, timeout=30)
            if proc.returncode == 0:
                checks.append(Check("Voz Piper", True, f"{settings.piper_voice} ({model.stat().st_size / 1_048_576:.1f} MB), {(proc.stdout or proc.stderr).strip()}"))
            else:
                checks.append(Check("Voz Piper", False, f"'python -m piper --version' falló: {(proc.stderr or proc.stdout).strip()[:200]}"))
        except Exception as exc:
            checks.append(Check("Voz Piper", False, f"No se pudo ejecutar Piper: {exc}"))

    # Banco de temas.
    try:
        bank = load_bank(settings.topics_path)
        checks.append(Check("Banco de temas", True, f"{len(bank)} temas en {settings.topics_path}"))
    except Exception as exc:
        checks.append(Check("Banco de temas", False, str(exc)))

    # Carpetas de escritura.
    dirs_ok = True
    detail_parts = []
    for label, folder in (("output", settings.output_dir), ("state", settings.state_dir), ("logs", settings.logs_dir)):
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
            probe = Path(folder) / ".escritura_ok"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            detail_parts.append(f"{label}=OK")
        except Exception as exc:
            dirs_ok = False
            detail_parts.append(f"{label}=ERROR ({exc})")
    checks.append(Check("Carpetas de escritura", dirs_ok, "; ".join(detail_parts)))

    # Extras opcionales.
    if str(getattr(settings, "pixverse_api_key", "") or "").strip():
        checks.append(Check(
            "Clips animados IA (PixVerse)", True,
            f"clave presente; modelo {settings.ai_video_model}, {settings.ai_video_quality}, {settings.ai_video_duration} s",
            required=False,
        ))
    else:
        checks.append(Check(
            "Clips animados IA (PixVerse)", True,
            "sin PIXVERSE_API_KEY: se usan las imágenes 3D de assets/nico (sin animación)",
            required=False,
        ))
    if settings.llm_configured:
        checks.append(Check("LLM gratuito opcional", True, f"configurado: {settings.llm_model} en {settings.llm_base_url}", required=False))
    else:
        checks.append(Check("LLM gratuito opcional", True, "no configurado; se usarán las plantillas locales (no requiere clave)", required=False))
    # Publicación en YouTube (FASE 2): las credenciales son opcionales para generar videos.
    try:
        from .publish.metadata import ALLOWED_VISIBILITIES, normalize_publish_at

        missing = settings.missing_youtube_credentials()
        if missing:
            checks.append(Check(
                "Publicación YouTube", False,
                "sin credenciales (faltan: " + ", ".join(missing) + "). Define GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET y YOUTUBE_REFRESH_TOKEN en .env o en los secrets de GitHub Actions para poder publicar.",
                required=False,
            ))
        elif settings.yt_visibility not in ALLOWED_VISIBILITIES:
            checks.append(Check("Publicación YouTube", False, f"SHORTS_YT_VISIBILITY inválida: '{settings.yt_visibility}'. Usa public, private o unlisted.", required=False))
        else:
            schedule = ""
            if settings.yt_publish_at:
                try:
                    when = normalize_publish_at(settings.yt_publish_at)
                    schedule = f"; publicación programada para {when} (se sube como private)"
                except ShortsError as exc:
                    checks.append(Check("Publicación YouTube", False, f"SHORTS_YT_PUBLISH_AT inválido: {exc}", required=False))
                    schedule = None
            if schedule is not None:
                checks.append(Check(
                    "Publicación YouTube", True,
                    f"credenciales presentes (se ocultan); visibilidad={settings.yt_visibility}{schedule}",
                    required=False,
                ))
    except Exception as exc:  # pragma: no cover - diagnóstico defensivo
        checks.append(Check("Publicación YouTube", False, f"no se pudo comprobar la configuración: {exc}", required=False))

    # Aviso de entorno gestionado (PEP 668) solo si falta algo por instalar.
    if any((not c.ok and c.required and c.name.startswith("Paquete")) for c in checks):
        checks.append(Check("Nota de instalación", False, "En Ubuntu 24.04 usa un entorno virtual: python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt", required=False))
    return checks


def format_doctor(checks: list[Check]) -> str:
    lines: list[str] = []
    for check in checks:
        if check.ok:
            tag = "[OK]   "
        elif check.required:
            tag = "[FALLA]"
        else:
            tag = "[AVISO]"
        lines.append(f"{tag} {check.name}: {check.detail}")
    failed = [c for c in checks if not c.ok and c.required]
    lines.append("")
    if failed:
        lines.append(f"Resultado: {len(failed)} comprobación(es) obligatoria(s) fallaron. Revisa los mensajes [FALLA].")
    else:
        lines.append("Resultado: todo listo para generar videos.")
        if any(c.name == "Publicación YouTube" and not c.ok for c in checks):
            lines.append("Nota: generar videos funciona; para publicar en YouTube añade las credenciales OAuth (ver README, sección de publicación).")
    return "\n".join(lines)


__all__ = ["run_doctor", "format_doctor", "Check"]
