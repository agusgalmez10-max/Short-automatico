"""Pruebas del banco de temas, plantillas libres y rotación sin repeticiones."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from shorts.script_data import ALLOWED_VISUALS
from shorts.topics import TopicError, TopicRotation, load_bank, make_custom_topic


def test_bank_has_valid_topics(settings):
    bank = load_bank(settings.topics_path)
    assert len(bank) >= 24
    assert len({t.id for t in bank}) == len(bank)
    categories = {t.category for t in bank}
    assert {"trabajo", "amor", "familia", "escuela", "dinero", "vecinos", "amistad", "misterio"} <= categories
    for topic in bank:
        assert 3 <= len(topic.ideas) <= 4, topic.id
        assert topic.hook.endswith("?") or topic.hook.endswith("!"), topic.id
        assert "Sígueme" in topic.closing, topic.id
        # Historias en primera persona: el gancho habla de "mi" o "yo".
        assert any(word in topic.hook.lower() for word in ("mi ", "me ", "yo ", "nadie me")), topic.id
        for idea in topic.ideas:
            assert idea["visual"] in ALLOWED_VISUALS, (topic.id, idea["visual"])
            assert idea["label"], topic.id
            assert idea["key"], topic.id


def test_rotation_does_not_repeat_until_cycle_completes(settings):
    bank = load_bank(settings.topics_path)
    rotation = TopicRotation(settings.topic_state_path, bank, seed=1234)
    seen: list[str] = []
    for _ in range(len(bank)):
        topic = rotation.choose_auto()
        assert topic.id not in seen
        seen.append(topic.id)
        rotation.mark_used(topic.id)
    assert len(seen) == len(bank)
    status = rotation.status()
    # Al usar el último tema del ciclo, el ciclo se reinicia solo.
    assert status["cycle"] == 2
    assert status["used_in_cycle"] == []
    assert status["remaining_in_cycle"] == len(bank)
    assert all(entry["uses"] == 1 for entry in status["history"].values())

    nxt = rotation.choose_auto()
    rotation.mark_used(nxt.id)
    assert rotation.status()["used_in_cycle"] == [nxt.id]


def test_rotation_prefers_least_used_and_persists(settings):
    bank = load_bank(settings.topics_path)
    state_path = settings.topic_state_path
    rotation = TopicRotation(state_path, bank, seed=7)
    first = rotation.choose_auto()
    rotation.mark_used(first.id)
    # Simula que el resto ya se usó más veces: debe preferir los de menos usos.
    state = json.loads(state_path.read_text(encoding="utf-8"))
    for t in bank:
        state["history"].setdefault(t.id, {"uses": 5, "last_used": "2026-01-01T00:00:00+00:00"})
    state["history"][first.id]["uses"] = 1
    state["used_in_cycle"] = [first.id]
    state_path.write_text(json.dumps(state), encoding="utf-8")
    counts = {t.id: int(state["history"][t.id]["uses"]) for t in bank if t.id != first.id}
    min_uses = min(counts.values())
    pool = {tid for tid, uses in counts.items() if uses == min_uses}
    # Todos los no usados tienen 5 usos, así que cualquiera del pool es válido; forzamos uno con menos.
    pick_id = next(iter(pool))
    state["history"][pick_id]["uses"] = 0
    state_path.write_text(json.dumps(state), encoding="utf-8")
    reloaded = TopicRotation(state_path, bank, seed=7)
    assert reloaded.choose_auto().id == pick_id
    assert reloaded.remaining() == len(bank) - 1


def test_long_selection_uses_rotation_and_fits_duration_range(settings):
    from shorts.pipeline import select_long_topics
    from shorts.script import estimate_story_seconds

    bank = load_bank(settings.topics_path)
    rotation = TopicRotation(settings.topic_state_path, bank, seed=3)
    chosen = select_long_topics(
        bank, rotation, target_seconds=settings.long_target_duration, max_seconds=settings.long_max_duration,
    )
    ids = [t.id for t in chosen]
    assert len(ids) == len(set(ids)) and len(ids) >= 20
    estimate = sum(estimate_story_seconds(t) for t in chosen)
    assert estimate >= settings.long_target_duration or len(chosen) == len(bank)
    # Con el banco actual el compilado estimado entra en el rango de 14 a 20 minutos.
    assert 840.0 <= estimate <= 1200.0
    assert settings.long_min_duration == 840.0 and settings.long_max_duration == 1200.0


def test_custom_topic_uses_editable_template(settings):
    topic = make_custom_topic("la fotosíntesis", settings.templates_path)
    assert topic.custom is True
    assert topic.id.startswith("custom-la-fotosintesis")
    assert "fotosíntesis" in topic.title
    assert 3 <= len(topic.ideas) <= 4
    for idea in topic.ideas:
        assert idea["visual"] in ALLOWED_VISUALS
        assert "{tema}" not in idea["text"] and "{Tema}" not in idea["text"]

    question = make_custom_topic("¿por qué el cielo es azul?", settings.templates_path)
    assert "??" not in question.title
    assert "¿por qué el cielo es azul?" not in question.title
    assert "«por qué el cielo es azul»" in question.title


def test_custom_topic_rejects_bad_input(settings):
    with pytest.raises(TopicError):
        make_custom_topic("x", settings.templates_path)
    with pytest.raises(TopicError):
        make_custom_topic("una frase muchísimo más larga que el límite permitido para un tema libre del canal", settings.templates_path)
