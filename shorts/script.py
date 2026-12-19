"""Generación de guiones originales (plantillas locales y LLM gratuito opcional)."""
from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from .config import Settings
from .script_data import ALLOWED_VISUALS, MAX_IDEAS, MAX_WORDS, MIN_IDEAS, MIN_WORDS
from .topics import Topic
from .utils import now_iso, retry_call


class ScriptGenerationError(ValueError):
    """El guion no cumple la estructura o la duración esperada."""


@dataclass
class SceneLine:
    kind: str  # hook | idea | outro
    text: str
    visual: str
    label: str = ""
    key: str = ""
    index: int = 0
    title: str = ""  # título en pantalla del gancho (en compilados, el de cada historia)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "kind": self.kind,
            "text": self.text,
            "visual": self.visual,
            "label": self.label,
            "key": self.key,
            "title": self.title,
        }


@dataclass
class VideoScript:
    topic_id: str
    topic: str
    category: str
    title: str
    hook: str
    ideas: list[str]
    closing: str
    scenes: list[SceneLine]
    full_text: str
    created_at: str
    generator: str
    notes: str = ""
    topic_source: str = "banco-local"
    extras: dict[str, Any] = field(default_factory=dict)

    @property
    def word_count(self) -> int:
        return count_words(self.full_text)

    def to_dict(self) -> dict[str, Any]:
        return {
            "topic_id": self.topic_id,
            "topic": self.topic,
            "category": self.category,
            "title": self.title,
            "hook": self.hook,
            "ideas": list(self.ideas),
            "closing": self.closing,
            "scenes": [s.to_dict() for s in self.scenes],
            "full_text": self.full_text,
            "word_count": self.word_count,
            "created_at": self.created_at,
            "generator": self.generator,
            "topic_source": self.topic_source,
            "notes": self.notes,
        }


def count_words(text: str) -> int:
    return len(re.findall(r"\w+", text, flags=re.UNICODE))


