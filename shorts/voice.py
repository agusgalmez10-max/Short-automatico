"""Narración con Piper TTS (gratuito, open source y sin conexión). Si falla, falla de verdad."""
from __future__ import annotations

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
    """Envoltorio delgado sobre `python -m piper` con una voz Piper fija en es-419 (por defecto la de Alex: es_MX-ald-medium)."""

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


def describe_missing_voice(model_path: Path | str) -> str:
    return (
        f"Voz Piper no disponible en '{model_path}'. "
        "Ejecuta 'bash scripts/setup.sh' o revisa SHORTS_PIPER_MODEL en .env."
    )


__all__ = ["PiperVoice", "TTSUnavailableError", "wav_duration", "wav_params", "describe_missing_voice"]
