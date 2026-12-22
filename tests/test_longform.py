"""Pruebas del video largo de un solo tema (historias largas en capítulos)."""
from __future__ import annotations

from pathlib import Path

import pytest

from shorts.config import Settings
from shorts.longform import (
    LongStoryError,
    LongStoryRotation,
    build_story_script,
    estimate_story_duration,
    load_long_stories,
    split_chapter_scenes,
    validate_long_story,
)


def test_bank_has_single_topic_stories_that_fit_long_duration(settings):
    stories = load_long_stories(settings.long_stories_path)
    assert len(stories) >= 3
    ids = [s.id for s in stories]
    assert "agujero-negro-cerca-tierra" in ids
    for story in stories:
        script = build_story_script(story)
        assert story.word_count == script.word_count
        assert len(story.chapters) >= 10
        assert script.scenes[0].kind == "hook" and script.scenes[-1].kind == "outro"
        assert all(s.kind == "idea" for s in script.scenes[1:-1])
        assert script.closing.lower().find("sígueme") >= 0 or script.closing.lower().find("sigueme") >= 0
        estimated = estimate_story_duration(script)
        assert settings.long_min_duration < estimated < settings.long_max_duration
        assert script.extras.get("story_id") == story.id
        assert "topics" not in script.extras
        # Cada escena es corta para la voz y los subtítulos.
        for scene in script.scenes:
            assert len(scene.text.split()) <= 60


def test_split_chapter_scenes_respects_sentences_and_length():
    text = " ".join(f"Esta es la oración número {i} de la prueba." for i in range(1, 15))
    chunks = split_chapter_scenes(text, target_words=12, max_words=20)
    assert len(chunks) > 1
    assert " ".join(chunks) == text
    for chunk in chunks:
        assert chunk.endswith(".")
        assert len(chunk.split()) <= 20


def test_invalid_story_is_rejected():
    with pytest.raises(LongStoryError):
        validate_long_story({"id": "x", "category": "suspenso", "subject": "S", "title": "T", "hook": "H", "closing": "C", "chapters": [{"text": "uno"}]})
    with pytest.raises(LongStoryError):
        validate_long_story(
            {"id": "x", "category": "suspenso", "subject": "S", "title": "T", "hook": "H", "closing": "C",
             "chapters": [{"text": "uno", "visual": "inventado"}, {"text": "dos"}, {"text": "tres"}]}
        )


def test_long_story_rotation_uses_each_story_before_repeating(tmp_path):
    stories = load_long_stories(Settings.from_env().long_stories_path)
    rotation = LongStoryRotation(tmp_path / "long_stories.json", stories, seed=7)
    first_cycle = []
    for _ in range(len(stories)):
        chosen = rotation.choose()
        first_cycle.append(chosen.id)
        rotation.mark_used(chosen.id)
    assert sorted(first_cycle) == sorted(s.id for s in stories)
    status = rotation.status()
    assert status["used_in_cycle"] == [] and status["remaining_in_cycle"] == len(stories)
    second = rotation.choose()
    assert second.id in {s.id for s in stories}
    assert all(int(status["history"][sid]["uses"]) == 1 for sid in first_cycle)


def test_long_story_script_uses_generic_nico_art(settings):
    from shorts.render import art_for_render

    story = load_long_stories(settings.long_stories_path)[0]
    script = build_story_script(story)
    art, mode = art_for_render(settings, script, script.scenes)
    assert mode != "stickman"
    assert len(art) == len(script.scenes)