def _clean(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def build_script(
    topic: Topic,
    *,
    title: str,
    hook: str,
    ideas: list[dict[str, str]],
    closing: str,
    generator: str,
    notes: str = "",
) -> VideoScript:
    """Valida y ensambla un guion de 3-4 ideas con sus escenas (gancho + ideas + cierre)."""
    title = _clean(title)
    hook = _clean(hook)
    closing = _clean(closing)
    if not title or not hook or not closing:
        raise ScriptGenerationError("El guion necesita título, gancho y cierre.")
    if len(title) > 90:
        title = title[:87].rstrip() + "..."
    if not (MIN_IDEAS <= len(ideas) <= MAX_IDEAS):
        raise ScriptGenerationError(f"El guion debe tener entre {MIN_IDEAS} y {MAX_IDEAS} ideas.")
    clean_ideas: list[dict[str, str]] = []
    for raw in ideas:
        text = _clean(raw.get("text", ""))
        if not text:
            raise ScriptGenerationError("Una idea del guion está vacía.")
        visual = _clean(raw.get("visual", "screen")) or "screen"
        if visual not in ALLOWED_VISUALS:
            visual = "screen"
        clean_ideas.append(
            {
                "text": text,
                "visual": visual,
                "label": _clean(raw.get("label", "")) or topic.subject[:40],
                "key": _clean(raw.get("key", "")),
            }
        )

    scenes: list[SceneLine] = [SceneLine(kind="hook", text=hook, visual="hook", index=0)]
    for i, idea in enumerate(clean_ideas, start=1):
        scenes.append(
            SceneLine(
                kind="idea", text=idea["text"], visual=idea["visual"],
                label=idea["label"], key=idea["key"], index=i,
            )
        )
    scenes.append(SceneLine(kind="outro", text=closing, visual="outro", index=len(scenes)))
    full_text = " ".join(s.text for s in scenes)
    words = count_words(full_text)
    if not (MIN_WORDS <= words <= MAX_WORDS):
        raise ScriptGenerationError(
            f"El guion tiene {words} palabras; debe tener entre {MIN_WORDS} y {MAX_WORDS} para durar entre 20 y 40 s."
        )
    return VideoScript(
        topic_id=topic.id,
        topic=topic.subject,
        category=topic.category,
        title=title,
        hook=hook,
        ideas=[i["text"] for i in clean_ideas],
        closing=closing,
        scenes=scenes,
        full_text=full_text,
        created_at=now_iso(),
        generator=generator,
        notes=notes,
        topic_source=topic.source,
    )


FOLLOW_PROMPT_RE = re.compile(r"\s*S[íi]gueme\b[^.!?]*[.!?]?\s*$", flags=re.IGNORECASE)


def without_follow_prompt(closing: str) -> str:
    """Quita la invitación final «Sígueme...» de un cierre para usar la historia dentro de un compilado."""
    stripped = FOLLOW_PROMPT_RE.sub("", _clean(closing)).strip()
    return stripped or _clean(closing)


def estimate_story_seconds(topic: Topic, *, is_last: bool = False) -> float:
    """Estimación de duración (s) de una historia dentro de un compilado largo (voz + márgenes)."""
    closing = topic.closing if is_last else without_follow_prompt(topic.closing)
    words = count_words(" ".join([topic.hook, *(str(i.get("text", "")) for i in topic.ideas), closing]))
    scenes = len(topic.ideas) + 2
    return 0.34 * words + 0.8 * scenes + 0.4


def build_long_script(topics: list[Topic], *, generator: str = "compilado-banco-local") -> VideoScript:
    """Arma un video largo con varias historias seguidas y un solo «Sígueme» al final.

    Cada historia conserva su gancho (con su título en pantalla), sus ideas y su cierre como
    escena final; las historias intermedias no repiten la invitación a seguir.
    """
    if not topics:
        raise ScriptGenerationError("El compilado necesita al menos una historia.")
    scenes: list[SceneLine] = []
    for pos, topic in enumerate(topics):
        is_last = pos == len(topics) - 1
        closing = topic.closing if is_last else without_follow_prompt(topic.closing)
        story = build_script(
            topic, title=topic.title, hook=topic.hook, ideas=[dict(i) for i in topic.ideas],
            closing=closing, generator=generator,
        )
        for scene in story.scenes:
            index = len(scenes)
            if scene.kind == "hook":
                scenes.append(SceneLine(kind="hook", text=scene.text, visual="hook", title=story.title, index=index))
            elif scene.kind == "idea":
                scenes.append(SceneLine(kind="idea", text=scene.text, visual=scene.visual, label=scene.label, key=scene.key, index=index))
            elif is_last:
                scenes.append(SceneLine(kind="outro", text=scene.text, visual="outro", index=index))
            else:
                scenes.append(SceneLine(kind="idea", text=scene.text, visual="heart", label="El final", index=index))
    title = _clean(f"{len(topics)} historias con giro final que te van a sorprender")
    if len(title) > 90:
        title = title[:87].rstrip() + "..."
    first, last = topics[0], topics[-1]
    return VideoScript(
        topic_id="compilado-historias",
        topic=f"{len(topics)} historias",
        category="personalizado",
        title=title,
        hook=first.hook,
        ideas=[i["text"] for t in topics for i in t.ideas],
        closing=last.closing,
        scenes=scenes,
        full_text=" ".join(s.text for s in scenes),
        created_at=now_iso(),
        generator=generator,
        notes=f"Compilado de {len(topics)} historias del banco.",
        topic_source="compilado-banco-local",
        extras={"topics": [t.id for t in topics]},
    )


class LocalTemplateGenerator:
    """Generador sin claves: usa el tema del banco o la plantilla editable del tema libre."""

    name = "local-plantillas"

    def generate(self, topic: Topic) -> VideoScript:
        return build_script(
            topic,
            title=topic.title,
            hook=topic.hook,
            ideas=topic.ideas,
            closing=topic.closing,
            generator=self.name,
        )


class OpenAICompatibleGenerator:
    """Backend LLM gratuito OPCIONAL (compatible con OpenAI: Groq, OpenRouter free, Ollama...)."""

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.llm_base_url.rstrip("/")
        self.api_key = settings.llm_api_key
        self.model = settings.llm_model
        self.timeout = settings.llm_timeout

    @property
    def name(self) -> str:
        return f"llm:{self.model}"

    def _prompt(self, topic: Topic) -> tuple[str, str]:
        system = (
            "Eres guionista de Shorts de historias en primera persona al estilo de 'La Historia de Él': relatos "
            "adictivos, cotidianos, con un giro final que sorprende. El narrador se llama Nico, un chico común, "
            "y cuenta sus propias vivencias. Escribes en español latino (es-419), claro y directo. "
            "Escribes guiones ORIGINALES, sin copiar frases ni personajes de otros canales. "
            "Responde SOLO con un objeto JSON válido, sin markdown."
        )
        user = (
            f"Idea base: {topic.title}\nAsunto: {topic.subject}\nCategoría: {topic.category}\n"
            f"Puntos de apoyo que puedes usar: {topic.hook} {' '.join(i['text'] for i in topic.ideas)} {topic.closing}\n\n"
            "Escribe una historia ORIGINAL en PRIMERA PERSONA de 25 a 35 segundos para un Short vertical, en español latino (es-419).\n"
            "El protagonista y narrador es Nico, un chico común; todas las escenas lo muestran a él.\n"
            "Estilo: Nico cuenta en primera persona algo que le pasó, con un conflicto claro y un giro final "
            "(venganza justa, revelación o emoción) que deje al espectador con ganas de más.\n"
            "Estructura: un gancho inicial que atrape (exclamación o pregunta en primera persona), exactamente 3 ideas "
            "que avancen la historia y un cierre con el giro final y la invitación a seguir (incluye 'Sígueme').\n"
            "Extension total: entre 60 y 85 palabras. Frases cortas. No uses emojis ni hashtags.\n"
            "Para que la voz las pronuncie bien, escribe los numeros con palabras (por ejemplo: 'doscientos cuarenta y tres').\n"
            "No uses violencia grafica ni contenido sensible; el relato debe ser apto para todo publico.\n"
            f"El campo 'visual' de cada idea debe ser uno de: {', '.join(ALLOWED_VISUALS)}.\n"
            "'label' es un titulo corto en pantalla (maximo 30 caracteres). 'key' es una cifra o dato corto (maximo 16 caracteres).\n\n"
            "Devuelve este JSON exacto:\n"
            '{"title": "titulo llamativo en primera persona (max 55 caracteres)", "hook": "...", '
            '"ideas": [{"text": "...", "visual": "orbit", "label": "...", "key": "..."}, '
            '{"text": "...", "visual": "scale", "label": "...", "key": "..."}, '
            '{"text": "...", "visual": "screen", "label": "...", "key": "..."}], '
            '"closing": "..."}'
        )
        return system, user

    def generate(self, topic: Topic) -> VideoScript:
        system, user = self._prompt(topic)
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.7,
            "max_tokens": 700,
        }
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": "bit-curioso-shorts/1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300] if hasattr(exc, "read") else ""
            raise ScriptGenerationError(f"El LLM respondió HTTP {exc.code}: {detail}") from exc
        except Exception as exc:  # red, timeout, DNS...
            raise ScriptGenerationError(f"No se pudo contactar al LLM: {exc}") from exc

        try:
            data = json.loads(body)
            content = data["choices"][0]["message"]["content"]
        except Exception as exc:
            raise ScriptGenerationError("Respuesta del LLM sin 'choices[0].message.content'.") from exc
        obj = _extract_json(content)
        ideas_raw = obj.get("ideas")
        if not isinstance(ideas_raw, list):
            raise ScriptGenerationError("El JSON del LLM no contiene la lista 'ideas'.")
        ideas: list[dict[str, str]] = []
        fallback_visuals = ["screen", "orbit", "rocket", "scale"]
        for i, raw in enumerate(ideas_raw):
            if isinstance(raw, str):
                raw = {"text": raw}
            if not isinstance(raw, dict):
                continue
            visual = _clean(raw.get("visual", ""))
            if visual not in ALLOWED_VISUALS:
                visual = fallback_visuals[i % len(fallback_visuals)]
            ideas.append(
                {
                    "text": _clean(raw.get("text", "")),
                    "visual": visual,
                    "label": _clean(raw.get("label", "")) or topic.subject,
                    "key": _clean(raw.get("key", "")),
                }
            )
        return build_script(
            topic,
            title=_clean(obj.get("title", "")) or topic.title,
            hook=_clean(obj.get("hook", "")),
            ideas=ideas,
            closing=_clean(obj.get("closing", "")),
            generator=self.name,
        )


