"""Pruebas del generador de guiones: plantillas locales, LLM opcional y respaldo."""
from __future__ import annotations

import io
import json
from datetime import datetime

import pytest

from shorts.script import (
    LocalTemplateGenerator, OpenAICompatibleGenerator, ScriptGenerationError, _extract_json,
    build_script, count_words, generate_script,
)
from shorts.topics import load_bank, make_custom_topic


def test_all_bank_topics_generate_valid_local_scripts(settings):
    bank = load_bank(settings.topics_path)
    generator = LocalTemplateGenerator()
    for topic in bank:
        script = generator.generate(topic)
        assert script.generator == "local-plantillas"
        assert 52 <= script.word_count <= 100, (topic.id, script.word_count)
        assert len(script.scenes) == len(topic.ideas) + 2
        assert script.scenes[0].kind == "hook" and script.scenes[0].visual == "hook"
        assert script.scenes[-1].kind == "outro" and script.scenes[-1].visual == "outro"
        assert [s.visual for s in script.scenes[1:-1]] == [i["visual"] for i in topic.ideas]
        assert script.topic_id == topic.id
        assert script.topic == topic.subject
        parsed = datetime.fromisoformat(script.created_at)
        assert parsed.tzinfo is not None
        data = script.to_dict()
        assert data["word_count"] == script.word_count
        assert data["scenes"][0]["text"] == topic.hook


def test_custom_topics_generate_valid_scripts_in_all_templates(settings):
    generator = LocalTemplateGenerator()
    for phrase in ("la fotosíntesis", "los volcanes de Marte", "la memoria del sueño", "el origen del café"):
        topic = make_custom_topic(phrase, settings.templates_path)
        script = generator.generate(topic)
        assert 52 <= script.word_count <= 100
        assert len(script.scenes) == 5


def test_four_ideas_are_supported(settings):
    topic = load_bank(settings.topics_path)[0]
    ideas = topic.ideas + [{"text": "Una idea extra para comprobar que el sistema admite cuatro ideas.", "visual": "dna", "label": "Extra", "key": "4"}]
    script = build_script(topic, title=topic.title, hook=topic.hook, ideas=ideas, closing=topic.closing, generator="test")
    assert len(script.scenes) == 6
    assert script.scenes[-2].visual == "dna"
    assert script.scenes[4].visual == "dna"


def test_script_validation_rejects_short_or_empty():
    topic = load_bank(None)[0]
    with pytest.raises(ScriptGenerationError):
        build_script(topic, title="", hook="Hola", ideas=topic.ideas, closing=topic.closing, generator="test")
    with pytest.raises(ScriptGenerationError):
        build_script(topic, title="T", hook="Hola", ideas=topic.ideas[:2], closing="Adiós", generator="test")
    with pytest.raises(ScriptGenerationError):
        build_script(
            topic, title="T", hook="Hola", closing="Adiós", generator="test",
            ideas=[{"text": "Muy corto.", "visual": "screen"}] * 3,
        )


def test_short_topic_words_are_counted_with_accents():
    assert count_words("¿Sabías que el año luz no mide tiempo?") == 8


def test_llm_failure_falls_back_to_local_templates(settings):
    topic = load_bank(settings.topics_path)[0]
    settings.llm_base_url = "http://127.0.0.1:9/v1"  # puerto cerrado: falla rápido
    settings.llm_api_key = "clave-ficticia"
    settings.llm_model = "modelo-demo"
    settings.llm_timeout = 0.5
    settings.retry_delay = 0.0
    script = generate_script(topic, settings, provider="auto")
    assert script.generator == "local-plantillas"
    assert "Respaldo local" in script.notes
    assert 52 <= script.word_count <= 100


def test_llm_provider_parses_fenced_json(monkeypatch, settings):
    topic = load_bank(settings.topics_path)[0]
    settings.llm_base_url = "https://llm.local.invalid/v1"
    settings.llm_api_key = "clave-ficticia"
    settings.llm_model = "modelo-demo"
    payload = {
        "title": "Título original desde el modelo",
        "hook": "¿Sabías que el cielo nocturno esconde más de lo que imaginas?",
        "ideas": [
            {"text": "Cada punto brillante puede ser una estrella, un planeta o una galaxia lejana.", "visual": "inventado", "label": "Mira el cielo", "key": "Estrellas"},
            {"text": "Los astrónomos estudian su luz para descubrir de qué están hechos.", "visual": "telescope", "label": "Analizar la luz", "key": "Luz"},
            {"text": "Con paciencia, podemos entender cómo nacen y mueren esos mundos lejanos.", "visual": "orbit", "label": "Entender el universo", "key": "Universo"},
        ],
        "closing": "La próxima vez que mires arriba, recuerda todo lo que ocurre allá afuera. Sígueme para más.",
    }
    content = "```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```"
    body = json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout=None):
        assert request.full_url == "https://llm.local.invalid/v1/chat/completions"
        assert request.headers.get("Authorization") == "Bearer clave-ficticia"
        sent = json.loads(request.data.decode("utf-8"))
        assert sent["model"] == "modelo-demo"
        return FakeResponse(body)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    script = generate_script(topic, settings, provider="auto")
    assert script.generator == "llm:modelo-demo"
    assert script.title == "Título original desde el modelo"
    # Un visual desconocido se sustituye por uno válido.
    assert script.scenes[1].visual == "screen"
    assert len(script.scenes) == 5
    assert 52 <= script.word_count <= 100


def test_long_script_joins_stories_and_keeps_one_follow_prompt(settings):
    from shorts.script import build_long_script, estimate_story_seconds, without_follow_prompt

    bank = load_bank(settings.topics_path)[:4]
    script = build_long_script(bank)
    assert script.generator == "compilado-banco-local"
    assert script.topic_id == "compilado-historias"
    assert len(script.scenes) == sum(len(t.ideas) + 2 for t in bank)
    hooks = [s for s in script.scenes if s.kind == "hook"]
    assert [s.title for s in hooks] == [t.title for t in bank]
    assert all(s.title == "" for s in script.scenes if s.kind != "hook")
    assert [s.index for s in script.scenes] == list(range(len(script.scenes)))
    # Solo el cierre final invita a seguir; el resto de cierres van como escena de idea.
    assert script.scenes[-1].kind == "outro" and "Sígueme" in script.scenes[-1].text
    assert all("Sígueme" not in s.text for s in script.scenes[:-1])
    assert [s.kind for s in script.scenes if s.label == "El final"] == ["idea"] * (len(bank) - 1)
    assert without_follow_prompt("Me pidió perdón. Sígueme para más historias.") == "Me pidió perdón."
    for topic in bank:
        assert 20.0 <= estimate_story_seconds(topic) <= 40.0
    with pytest.raises(ScriptGenerationError):
        build_long_script([])


def test_extract_json_errors():
    with pytest.raises(ScriptGenerationError):
        _extract_json("sin json")
    with pytest.raises(ScriptGenerationError):
        _extract_json("```json\n{roto}\n```")
    assert _extract_json("texto {\"a\": 1} fin") == {"a": 1}
