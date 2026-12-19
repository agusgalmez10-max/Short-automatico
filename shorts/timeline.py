"""Línea de tiempo: duración real de cada escena (audio + márgenes) cuantizada a fotogramas."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class TimedScene:
    index: int
    kind: str
    text: str
    visual: str
    label: str
    key: str
    audio_path: Path
    audio_duration: float
    duration: float
    frames: int
    start: float
    audio_start: float
    audio_end: float
    lead: float
    tail: float
    title: str = ""

    @property
    def end(self) -> float:
        return self.start + self.duration

    def to_dict(self, run_dir: Path | str | None = None) -> dict[str, Any]:
        audio = str(self.audio_path)
        if run_dir is not None:
            try:
                audio = str(Path(self.audio_path).resolve().relative_to(Path(run_dir).resolve()))
            except ValueError:
                pass
        return {
            "index": self.index,
            "kind": self.kind,
            "text": self.text,
            "visual": self.visual,
            "label": self.label,
            "key": self.key,
            "title": self.title,
            "audio_path": audio,
            "audio_duration": round(self.audio_duration, 3),
            "duration": round(self.duration, 3),
            "frames": self.frames,
            "start": round(self.start, 3),
            "audio_start": round(self.audio_start, 3),
            "audio_end": round(self.audio_end, 3),
            "lead": round(self.lead, 3),
            "tail": round(self.tail, 3),
        }


@dataclass
class Timeline:
    scenes: list[TimedScene]
    total_duration: float
    total_frames: int
    fps: int
    tts_length_scale: float

    @property
    def narration_duration(self) -> float:
        return sum(s.audio_duration for s in self.scenes)

    @property
    def overhead(self) -> float:
        return self.total_duration - self.narration_duration

    def to_dict(self, run_dir: Path | str | None = None) -> dict[str, Any]:
        return {
            "fps": self.fps,
            "total_duration": round(self.total_duration, 3),
            "total_frames": self.total_frames,
            "narration_duration": round(self.narration_duration, 3),
            "overhead": round(self.overhead, 3),
            "tts_length_scale": self.tts_length_scale,
            "scenes": [s.to_dict(run_dir) for s in self.scenes],
        }


def build_timeline(
    script_scenes: list[Any],
    audio_paths: list[Path],
    audio_durations: list[float],
    *,
    fps: int = 30,
    lead: float = 0.45,
    tail: float = 0.35,
    last_tail: float = 0.75,
    min_scene: float = 3.5,
    length_scale: float = 1.0,
) -> Timeline:
    """Construye la línea de tiempo usando la duración real de cada WAV de voz.

    Cada escena dura al menos `min_scene` y se cuantiza a fotogramas completos.
    El audio se centra en el margen extra para que las transiciones no tapen la voz.
    """
    if not (len(script_scenes) == len(audio_paths) == len(audio_durations)) or not script_scenes:
        raise ValueError("Escenas, rutas de audio y duraciones deben tener la misma longitud.")
    timed: list[TimedScene] = []
    cursor_frames = 0
    for i, (line, path, audio_dur) in enumerate(zip(script_scenes, audio_paths, audio_durations)):
        audio_dur = float(audio_dur)
        if audio_dur <= 0:
            raise ValueError(f"La escena {i} tiene un audio de duración inválida ({audio_dur}).")
        this_tail = last_tail if i == len(script_scenes) - 1 else tail
        raw = lead + audio_dur + this_tail
        duration = max(raw, min_scene)
        frames = max(1, int(round(duration * fps)))
        quantized = frames / fps
        extra = max(0.0, quantized - raw)
        start = cursor_frames / fps
        audio_start = start + lead + extra / 2.0
        audio_end = audio_start + audio_dur
        if audio_end > start + quantized + 1e-6:
            raise ValueError(f"El audio de la escena {i} no cabe en su duración.")
        timed.append(
            TimedScene(
                index=i,
                kind=getattr(line, "kind", ["hook", "idea", "outro"][min(i, 2)]),
                text=str(getattr(line, "text", "")),
                visual=str(getattr(line, "visual", "screen")),
                label=str(getattr(line, "label", "")),
                key=str(getattr(line, "key", "")),
                title=str(getattr(line, "title", "") or ""),
                audio_path=Path(path),
                audio_duration=audio_dur,
                duration=quantized,
                frames=frames,
                start=start,
                audio_start=audio_start,
                audio_end=audio_end,
                lead=lead,
                tail=quantized - lead - audio_dur - extra / 2.0,
            )
        )
        cursor_frames += frames
    total_frames = cursor_frames
    return Timeline(
        scenes=timed,
        total_duration=total_frames / fps,
        total_frames=total_frames,
        fps=fps,
        tts_length_scale=length_scale,
    )


def extend_last_scene(timeline: Timeline, min_total: float) -> Timeline:
    """Si el video es demasiado corto, alarga la escena final (silencio final) sin mover la voz."""
    if timeline.total_duration >= min_total:
        return timeline
    needed_frames = int(round((min_total - timeline.total_duration) * timeline.fps)) + 1
    scenes = list(timeline.scenes)
    last = scenes[-1]
    new_frames = last.frames + needed_frames
    new_duration = new_frames / timeline.fps
    scenes[-1] = TimedScene(
        **{
            **last.__dict__,
            "frames": new_frames,
            "duration": new_duration,
            "tail": last.tail + (new_duration - last.duration),
        }
    )
    total_frames = timeline.total_frames + needed_frames
    return Timeline(
        scenes=scenes,
        total_duration=total_frames / timeline.fps,
        total_frames=total_frames,
        fps=timeline.fps,
        tts_length_scale=timeline.tts_length_scale,
    )
