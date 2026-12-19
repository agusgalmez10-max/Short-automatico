"""Música de fondo generada por código con síntesis sencilla. Licencia CC0-1.0 (sin terceros)."""
from __future__ import annotations

import hashlib
import math
import wave
from pathlib import Path
from typing import Any

import numpy as np

SAMPLE_RATE = 48000
BPM = 92
LICENSE_ID = "CC0-1.0"
LICENSE_URL = "https://creativecommons.org/publicdomain/zero/1.0/"
LICENSE_TEXT = (
    "Música instrumental generada por código con osciladores senoidales y ruido (shorts/music.py). "
    "No contiene samples, grabaciones ni melodías de terceros. Se publica bajo CC0 1.0 Universal "
    "(dominio público): se puede usar, copiar y distribuir sin atribución."
)

# Progresión genérica de acordes: Am - F - C - G (no es una melodía reconocible).
PROGRESSION: list[tuple[float, tuple[float, float, float]]] = [
    (110.00, (220.00, 261.63, 329.63)),   # Am
    (87.31, (174.61, 220.00, 261.63)),    # F
    (130.81, (261.63, 329.63, 392.00)),   # C
    (98.00, (196.00, 246.94, 293.66)),    # G
]


def seed_from_text(text: str) -> int:
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:4], "big")


def _add(buffer: np.ndarray, start: int, signal: np.ndarray) -> None:
    if start >= len(buffer) or len(signal) == 0:
        return
    if start < 0:
        signal = signal[-start:]
        start = 0
    end = min(len(buffer), start + len(signal))
    if end > start:
        buffer[start:end] += signal[: end - start]


def _to_stereo(mono: np.ndarray, pan: float) -> tuple[np.ndarray, np.ndarray]:
    """pan en [-1, 1]; devuelve ganancias constantes para izquierda y derecha."""
    angle = (max(-1.0, min(1.0, pan)) + 1.0) * math.pi / 4.0
    return mono * math.cos(angle), mono * math.sin(angle)