def _extract_json(content: Any) -> dict[str, Any]:
    text = str(content or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ScriptGenerationError("El LLM no devolvió un objeto JSON.")
    try:
        obj = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ScriptGenerationError(f"JSON del LLM inválido: {exc}") from exc
    if not isinstance(obj, dict):
        raise ScriptGenerationError("El JSON del LLM no es un objeto.")
    return obj


def generate_script(
    topic: Topic,
    settings: Settings,
    *,
    provider: str = "auto",
    logger: logging.Logger | None = None,
) -> VideoScript:
    """Devuelve un guion. 'auto' usa el LLM si está configurado; si falla, cae a plantillas locales."""
    log = logger or logging.getLogger("shorts.script")
    local = LocalTemplateGenerator()
    if provider == "local":
        script = local.generate(topic)
        log.info("Guion local (%d palabras, %d escenas).", script.word_count, len(script.scenes))
        return script
    if provider != "auto":
        raise ScriptGenerationError(f"Proveedor de guion desconocido: {provider}")

    if not settings.llm_configured:
        log.info("LLM gratuito no configurado; uso plantillas locales.")
        script = local.generate(topic)
        log.info("Guion local (%d palabras, %d escenas).", script.word_count, len(script.scenes))
        return script

    llm = OpenAICompatibleGenerator(settings)
    try:
        script = retry_call(
            lambda: llm.generate(topic), attempts=2, delay=settings.retry_delay,
            label="Generación de guion con LLM", logger=log,
        )
        log.info("Guion generado con %s (%d palabras, %d escenas).", script.generator, script.word_count, len(script.scenes))
        return script
    except Exception as exc:
        log.warning("El LLM gratuito falló (%s). Uso las plantillas locales como respaldo.", exc)
        script = local.generate(topic)
        script.notes = f"Respaldo local: el LLM falló ({exc})"
        return script
