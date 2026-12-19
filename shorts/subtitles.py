"""Subtítulos: frases cortas sincronizadas con la duración real del audio de cada escena."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

_SENTENCE_END = ".!?…"
_SOFT_BREAK = ",;:"


@dataclass
class Cue:
    index: int
    start: float
    end: float
    text: str
    scene_index: int

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "start": round(self.start, 3),
            "end": round(self.end, 3),
            "text": self.text,
            "scene_index": self.scene_index,
        }


def split_caption_chunks(text: str, max_chars: int = 26, max_words: int = 4) -> list[str]:
    """Parte un texto en frases cortas legibles en móvil (máx. max_words y max_chars)."""
    words = " ".join(str(text).split()).split()
    chunks: list[str] = []
    current: list[str] = []

    def flush() -> None:
        nonlocal current
        if current:
            chunks.append(" ".join(current))
            current = []

    for word in words:
        candidate = " ".join(current + [word])
        if current and (len(candidate) > max_chars or len(current) >= max_words):
            flush()
        current.append(word)
        last_char = word[-1]
        if last_char in _SENTENCE_END:
            flush()
        elif last_char in _SOFT_BREAK and len(" ".join(current)) >= 16:
            flush()
    flush()
    return chunks


def _weight(text: str) -> float:
    # Peso aproximado de pronunciación: caracteres más una pausa breve por palabra.
    return float(sum(len(w) + 2 for w in text.split()))


def build_cues(scenes: Iterable[Any], *, max_chars: int = 26, max_words: int = 4) -> list[Cue]:
    """Crea subtítulos dentro de la ventana real de voz [audio_start, audio_end] de cada escena.

    Cada escena es cualquier objeto (o diccionario) con index, text, audio_start y audio_end.
    El tiempo se reparte de forma proporcional al peso de cada frase; no se inventan duraciones.
    """
    cues: list[Cue] = []
    for scene in scenes:
        def get(name: str) -> Any:
            return scene[name] if isinstance(scene, dict) else getattr(scene, name)

        index = int(get("index"))
        text = str(get("text"))
        audio_start = float(get("audio_start"))
        audio_end = float(get("audio_end"))
        span = max(0.0, audio_end - audio_start)
        chunks = split_caption_chunks(text, max_chars=max_chars, max_words=max_words)
        if not chunks or span <= 0:
            continue
        weights = [_weight(c) for c in chunks]
        total = sum(weights)
        elapsed = 0.0
        for chunk, weight in zip(chunks, weights):
            start = audio_start + span * (elapsed / total)
            elapsed += weight
            end = audio_start + span * (elapsed / total)
            cues.append(Cue(index=len(cues) + 1, start=round(start, 3), end=round(end, 3), text=chunk, scene_index=index))
    return cues


def format_srt_time(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def write_srt(cues: Sequence[Cue], path: Path | str) -> Path:
    """Exporta los subtítulos a SRT (archivo adicional; el video ya los lleva quemados)."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for i, cue in enumerate(cues, start=1):
        lines.append(str(i))
        lines.append(f"{format_srt_time(cue.start)} --> {format_srt_time(cue.end)}")
        lines.append(cue.text)
        lines.append("")
    target.write_text("\n".join(lines), encoding="utf-8")
    return target


def active_cue(cues: Sequence[Cue], t: float) -> Cue | None:
    """Devuelve el subtítulo activo en el instante t (búsqueda lineal; hay pocas frases)."""
    for cue in cues:
        if cue.start <= t < cue.end:
            return cue
    return None
