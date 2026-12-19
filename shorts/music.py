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


def _render_music_bars(
    first_bar: int, last_bar_exclusive: int, *, buffer_bars: int, bpm: int, sample_rate: int, numeric_seed: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Renderiza las barras [first_bar, last_bar_exclusive) en un búfer de `buffer_bars` barras.

    El búfer arranca en el instante de `first_bar`. Se usa por bloques para no reservar memoria
    proporcional a la duración total (un video largo pasa de los quince minutos).
    """
    beat = 60.0 / bpm
    bar = 4.0 * beat
    n = int(math.ceil(buffer_bars * bar * sample_rate)) + 16
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)
    arp_left = np.zeros(n, dtype=np.float64)
    arp_right = np.zeros(n, dtype=np.float64)

    def t_axis(length: int) -> np.ndarray:
        return np.arange(length, dtype=np.float64) / sample_rate

    for b in range(first_bar, last_bar_exclusive):
        bass_freq, chord = PROGRESSION[b % len(PROGRESSION)]
        bar_start = (b - first_bar) * bar
        rng = np.random.default_rng((numeric_seed + 7919 * b) & 0xFFFFFFFF)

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
        if shift >= n:
            continue
        if swap:
            _add(left, shift, arp_right[:-shift] * gain)
            _add(right, shift, arp_left[:-shift] * gain)
        else:
            _add(left, shift, arp_left[:-shift] * gain)
            _add(right, shift, arp_right[:-shift] * gain)
    left += arp_left
    right += arp_right
    return left, right


def generate_music(
    duration: float,
    out_wav: Path | str,
    *,
    seed: int | str = 0,
    bpm: int = BPM,
    sample_rate: int = SAMPLE_RATE,
) -> dict[str, Any]:
    """Genera una pista estéreo WAV de `duration` segundos y devuelve sus metadatos de licencia.

    Se renderiza por bloques de barras (dos pasadas): el pico global se calcula primero y
    después se escribe el WAV normalizado. Así una pista de 20 minutos usa poca memoria.
    """
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if duration <= 0:
        raise ValueError("La duración de la música debe ser positiva.")
    numeric_seed = seed_from_text(seed) if isinstance(seed, str) else int(seed)

    beat = 60.0 / bpm
    bar = 4.0 * beat
    n = int(math.ceil(duration * sample_rate))
    total_bars = int(math.ceil(duration / bar)) + 1
    # Barras previas que se vuelven a renderizar para que las colas del pad y del eco entren bien.
    lookback = max(1, int(math.ceil(max(bar + 0.9, 0.875 * bar + 1.4) / bar)))
    block_bars = 12
    blocks = [(b0, min(total_bars, b0 + block_bars)) for b0 in range(0, total_bars, block_bars)]
    fade_in = min(n, int(0.35 * sample_rate))
    fade_out = min(n, int(1.4 * sample_rate))

    def fade_gain(start: int, length: int) -> np.ndarray:
        idx = np.arange(start, start + length, dtype=np.float64)
        gain = np.ones(length, dtype=np.float64)
        mask_in = idx < fade_in
        if mask_in.any() and fade_in > 1:
            gain[mask_in] *= idx[mask_in] / (fade_in - 1)
        mask_out = idx >= n - fade_out
        if mask_out.any() and fade_out > 1:
            gain[mask_out] *= 1.0 - (idx[mask_out] - (n - fade_out)) / (fade_out - 1)
        return np.clip(gain, 0.0, 1.0)

    def render_block(b0: int, b1: int) -> tuple[np.ndarray, np.ndarray]:
        rb0 = max(0, b0 - lookback)
        first_sample = int(round(rb0 * bar * sample_rate))
        out_start = int(round(b0 * bar * sample_rate))
        out_end = min(n, int(round(b1 * bar * sample_rate)))
        if out_end <= out_start:
            return np.zeros(0), np.zeros(0)
        left, right = _render_music_bars(
            rb0, b1, buffer_bars=b1 - rb0, bpm=bpm, sample_rate=sample_rate, numeric_seed=numeric_seed,
        )
        offset = out_start - first_sample
        length = out_end - out_start
        gain = fade_gain(out_start, length)
        return left[offset : offset + length] * gain, right[offset : offset + length] * gain

    # Pasada 1: pico global.
    peak = 0.0
    for b0, b1 in blocks:
        seg_l, seg_r = render_block(b0, b1)
        if len(seg_l):
            peak = max(peak, float(np.max(np.abs(seg_l))), float(np.max(np.abs(seg_r))))
    scale = 0.85 / max(peak, 1e-9)

    # Pasada 2: normalización suave y escritura del WAV por bloques.
    written = 0
    with wave.open(str(out_wav), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        for b0, b1 in blocks:
            seg_l, seg_r = render_block(b0, b1)
            if not len(seg_l):
                continue
            stereo = np.stack([np.tanh(seg_l * scale * 1.1), np.tanh(seg_r * scale * 1.1)], axis=1)
            stereo = np.clip(stereo, -1.0, 1.0)
            pcm = (stereo * 32767.0).astype("<i2")
            wav.writeframes(pcm.tobytes())
            written += len(pcm)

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
        "duration_seconds": round(written / sample_rate, 3),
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
