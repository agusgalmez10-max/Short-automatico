"""Historias largas de un solo tema (14-20 min) para el video largo diario.

Cada historia del banco `shorts/data/long_stories.json` es un relato completo en primera
persona (Nico) con gancho, capítulos y cierre. Un video largo = una sola historia = un solo
tema (por ejemplo «Apocalipsis zombi»). Los capítulos se parten en escenas cortas para la voz
y el render.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .script import SceneLine, VideoScript, count_words
from .script_data import ALLOWED_VISUALS
from .utils import atomic_write_json, now_iso, read_json

LONG_STORIES_PATH = Path(__file__).resolve().parent / "data" / "long_stories.json"
SCENE_TARGET_WORDS = 30
SCENE_MAX_WORDS = 46
GENERATOR = "historia-larga-banco-local"
TOPIC_SOURCE = "banco-historias-largas"
_SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+")


class LongStoryError(ValueError):
    """Error de datos del banco de historias largas."""


@dataclass
class LongStory:
    id: str
    category: str
    subject: str
    title: str
    hook: str
    closing: str
    chapters: list[dict[str, str]]
    source: str = TOPIC_SOURCE

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "category": self.category,
            "subject": self.subject,
            "title": self.title,
            "hook": self.hook,
            "closing": self.closing,
            "chapters": [dict(c) for c in self.chapters],
            "source": self.source,
        }

    @property
    def word_count(self) -> int:
        parts = [self.hook, self.closing, *(str(c.get("text", "")) for c in self.chapters)]
        return count_words(" ".join(parts))


def validate_long_story(raw: dict[str, Any]) -> LongStory:
    """Valida una historia larga del banco y la devuelve normalizada."""
    for key in ("id", "category", "subject", "title", "hook", "closing"):
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            raise LongStoryError(f"Historia larga inválida: falta el campo '{key}'.")
    raw_chapters = raw.get("chapters")
    if not isinstance(raw_chapters, list) or len(raw_chapters) < 3:
        raise LongStoryError(f"La historia larga '{raw['id']}' necesita al menos 3 capítulos.")
    chapters: list[dict[str, str]] = []
    for i, chapter in enumerate(raw_chapters, start=1):
        if not isinstance(chapter, dict) or not str(chapter.get("text", "")).strip():
            raise LongStoryError(f"La historia larga '{raw['id']}' tiene el capítulo {i} sin texto.")
        visual = str(chapter.get("visual") or "screen").strip()
        if visual not in ALLOWED_VISUALS:
            raise LongStoryError(
                f"La historia larga '{raw['id']}' usa el visual desconocido '{visual}'. "
                f"Válidos: {', '.join(ALLOWED_VISUALS)}"
            )
        chapters.append(
            {
                "title": str(chapter.get("title") or f"Capítulo {i}").strip(),
                "visual": visual,
                "text": str(chapter["text"]).strip(),
            }
        )
    return LongStory(
        id=str(raw["id"]).strip(),
        category=str(raw["category"]).strip(),
        subject=str(raw["subject"]).strip(),
        title=str(raw["title"]).strip(),
        hook=str(raw["hook"]).strip(),
        closing=str(raw["closing"]).strip(),
        chapters=chapters,
    )


def load_long_stories(path: Path | str | None = None) -> list[LongStory]:
    """Carga y valida el banco de historias largas (shorts/data/long_stories.json)."""
    path = Path(path) if path else LONG_STORIES_PATH
    data = read_json(path, None)
    if not isinstance(data, dict) or not isinstance(data.get("stories"), list):
        raise LongStoryError(f"No se pudo leer el banco de historias largas en {path}.")
    stories = [validate_long_story(raw) for raw in data["stories"]]
    ids = [s.id for s in stories]
    if len(ids) != len(set(ids)):
        raise LongStoryError("El banco de historias largas tiene identificadores repetidos.")
    if not stories:
        raise LongStoryError("El banco de historias largas está vacío.")
    return stories


def get_long_story(story_id: str, stories: list[LongStory]) -> LongStory | None:
    for story in stories:
        if story.id == story_id:
            return story
    return None


def split_chapter_scenes(
    text: str, *, target_words: int = SCENE_TARGET_WORDS, max_words: int = SCENE_MAX_WORDS,
) -> list[str]:
    """Parte el texto de un capítulo en escenas cortas respetando las oraciones."""
    sentences = [s.strip() for s in _SENTENCE_RE.split(re.sub(r"\s+", " ", text).strip()) if s.strip()]
    chunks: list[str] = []
    current: list[str] = []
    current_words = 0
    for sentence in sentences:
        words = count_words(sentence)
        if current and (current_words + words > max_words or current_words >= target_words):
            chunks.append(" ".join(current))
            current = []
            current_words = 0
        current.append(sentence)
        current_words += words
    if current:
        chunks.append(" ".join(current))
    return chunks or [text.strip()]


def build_story_script(story: LongStory) -> VideoScript:
    """Arma el guion completo de una historia larga: gancho + capítulos en escenas + cierre."""
    scenes: list[SceneLine] = [SceneLine(kind="hook", text=story.hook, visual="hook", index=0)]
    for chapter in story.chapters:
        for chunk in split_chapter_scenes(chapter["text"]):
            scenes.append(
                SceneLine(
                    kind="idea", text=chunk, visual=chapter.get("visual") or "screen",
                    label=story.subject[:40], key="", index=len(scenes), title=chapter.get("title", ""),
                )
            )
    scenes.append(SceneLine(kind="outro", text=story.closing, visual="outro", index=len(scenes)))
    full_text = " ".join(s.text for s in scenes)
    return VideoScript(
        topic_id=story.id,
        topic=story.subject,
        category=story.category,
        title=story.title,
        hook=story.hook,
        ideas=[c["text"] for c in story.chapters],
        closing=story.closing,
        scenes=scenes,
        full_text=full_text,
        created_at=now_iso(),
        generator=GENERATOR,
        notes=f"Historia larga de un solo tema: {story.subject} ({len(story.chapters)} capítulos).",
        topic_source=story.source,
        extras={
            "story_id": story.id,
            "chapters": [{"title": c.get("title", ""), "visual": c.get("visual", "screen")} for c in story.chapters],
        },
    )


def estimate_story_duration(script: VideoScript) -> float:
    """Estimación aproximada de duración (s) según palabras y escenas (para logs)."""
    return 0.351 * script.word_count + 0.8 * len(script.scenes)


@dataclass
class LongStoryRotation:
    """Rotación de historias largas: elige la menos usada y guarda el historial en state/long_stories.json."""

    state_path: Path | str
    stories: list[LongStory]
    seed: int | None = None
    rng: random.Random = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.state_path = Path(self.state_path)
        self.rng = random.Random(self.seed) if self.seed is not None else random.Random()
        if not self.stories:
            raise LongStoryError("La rotación necesita al menos una historia larga.")

    def _default_state(self) -> dict[str, Any]:
        return {"version": 1, "used_in_cycle": [], "history": {}}

    def load_state(self) -> dict[str, Any]:
        raw = read_json(self.state_path, None)
        state = self._default_state()
        if isinstance(raw, dict):
            used = raw.get("used_in_cycle", [])
            state["used_in_cycle"] = [str(x) for x in used] if isinstance(used, list) else []
            history = raw.get("history", {})
            state["history"] = history if isinstance(history, dict) else {}
        valid_ids = {s.id for s in self.stories}
        state["used_in_cycle"] = [x for x in state["used_in_cycle"] if x in valid_ids]
        return state

    def save_state(self, state: dict[str, Any]) -> None:
        atomic_write_json(self.state_path, state)

    def choose(self) -> LongStory:
        """Elige una historia no usada en el ciclo actual, prefiriendo las de menos usos totales."""
        state = self.load_state()
        used = set(state["used_in_cycle"])
        unused = [s for s in self.stories if s.id not in used]
        if not unused:  # ciclo completo: se reinicia la lista de usados
            unused = list(self.stories)
        history = state.get("history", {})
        min_uses = min(int(history.get(s.id, {}).get("uses", 0) or 0) for s in unused)
        pool = [s for s in unused if int(history.get(s.id, {}).get("uses", 0) or 0) == min_uses]
        return self.rng.choice(pool)

    def mark_used(self, story_id: str) -> dict[str, Any]:
        """Registra la historia como usada. Reinicia el ciclo cuando se usaron todas."""
        state = self.load_state()
        valid_ids = [s.id for s in self.stories]
        if story_id not in valid_ids:
            return state
        used = [x for x in state["used_in_cycle"] if x in valid_ids]
        if story_id not in used:
            used.append(story_id)
        if all(sid in used for sid in valid_ids):
            state["used_in_cycle"] = []
        else:
            state["used_in_cycle"] = used
        hist = state.setdefault("history", {})
        entry = hist.get(story_id) if isinstance(hist.get(story_id), dict) else {}
        entry["uses"] = int(entry.get("uses", 0) or 0) + 1
        entry["last_used"] = now_iso()
        hist[story_id] = entry
        self.save_state(state)
        return state

    def status(self) -> dict[str, Any]:
        state = self.load_state()
        used = set(state["used_in_cycle"])
        return {
            "used_in_cycle": state["used_in_cycle"],
            "remaining_in_cycle": sum(1 for s in self.stories if s.id not in used),
            "total_stories": len(self.stories),
            "history": state.get("history", {}),
        }


__all__ = [
    "LongStory", "LongStoryError", "LongStoryRotation", "LONG_STORIES_PATH", "GENERATOR", "TOPIC_SOURCE",
    "validate_long_story", "load_long_stories", "get_long_story", "split_chapter_scenes",
    "build_story_script", "estimate_story_duration",
]
