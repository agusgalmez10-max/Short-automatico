"""Banco local de historias en primera persona, temas libres con plantillas y rotación persistente para no repetir."""
from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .script_data import ALLOWED_VISUALS
from .utils import atomic_write_json, now_iso, read_json, slugify

DATA_DIR = Path(__file__).resolve().parent / "data"
CATEGORY_LABELS = {
    "trabajo": "Trabajo",
    "amor": "Amor y pareja",
    "familia": "Familia",
    "escuela": "Escuela",
    "dinero": "Dinero",
    "vecinos": "Vecinos",
    "amistad": "Amistad",
    "misterio": "Misterio",
    "humor": "Humor absurdo",
    "suspenso": "Suspenso",
    "aventura": "Aventura",
    "ciencia-ficcion": "Ciencia ficción",
    "ciencia": "Ciencia",
    "personalizado": "Tema libre",
}


class TopicError(ValueError):
    """Error de datos del banco de temas o de rotación."""


@dataclass
class Topic:
    id: str
    category: str
    subject: str
    title: str
    hook: str
    ideas: list[dict[str, str]]
    closing: str
    custom: bool = False
    source: str = "banco-local"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "category": self.category,
            "subject": self.subject,
            "title": self.title,
            "hook": self.hook,
            "ideas": [dict(i) for i in self.ideas],
            "closing": self.closing,
            "custom": self.custom,
            "source": self.source,
        }

    @property
    def category_label(self) -> str:
        return CATEGORY_LABELS.get(self.category, self.category.title())


def validate_topic(raw: dict[str, Any]) -> Topic:
    """Valida un tema del banco y devuelve un Topic normalizado."""
    for key in ("id", "category", "title", "hook", "closing"):
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            raise TopicError(f"Tema inválido: falta el campo '{key}'.")
    raw_ideas = raw.get("ideas")
    if not isinstance(raw_ideas, list) or len(raw_ideas) not in (3, 4):
        raise TopicError(f"El tema '{raw['id']}' debe tener 3 o 4 ideas.")
    ideas: list[dict[str, str]] = []
    for i, idea in enumerate(raw_ideas, start=1):
        if not isinstance(idea, dict) or not str(idea.get("text", "")).strip():
            raise TopicError(f"El tema '{raw['id']}' tiene una idea {i} sin texto.")
        visual = str(idea.get("visual") or "screen").strip()
        if visual not in ALLOWED_VISUALS:
            raise TopicError(
                f"El tema '{raw['id']}' usa el visual desconocido '{visual}'. Válidos: {', '.join(ALLOWED_VISUALS)}"
            )
        ideas.append(
            {
                "text": str(idea["text"]).strip(),
                "visual": visual,
                "label": str(idea.get("label") or raw.get("subject") or raw["title"]).strip(),
                "key": str(idea.get("key") or "").strip(),
            }
        )
    return Topic(
        id=str(raw["id"]).strip(),
        category=str(raw["category"]).strip(),
        subject=str(raw.get("subject") or raw["title"]).strip(),
        title=str(raw["title"]).strip(),
        hook=str(raw["hook"]).strip(),
        ideas=ideas,
        closing=str(raw["closing"]).strip(),
        custom=False,
        source="banco-local",
    )


def load_bank(path: Path | str | None = None) -> list[Topic]:
    """Carga y valida el banco local de temas (shorts/data/topics.json)."""
    path = Path(path) if path else DATA_DIR / "topics.json"
    data = read_json(path, None)
    if not isinstance(data, dict) or not isinstance(data.get("topics"), list):
        raise TopicError(f"No se pudo leer el banco de temas en {path}.")
    topics = [validate_topic(raw) for raw in data["topics"]]
    ids = [t.id for t in topics]
    if len(ids) != len(set(ids)):
        raise TopicError("El banco de temas tiene identificadores repetidos.")
    if not topics:
        raise TopicError("El banco de temas está vacío.")
    return topics


def get_topic(topic_id: str, bank: list[Topic]) -> Topic | None:
    for topic in bank:
        if topic.id == topic_id:
            return topic
    return None


