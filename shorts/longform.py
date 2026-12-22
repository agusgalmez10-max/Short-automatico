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

from .script import SceneLine, VideoScript, build_script, count_words
from .topics import Topic
from .script_data import ALLOWED_VISUALS
from .utils import atomic_write_json, now_iso, read_json

LONG_STORIES_PATH = Path(__file__).resolve().parent / "data" / "long_stories.json"
SCENE_TARGET_WORDS = 30
SCENE_MAX_WORDS = 46
GENERATOR = "historia-larga-banco-local"
TOPIC_SOURCE = "banco-historias-largas"
_SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+")

# Texto obligatorio al final de los Shorts que son avances de un video largo.
TEASER_CTA = (
    "¡Y esto es solamente una parte de lo que descubrimos! "
    "Si querés conocer la explicación completa, mirá el vídeo completo en nuestro canal Mundo Stickman."
)
TEASER_ON_SCREEN_TEXT = "¡MIRÁ EL VÍDEO COMPLETO EN NUESTRO CANAL!"
# Alias para compatibilidad con otros nombres posibles.
SHORT_TEASER_CTA = TEASER_CTA
SHORT_CTA_TEXT = TEASER_CTA
TEASER_ENDING_TEXT = TEASER_CTA
TEASER_SCREEN_TEXT = TEASER_ON_SCREEN_TEXT
MUST_WATCH_TEXT = TEASER_ON_SCREEN_TEXT
SHORTS_CTA_TEXT = TEASER_CTA
ON_SCREEN_CTA_TEXT = TEASER_ON_SCREEN_TEXT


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
    teasers: list[dict[str, Any]] = field(default_factory=list)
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
            "teasers": [dict(t) for t in self.teasers],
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
    # Teasers (Shorts avance) opcionales: validación ligera.
    raw_teasers = raw.get("teasers") or []
    teasers: list[dict[str, Any]] = []
    if isinstance(raw_teasers, list):
        for ti, tr in enumerate(raw_teasers, start=1):
            if not isinstance(tr, dict):
                continue
            t_title = str(tr.get("title") or "").strip()
            t_hook = str(tr.get("hook") or "").strip()
            t_closing = str(tr.get("closing") or TEASER_CTA).strip()
            t_ideas_raw = tr.get("ideas") or []
            t_ideas: list[dict[str, str]] = []
            if isinstance(t_ideas_raw, list):
                for idea in t_ideas_raw:
                    if not isinstance(idea, dict) or not str(idea.get("text", "")).strip():
                        continue
                    visual = str(idea.get("visual") or "screen").strip()
                    if visual not in ALLOWED_VISUALS:
                        visual = "screen"
                    t_ideas.append(
                        {
                            "text": str(idea["text"]).strip(),
                            "visual": visual,
                            "label": str(idea.get("label") or "").strip(),
                            "key": str(idea.get("key") or "").strip(),
                        }
                    )
            if not t_title or not t_hook or len(t_ideas) < 3:
                # Teaser inválido: se ignora (no rompe la carga).
                continue
            teasers.append({"title": t_title, "hook": t_hook, "ideas": t_ideas, "closing": t_closing})
    return LongStory(
        id=str(raw["id"]).strip(),
        category=str(raw["category"]).strip(),
        subject=str(raw["subject"]).strip(),
        title=str(raw["title"]).strip(),
        hook=str(raw["hook"]).strip(),
        closing=str(raw["closing"]).strip(),
        chapters=chapters,
        teasers=teasers,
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


def _clip_words(text: str, n: int) -> str:
    words = str(text or "").split()
    if len(words) <= n:
        return " ".join(words).strip()
    return " ".join(words[:n]).rstrip(".,;:") + "."


def _teaser_groups(story: LongStory) -> list[tuple[int, ...]]:
    n = len(story.chapters)
    if n >= 3:
        return [(0, 1, 2)]
    return [tuple(range(n))] if n else []


def _auto_teaser_data(story: LongStory, group: tuple[int, ...], index: int) -> dict[str, Any]:
    """Genera los datos de un Short avance a partir de un grupo de capítulos."""
    chapters = story.chapters
    idxs = [i for i in group if 0 <= i < len(chapters)]
    if not idxs:
        idxs = list(range(min(3, len(chapters))))
    # Deduplicar manteniendo orden.
    seen: set[int] = set()
    unique: list[int] = []
    for i in idxs:
        if i not in seen:
            seen.add(i)
            unique.append(i)
    if not unique:
        unique = [0]
    hook = _clip_words(story.hook, 16)
    ideas: list[dict[str, str]] = []
    for i in unique[:4]:
        ch = chapters[i]
        txt = _clip_words(ch.get("text", ""), 18)
        ideas.append(
            {
                "text": txt,
                "visual": str(ch.get("visual") or "screen").strip() or "screen",
                "label": str(ch.get("title") or story.subject)[:30].strip(),
                "key": "",
            }
        )
    title = f"{story.subject}: lo que nadie te cuenta (parte {index + 1})"
    return {"title": title, "hook": hook, "ideas": ideas, "closing": TEASER_CTA}


def build_teaser_script(story: LongStory, index: int = 0, teaser: dict[str, Any] | None = None) -> VideoScript:
    """Construye un guion de Short (20-40 s) que es avance de la historia larga."""
    if teaser is None:
        groups = _teaser_groups(story)
        if not groups:
            groups = [tuple(range(min(3, len(story.chapters))))]
        gi = index % len(groups)
        teaser = _auto_teaser_data(story, groups[gi], index)
    title = str(teaser.get("title") or f"{story.subject} (parte {index + 1})").strip()
    hook = str(teaser.get("hook") or story.hook).strip()
    ideas_raw = teaser.get("ideas") or []
    ideas: list[dict[str, str]] = []
    for raw in ideas_raw:
        if not isinstance(raw, dict) or not str(raw.get("text", "")).strip():
            continue
        visual = str(raw.get("visual") or "screen").strip()
        if visual not in ALLOWED_VISUALS:
            visual = "screen"
        ideas.append(
            {
                "text": str(raw["text"]).strip(),
                "visual": visual,
                "label": str(raw.get("label") or story.subject).strip()[:30],
                "key": str(raw.get("key") or "").strip(),
            }
        )
    if len(ideas) < 3:
        # Completa con ideas genéricas a partir de los capítulos.
        for ch in story.chapters:
            if len(ideas) >= 3:
                break
            ideas.append(
                {
                    "text": _clip_words(ch.get("text", ""), 18),
                    "visual": str(ch.get("visual") or "screen").strip() or "screen",
                    "label": str(ch.get("title") or story.subject)[:30],
                    "key": "",
                }
            )
    if len(ideas) > 4:
        ideas = ideas[:4]
    closing = str(teaser.get("closing") or TEASER_CTA).strip()
    if TEASER_CTA not in closing:
        closing = f"{closing} {TEASER_CTA}".strip()
    topic = Topic(
        id=f"{story.id}-teaser-{index + 1}",
        category=story.category,
        subject=story.subject,
        title=title,
        hook=hook,
        ideas=ideas,
        closing=closing,
        custom=True,
        source="teaser",
    )
    script = build_script(
        topic, title=title, hook=hook, ideas=ideas, closing=closing,
        generator="teaser-automatico",
        notes=f"Short avance del video largo '{story.subject}'.",
    )
    script.topic_id = f"{story.id}-teaser-{index + 1}"
    script.extras = {"story_id": story.id, "teaser_index": index, "format": "teaser"}
    return script


def build_teaser_scripts(story: LongStory) -> list[VideoScript]:
    """Devuelve entre 2 y 3 guiones de Shorts que son avances de la historia larga."""
    scripts: list[VideoScript] = []
    if story.teasers:
        for i, teaser in enumerate(story.teasers[:1]):
            try:
                scripts.append(build_teaser_script(story, index=i, teaser=teaser))
            except Exception:
                continue
    if not scripts:
        groups = _teaser_groups(story)
        for i, group in enumerate(groups[:1]):
            try:
                scripts.append(build_teaser_script(story, index=i, teaser=_auto_teaser_data(story, group, i)))
            except Exception:
                continue
    return scripts[:1]


__all__ = [
    "LongStory", "LongStoryError", "LongStoryRotation", "LONG_STORIES_PATH", "GENERATOR", "TOPIC_SOURCE",
    "TEASER_CTA", "TEASER_ON_SCREEN_TEXT", "SHORT_TEASER_CTA", "SHORT_CTA_TEXT", "TEASER_ENDING_TEXT",
    "TEASER_SCREEN_TEXT", "MUST_WATCH_TEXT", "SHORTS_CTA_TEXT", "ON_SCREEN_CTA_TEXT",
    "validate_long_story", "load_long_stories", "get_long_story", "split_chapter_scenes",
    "build_story_script", "estimate_story_duration", "build_teaser_script", "build_teaser_scripts",
]
