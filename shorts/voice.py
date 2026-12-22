"""Narración: voz neural Edge (más humana, en línea) con respaldo Piper (local). Si todo falla, falla de verdad."""
from __future__ import annotations

import importlib.util
import logging
import subprocess
import sys
import wave
from pathlib import Path


class TTSUnavailableError(RuntimeError):
    """La síntesis de voz no está disponible o falló. Nunca se simula audio."""


def wav_duration(path: Path | str) -> float:
    """Duración real de un WAV leyendo su encabezado."""
    path = Path(path)
    try:
        with wave.open(str(path), "rb") as wav:
            frames = wav.getnframes()
            rate = wav.getframerate()
            if rate <= 0 or frames <= 0:
                return 0.0
            return frames / float(rate)
    except (wave.Error, OSError, EOFError):
        return 0.0


def wav_params(path: Path | str) -> tuple[int, int, int]:
    """Devuelve (frecuencia, canales, ancho de muestra en bytes) de un WAV."""
    with wave.open(str(path), "rb") as wav:
        return wav.getframerate(), wav.getnchannels(), wav.getsampwidth()


class PiperVoice:
    """Envoltorio delgado sobre `python -m piper` con una voz Piper fija en es-419 (la de Nico: es_MX-ald-medium)."""

    engine = "piper-tts"

    def __init__(self, model_path: Path | str, *, python_executable: str | None = None) -> None:
        self.model_path = Path(model_path)
        self.python = python_executable or sys.executable

    @property
    def voice_name(self) -> str:
        return self.model_path.stem

    @property
    def config_path(self) -> Path:
        return Path(str(self.model_path) + ".json")

    def check_available(self) -> None:
        """Comprueba modelo, configuración y módulo Piper. Lanza TTSUnavailableError con causa clara."""
        if not self.model_path.is_file():
            raise TTSUnavailableError(
                f"No se encontró el modelo de voz Piper en '{self.model_path}'. "
                "Ejecuta 'bash scripts/setup.sh' para descargarlo (o define SHORTS_PIPER_MODEL)."
            )
        if not self.config_path.is_file():
            raise TTSUnavailableError(
                f"Falta la configuración del modelo de voz: '{self.config_path}'. "
                "Vuelve a ejecutar 'bash scripts/setup.sh'."
            )
        try:
            proc = subprocess.run(
                [self.python, "-m", "piper", "--version"],
                capture_output=True, text=True, timeout=30, check=False,
            )
        except FileNotFoundError as exc:
            raise TTSUnavailableError(
                f"No se pudo ejecutar Python ('{self.python}') para Piper TTS: {exc}"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise TTSUnavailableError("Piper TTS no respondió al comprobar la versión.") from exc
        if proc.returncode != 0:
            raise TTSUnavailableError(
                "Piper TTS no está instalado o no funciona. Instálalo con 'pip install -r requirements.txt'. "
                f"Detalle: {(proc.stderr or proc.stdout).strip()[:400]}"
            )

    def synthesize(self, text: str, output_wav: Path | str, length_scale: float = 1.0) -> float:
        """Sintetiza texto a WAV. Devuelve la duración real en segundos o lanza TTSUnavailableError."""
        output = Path(output_wav)
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists():
            output.unlink()
        clean = " ".join(str(text).split())
        if not clean:
            raise TTSUnavailableError("No hay texto para narrar en esta escena.")
        self.check_available()
        cmd = [
            self.python, "-m", "piper",
            "-m", str(self.model_path),
            "-f", str(output),
            "--length-scale", f"{max(0.6, min(1.6, float(length_scale))):.3f}",
            "--", clean,
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
        except subprocess.TimeoutExpired as exc:
            raise TTSUnavailableError("Piper TTS superó el tiempo límite de 180 s al sintetizar una escena.") from exc
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[-500:]
            raise TTSUnavailableError(f"Piper TTS falló al sintetizar la voz (código {proc.returncode}): {detail}")
        if not output.is_file():
            raise TTSUnavailableError("Piper TTS terminó sin crear el archivo de audio.")
        duration = wav_duration(output)
        if duration < 0.25 or output.stat().st_size < 2000:
            raise TTSUnavailableError(
                f"Piper TTS generó un audio inválido o vacío ({duration:.2f} s) para: '{clean[:60]}...'"
            )
        return duration

    def describe(self) -> dict[str, object]:
        return {
            "engine": self.engine,
            "model": str(self.model_path),
            "voice": self.voice_name,
            "language": "es-MX (es-419)",
            "license": f"Piper TTS (GPL-3.0-or-later); modelo {self.voice_name} (voz fija; ver MODEL_CARD en models/piper)",
        }


class EdgeVoice:
    """Voz neural de Microsoft Edge (edge-tts): voz humana de narrador en es-419, sin clave ni costo.

    Genera un MP3 y lo convierte a WAV mono con FFmpeg. El parámetro `length_scale` se traduce
    a la velocidad `--rate` (mayor que 1 = más lento, igual que en Piper).
    """

    engine = "edge-tts"

    def __init__(self, voice_name: str = "es-AR-TomasNeural", *, ffmpeg: str | None = None, python_executable: str | None = None) -> None:
        self.voice = voice_name
        self.ffmpeg = ffmpeg
        self.python = python_executable or sys.executable

    @property
    def voice_name(self) -> str:
        return self.voice

    def check_available(self) -> None:
        if importlib.util.find_spec("edge_tts") is None:
            raise TTSUnavailableError("edge-tts no está instalado (pip install -r requirements.txt).")
        if not self.ffmpeg:
            raise TTSUnavailableError("Falta FFmpeg para convertir el audio de la voz Edge.")

    def _rate(self, length_scale: float) -> str:
        scale = max(0.6, min(1.6, float(length_scale)))
        percent = round((1.0 / scale - 1.0) * 100)
        return f"{max(-45, min(50, percent)):+d}%"

    def synthesize(self, text: str, output_wav: Path | str, length_scale: float = 1.0) -> float:
        output = Path(output_wav)
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists():
            output.unlink()
        clean = " ".join(str(text).split())
        if not clean:
            raise TTSUnavailableError("No hay texto para narrar en esta escena.")
        self.check_available()
        mp3 = output.with_name(output.stem + ".edge.mp3")
        cmd = [
            self.python, "-m", "edge_tts",
            "--voice", self.voice,
            f"--rate={self._rate(length_scale)}",
            "--text", clean,
            "--write-media", str(mp3),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
        except subprocess.TimeoutExpired as exc:
            raise TTSUnavailableError("La voz Edge superó el tiempo límite de 120 s al sintetizar una escena.") from exc
        if proc.returncode != 0 or not mp3.is_file() or mp3.stat().st_size < 2000:
            detail = (proc.stderr or proc.stdout or "").strip()[-500:]
            raise TTSUnavailableError(f"La voz Edge falló al sintetizar (código {proc.returncode}): {detail}")
        conv = subprocess.run(
            [str(self.ffmpeg), "-y", "-hide_banner", "-loglevel", "error", "-i", str(mp3),
             "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(output)],
            capture_output=True, text=True, timeout=120, check=False,
        )
        try:
            mp3.unlink()
        except OSError:
            pass
        if conv.returncode != 0 or not output.is_file():
            detail = (conv.stderr or conv.stdout or "").strip()[-500:]
            raise TTSUnavailableError(f"FFmpeg no pudo convertir la voz Edge: {detail}")
        duration = wav_duration(output)
        if duration < 0.25 or output.stat().st_size < 2000:
            raise TTSUnavailableError(
                f"La voz Edge generó un audio inválido o vacío ({duration:.2f} s) para: '{clean[:60]}...'"
            )
        return duration

    def describe(self) -> dict[str, object]:
        return {
            "engine": self.engine,
            "model": "edge-tts",
            "voice": self.voice_name,
            "language": "es-419 (es-MX)",
            "license": "Voz neuronal de Microsoft Edge via edge-tts (gratuita, en línea)",
        }


class FallbackVoice:
    """Usa la voz principal (Edge) y, si una escena falla, sintetiza esa escena con el respaldo (Piper)."""

    def __init__(self, primary: "EdgeVoice", fallback: PiperVoice, *, logger: logging.Logger | None = None) -> None:
        self.primary = primary
        self.fallback = fallback
        self.log = logger or logging.getLogger("shorts.voice")

    @property
    def engine(self) -> str:
        return self.primary.engine

    @property
    def voice_name(self) -> str:
        return self.primary.voice_name

    def check_available(self) -> None:
        try:
            self.primary.check_available()
        except TTSUnavailableError:
            self.fallback.check_available()

    def synthesize(self, text: str, output_wav: Path | str, length_scale: float = 1.0) -> float:
        try:
            return self.primary.synthesize(text, output_wav, length_scale=length_scale)
        except (TTSUnavailableError, OSError) as exc:
            self.log.warning("Voz %s falló (%s); uso la voz de respaldo %s.", self.primary.voice_name, exc, self.fallback.voice_name)
            return self.fallback.synthesize(text, output_wav, length_scale=length_scale)

    def describe(self) -> dict[str, object]:
        info = dict(self.primary.describe())
        info["fallback"] = self.fallback.voice_name
        return info


def make_voice(settings, *, logger: logging.Logger | None = None):
    """Devuelve la voz configurada: Edge (por defecto) con respaldo Piper, o solo Piper si SHORTS_TTS_ENGINE=piper."""
    log = logger or logging.getLogger("shorts.voice")
    piper = PiperVoice(settings.piper_model)
    engine = str(getattr(settings, "tts_engine", "edge") or "edge").lower()
    if engine in ("edge", "neural", "auto"):
        edge = EdgeVoice(getattr(settings, "edge_voice", "es-AR-TomasNeural"), ffmpeg=settings.ffmpeg)
        try:
            edge.check_available()
            log.info("Voz neural Edge: %s (respaldo: Piper %s).", edge.voice_name, piper.voice_name)
            return FallbackVoice(edge, piper, logger=log)
        except TTSUnavailableError as exc:
            log.warning("La voz Edge no está disponible (%s); uso la voz Piper %s.", exc, piper.voice_name)
    piper.check_available()
    return piper


def describe_missing_voice(model_path: Path | str) -> str:
    return (
        f"Voz Piper no disponible en '{model_path}'. "
        "Ejecuta 'bash scripts/setup.sh' o revisa SHORTS_PIPER_MODEL en .env."
    )


__all__ = [
    "PiperVoice", "EdgeVoice", "FallbackVoice", "make_voice", "TTSUnavailableError",
    "wav_duration", "wav_params", "describe_missing_voice",
]