def _upper_first(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def make_custom_topic(text: str, templates_path: Path | str | None = None) -> Topic:
    """Crea un tema libre usando las plantillas editables (shorts/data/templates.json)."""
    clean = re.sub(r"\s+", " ", text).strip()
    if len(clean) < 3:
        raise TopicError("El tema libre debe tener al menos 3 caracteres.")
    if len(clean) > 70:
        raise TopicError("El tema libre es demasiado largo (máximo 70 caracteres).")
    path = Path(templates_path) if templates_path else DATA_DIR / "templates.json"
    data = read_json(path, None)
    options = data.get("custom") if isinstance(data, dict) else None
    if not isinstance(options, list) or not options:
        raise TopicError(f"No hay plantillas para temas libres en {path}.")

    digest = hashlib.sha256(clean.lower().encode("utf-8")).digest()
    template = options[digest[0] % len(options)]
    is_question = clean.startswith("¿") or clean.endswith("?")
    base_text = clean.strip("¿?¡! ").strip() or clean
    tema = f"«{base_text}»" if is_question else base_text
    Tema = _upper_first(tema)

    def fill(value: str) -> str:
        return value.replace("{tema}", tema).replace("{Tema}", Tema)

    ideas_raw = template.get("ideas") or []
    if len(ideas_raw) not in (3, 4):
        raise TopicError("Cada plantilla de tema libre debe tener 3 o 4 ideas.")
    ideas = [
        {
            "text": fill(str(i.get("text", "")).strip()),
            "visual": str(i.get("visual") or "screen"),
            "label": fill(str(i.get("label") or "Ciencia")).strip(),
            "key": fill(str(i.get("key") or "")).strip(),
        }
        for i in ideas_raw
    ]
    topic = Topic(
        id=f"custom-{slugify(clean, 36)}",
        category="personalizado",
        subject=tema,
        title=fill(str(template.get("title") or "{Tema}: lo que debes saber")),
        hook=fill(str(template.get("hook", "")).strip()),
        ideas=ideas,
        closing=fill(str(template.get("closing", "")).strip()),
        custom=True,
        source=f"plantilla-local:{options.index(template) + 1}",
    )
    # Reutiliza el validador para asegurar estructura y visuales correctos.
    validated = validate_topic({**topic.to_dict(), "category": topic.category})
    validated.custom = True
    validated.source = topic.source
    return validated


@dataclass
class TopicRotation:
    """Registro de rotación: elige temas no usados en el ciclo actual y guarda el historial."""

    state_path: Path | str
    topics: list[Topic]
    seed: int | None = None
    rng: random.Random = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.state_path = Path(self.state_path)
        self.rng = random.Random(self.seed) if self.seed is not None else random.Random()
        if not self.topics:
            raise TopicError("La rotación necesita al menos un tema.")

    def _default_state(self) -> dict[str, Any]:
        return {"version": 1, "cycle": 1, "used_in_cycle": [], "history": {}}

    def load_state(self) -> dict[str, Any]:
        raw = read_json(self.state_path, None)
        state = self._default_state()
        if isinstance(raw, dict):
            state["cycle"] = int(raw.get("cycle", 1) or 1)
            used = raw.get("used_in_cycle", [])
            state["used_in_cycle"] = [str(x) for x in used] if isinstance(used, list) else []
            history = raw.get("history", {})
            state["history"] = history if isinstance(history, dict) else {}
        valid_ids = {t.id for t in self.topics}
        state["used_in_cycle"] = [x for x in state["used_in_cycle"] if x in valid_ids]
        return state

    def save_state(self, state: dict[str, Any]) -> None:
        atomic_write_json(self.state_path, state)

    def choose_auto(self) -> Topic:
        """Elige un tema no usado en el ciclo actual, prefiriendo los de menos usos totales."""
        state = self.load_state()
        used = set(state["used_in_cycle"])
        unused = [t for t in self.topics if t.id not in used]
        if not unused:  # ciclo completo: se reinicia la lista de usados
            unused = list(self.topics)
        history = state.get("history", {})
        min_uses = min(int(history.get(t.id, {}).get("uses", 0) or 0) for t in unused)
        pool = [t for t in unused if int(history.get(t.id, {}).get("uses", 0) or 0) == min_uses]
        return self.rng.choice(pool)

    def mark_used(self, topic_id: str) -> dict[str, Any]:
        """Registra el tema como usado. Reinicia el ciclo cuando todos los temas se usaron."""
        state = self.load_state()
        valid_ids = [t.id for t in self.topics]
        if topic_id not in valid_ids:
            return state
        used = [x for x in state["used_in_cycle"] if x in valid_ids]
        if topic_id not in used:
            used.append(topic_id)
        completed_cycle = int(state.get("cycle", 1))
        if all(tid in used for tid in valid_ids):
            # Se acaba de usar el último tema pendiente: el ciclo termina y el siguiente empieza limpio.
            completed_cycle = int(state.get("cycle", 1))
            state["cycle"] = completed_cycle + 1
            used = []
        state["used_in_cycle"] = used
        hist = state.setdefault("history", {})
        entry = hist.get(topic_id) if isinstance(hist.get(topic_id), dict) else {}
        entry["uses"] = int(entry.get("uses", 0) or 0) + 1
        entry["last_used"] = now_iso()
        entry["cycle"] = completed_cycle
        hist[topic_id] = entry
        self.save_state(state)
        return state

    def remaining(self) -> int:
        state = self.load_state()
        used = set(state["used_in_cycle"])
        return sum(1 for t in self.topics if t.id not in used)

    def status(self) -> dict[str, Any]:
        state = self.load_state()
        used = set(state["used_in_cycle"])
        return {
            "cycle": state["cycle"],
            "used_in_cycle": state["used_in_cycle"],
            "remaining_in_cycle": sum(1 for t in self.topics if t.id not in used),
            "total_topics": len(self.topics),
            "history": state.get("history", {}),
        }
