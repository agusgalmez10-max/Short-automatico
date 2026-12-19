"""Mezcla de audio: pista de voz según la línea de tiempo + música de fondo con atenuación."""
from __future__ import annotations

import logging
import wave
from pathlib import Path
from typing import Any

import numpy as np

from .utils import retry_call, run_command


def build_voice_track(timeline: Any, out_wav: Path | str) -> Path:
    """Coloca cada WAV de voz en su instante real de inicio y rellena con silencio."""
    out = Path(out_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    rate = None
    channels = None
    sampwidth = None
    pieces: list[tuple[int, bytes]] = []
    for scene in timeline.scenes:
        with wave.open(str(scene.audio_path), "rb") as wav:
            if rate is None:
                rate, channels, sampwidth = wav.getframerate(), wav.getnchannels(), wav.getsampwidth()
                if sampwidth != 2:
                    raise ValueError("Se esperaba audio WAV de 16 bits de Piper TTS.")
            elif (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (rate, channels, sampwidth):
                raise ValueError("Todos los WAV de escena deben tener el mismo formato.")
            frames = wav.readframes(wav.getnframes())
        start_index = int(round(scene.audio_start * rate))
        pieces.append((start_index, frames))
    if rate is None or channels is None:
        raise ValueError("No hay audio de voz para montar la pista.")
    if channels != 1:
        raise ValueError("Se esperaba voz mono de Piper TTS.")
    total = int(round(timeline.total_duration * rate))
    buffer = np.zeros(total, dtype=np.int16)
    for start_index, frames in pieces:
        data = np.frombuffer(frames, dtype="<i2")
        end = min(total, start_index + len(data))
        if end > start_index:
            buffer[start_index:end] = data[: end - start_index]
    with wave.open(str(out), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(buffer.tobytes())
    return out


def mix_audio(
    settings: Any,
    voice_wav: Path | str,
    music_wav: Path | str,
    out_wav: Path | str,
    total_duration: float,
    *,
    logger: logging.Logger | None = None,
) -> Path:
    """Mezcla voz y música con FFmpeg. La música va baja y se atenúa cuando hay voz."""
    ffmpeg = settings.require_ffmpeg()
    out = Path(out_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    volume = max(0.0, min(0.5, float(settings.music_volume)))
    total = max(0.1, float(total_duration))
    fade_out_start = max(0.0, total - 1.4)
    voice_chain = "[0:a]aresample=48000,pan=stereo|c0=c0|c1=c0"
    music_chain = (
        f"[1:a]aresample=48000,volume={volume:.3f},"
        f"afade=t=in:st=0:d=0.6,afade=t=out:st={fade_out_start:.3f}:d=1.3[m]"
    )
    with_ducking = (
        f"{voice_chain},asplit=2[v1][v2];{music_chain};"
        "[m][v1]sidechaincompress=threshold=0.025:ratio=6:attack=20:release=300[md];"
        "[v2][md]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]"
    )
    plain = (
        f"{voice_chain}[v];{music_chain};"
        "[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]"
    )

    def attempt(filter_complex: str) -> None:
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(voice_wav), "-i", str(music_wav),
            "-filter_complex", filter_complex,
            "-map", "[a]", "-t", f"{total:.3f}", "-ar", "48000", "-ac", "2",
            "-c:a", "pcm_s16le", str(out),
        ]
        run_command(cmd, logger=logger)

    try:
        retry_call(
            lambda: attempt(with_ducking), attempts=max(1, int(settings.retries)), delay=settings.retry_delay,
            label="Mezcla de audio (con atenuación)", logger=logger,
        )
    except Exception as exc:
        if logger:
            logger.warning("La mezcla con atenuación falló (%s). Pruebo mezcla simple.", exc)
        retry_call(
            lambda: attempt(plain), attempts=max(1, int(settings.retries)), delay=settings.retry_delay,
            label="Mezcla de audio (simple)", logger=logger,
        )
    if not out.is_file() or out.stat().st_size < 1000:
        raise RuntimeError("FFmpeg no generó el audio mezclado.")
    return out