def generate_music(
    duration: float,
    out_wav: Path | str,
    *,
    seed: int | str = 0,
    bpm: int = BPM,
    sample_rate: int = SAMPLE_RATE,
) -> dict[str, Any]:
    """Genera una pista estéreo WAV de `duration` segundos y devuelve sus metadatos de licencia."""
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if duration <= 0:
        raise ValueError("La duración de la música debe ser positiva.")
    numeric_seed = seed_from_text(seed) if isinstance(seed, str) else int(seed)
    rng = np.random.default_rng(numeric_seed)

    n = int(math.ceil(duration * sample_rate))
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)
    arp_left = np.zeros(n, dtype=np.float64)
    arp_right = np.zeros(n, dtype=np.float64)

    beat = 60.0 / bpm
    bar = 4.0 * beat

    def t_axis(length: int) -> np.ndarray:
        return np.arange(length, dtype=np.float64) / sample_rate

    bars = int(math.ceil(duration / bar)) + 1
    for b in range(bars):
        bass_freq, chord = PROGRESSION[b % len(PROGRESSION)]
        bar_start = b * bar

        # --- Pad: acorde suave con ataque y liberación lentos ---
        pad_len = int((bar + 0.9) * sample_rate)
        t = t_axis(pad_len)
        env = np.minimum(1.0, t / 0.55) * np.minimum(1.0, np.maximum(0.0, (pad_len / sample_rate - t) / 0.9))
        env = np.clip(env, 0.0, 1.0)
        for k, freq in enumerate(chord):
            detune = 1.0 + (0.0025 if k % 2 == 0 else -0.0020)
            tone = (
                np.sin(2 * np.pi * freq * t)
                + 0.32 * np.sin(2 * np.pi * freq * detune * t + 0.7)
                + 0.10 * np.sin(2 * np.pi * freq * 2.0 * t)
            )
            tone *= env * 0.060
            gl, gr = _to_stereo(tone, pan=(-0.45 + 0.45 * k))
            start = int(round((bar_start + (0.0 if k else 0.01)) * sample_rate))
            _add(left, start, gl)
            _add(right, start, gr)

        # --- Bajo: una nota por tiempo, senoidal con leve segundo armónico ---
        for q in range(4):
            b_len = int(beat * 0.95 * sample_rate)
            tb = t_axis(b_len)
            envb = np.minimum(1.0, tb / 0.02) * np.exp(-tb * 2.6)
            tone = (np.sin(2 * np.pi * bass_freq * tb) + 0.22 * np.sin(2 * np.pi * bass_freq * 2 * tb)) * envb * 0.15
            start = int(round((bar_start + q * beat) * sample_rate))
            _add(left, start, tone)
            _add(right, start, tone)

        # --- Arpegio tipo campana, corcheas ---
        pattern = [0, 1, 2, 1, 0, 2, 1, 2]
        for e in range(8):
            note = chord[pattern[e]] * 2.0
            a_len = int(0.70 * sample_rate)
            ta = t_axis(a_len)
            enva = np.minimum(1.0, ta / 0.008) * np.exp(-ta * 5.2)
            tone = (
                np.sin(2 * np.pi * note * ta)
                + 0.28 * np.sin(2 * np.pi * note * 2.0 * ta)
                + 0.10 * np.sin(2 * np.pi * note * 3.0 * ta)
            ) * enva * 0.075
            pan = -0.35 if e % 2 == 0 else 0.35
            gl, gr = _to_stereo(tone, pan)
            start = int(round((bar_start + e * (beat / 2.0)) * sample_rate))
            _add(arp_left, start, gl)
            _add(arp_right, start, gr)

        # --- Percusión muy suave: bombo en tiempos 1 y 3, sonajero a contratiempo ---
        for q in (0, 2):
            k_len = int(0.22 * sample_rate)
            tk = t_axis(k_len)
            freq_sweep = 46.0 + 70.0 * np.exp(-tk * 26.0)
            phase = 2 * np.pi * np.cumsum(freq_sweep) / sample_rate
            envk = np.exp(-tk * 15.0)
            tone = np.sin(phase) * envk * 0.16
            start = int(round((bar_start + q * beat) * sample_rate))
            _add(left, start, tone)
            _add(right, start, tone)
        for e in range(8):
            if e % 2 == 0:
                continue
            s_len = int(0.07 * sample_rate)
            ts = t_axis(s_len)
            noise = rng.standard_normal(s_len)
            noise = np.diff(noise, prepend=0.0)  # brillo sencillo (paso alto)
            envs = np.exp(-ts * 60.0)
            tone = noise * envs * 0.014
            start = int(round((bar_start + e * (beat / 2.0)) * sample_rate))
            _add(left, start, tone)
            _add(right, start, tone * 0.9)

    # Eco espacial para el arpegio (dos repeticiones atenuadas).
    for delay_s, gain, swap in ((0.29, 0.28, True), (0.58, 0.12, False)):
        shift = int(round(delay_s * sample_rate))
        if swap:
            _add(left, shift, arp_right[:-shift] * gain)
            _add(right, shift, arp_left[:-shift] * gain)
        else:
            _add(left, shift, arp_left[:-shift] * gain)
            _add(right, shift, arp_right[:-shift] * gain)
    left += arp_left
    right += arp_right

    # Fundidos y normalización suave.
    fade_in = min(n, int(0.35 * sample_rate))
    fade_out = min(n, int(1.4 * sample_rate))
    if fade_in > 0:
        left[:fade_in] *= np.linspace(0.0, 1.0, fade_in)
        right[:fade_in] *= np.linspace(0.0, 1.0, fade_in)
    if fade_out > 0:
        left[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)
        right[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)
    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-9)
    scale = 0.85 / peak
    stereo = np.stack([np.tanh(left * scale * 1.1), np.tanh(right * scale * 1.1)], axis=1)
    stereo = np.clip(stereo, -1.0, 1.0)
    pcm = (stereo * 32767.0).astype("<i2")

    with wave.open(str(out_wav), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm.tobytes())

    return {
        "title": "Fondo cósmico sintetizado",
        "license": LICENSE_ID,
        "license_url": LICENSE_URL,
        "license_text": LICENSE_TEXT,
        "attribution_required": False,
        "source": "Generada por código con NumPy (shorts/music.py); sin samples ni melodías de terceros.",
        "bpm": bpm,
        "sample_rate": sample_rate,
        "channels": 2,
        "duration_seconds": round(n / sample_rate, 3),
        "seed": numeric_seed,
        "generator": "shorts.music",
    }


def write_music_license(meta: dict[str, Any], path: Path | str) -> Path:
    import json

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


__all__ = ["generate_music", "write_music_license", "seed_from_text", "LICENSE_ID", "LICENSE_URL", "LICENSE_TEXT"]
