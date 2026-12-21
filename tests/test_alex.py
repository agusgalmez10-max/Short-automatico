"""Pruebas del personaje Alex: imágenes por historia, render con imagen y voz fija."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from shorts import alex, render
from shorts.config import Settings
from shorts.scenes import ScenePainter
from shorts.script import build_long_script
from shorts.topics import load_bank


def _fake_settings(tmp_path: Path) -> Settings:
    return Settings(root=tmp_path, output_dir=tmp_path / "output", state_dir=tmp_path / "state", logs_dir=tmp_path / "logs")


def _scene(kind: str = "idea", index: int = 1, duration: float = 4.0) -> SimpleNamespace:
    return SimpleNamespace(kind=kind, index=index, duration=duration, text="Texto de prueba.", visual="screen", label="Etiqueta", key="Dato")


def test_scene_images_only_when_all_exist(tmp_path):
    settings = _fake_settings(tmp_path)
    folder = alex.topic_dir(settings, "historia-demo")
    folder.mkdir(parents=True)
    assert alex.scene_images(settings, "historia-demo", 2) == {}
    for index in range(2):
        Image.new("RGB", (90, 160), (120, 60, 30)).save(folder / alex.scene_file(index))
    images = alex.scene_images(settings, "historia-demo", 2)
    assert set(images) == {0, 1}
    assert all(path.is_file() for path in images.values())
    assert alex.scene_images(settings, "historia-demo", 3) == {}
    assert alex.scene_images(settings, "otra-historia", 2) == {}


def test_painter_renders_alex_image_with_motion(tmp_path, settings):
    path = tmp_path / "escena.png"
    img = Image.new("RGB", (300, 520), (30, 80, 160))
    for x in range(100, 200):
        for y in range(150, 300):
            img.putpixel((x, y), (220, 140, 60))
    img.save(path)
    painter = ScenePainter(
        _scene("idea", 1, 4.0), title="Título", brand="Bit Curioso", fonts_dir=settings.fonts_dir,
        theme_name="cosmos", total_scenes=5, seed=3, image_path=path,
    )
    frame_a = painter.render(0.0)
    frame_b = painter.render(3.5)
    assert frame_a.size == (1080, 1920)
    assert frame_b.size == (1080, 1920)
    # El zoom/paneo cambia la imagen entre el inicio y el final de la escena.
    assert frame_a.tobytes() != frame_b.tobytes()


def _scenes(kind_count: int, idea_count: int) -> list[SimpleNamespace]:
    scenes = [_scene("hook", 0)]
    scenes += [_scene("idea", i) for i in range(1, idea_count + 1)]
    scenes.append(_scene("outro", len(scenes)))
    return scenes[: kind_count]


def test_alex_voice_and_bank_art(settings):
    assert settings.piper_voice == "es_MX-ald-medium"
    assert settings.tts_engine == "edge"
    assert settings.edge_voice == "es-MX-JorgeNeural"
    assert alex.has_character(settings)
    bank = load_bank(settings.topics_path)
    with_own_art = [t for t in bank if alex.scene_images(settings, t.id, len(t.ideas) + 2)]
    assert with_own_art, "Al menos una historia del banco debe tener sus imágenes propias de Alex."
    for topic in with_own_art:
        assert len(alex.scene_images(settings, topic.id, len(topic.ideas) + 2)) == len(topic.ideas) + 2
    # Todas las historias del banco muestran a Nico (stickman 3D): arte propio o set genérico.
    for topic in bank:
        images, mode = alex.images_for_scenes(settings, topic.id, _scenes(len(topic.ideas) + 2, len(topic.ideas)))
        assert mode in ("historia", "stickman-generico"), topic.id
        assert set(images) == set(range(len(topic.ideas) + 2)), topic.id
        assert all(path.is_file() for path in images.values()), topic.id


def test_all_videos_use_alex_3d_art(settings):
    assert render.ART_CHARACTER_3D == "Nico"
    bank = load_bank(settings.topics_path)
    for topic in bank:
        scenes = _scenes(len(topic.ideas) + 2, len(topic.ideas))
        images, mode = render.art_for_render(settings, SimpleNamespace(topic_id=topic.id, extras={}), scenes)
        assert mode == render.ART_MODE_3D == "stickman-3d", topic.id
        assert set(images) == set(range(len(scenes))), topic.id
        assert all(path.is_file() for path in images.values()), topic.id


def test_fallback_to_stickman_without_3d_art(tmp_path):
    empty = _fake_settings(tmp_path)
    images, mode = render.art_for_render(empty, SimpleNamespace(topic_id="sin-arte", extras={}), _scenes(5, 3))
    assert images == {}
    assert mode == render.STICKMAN_ART_MODE == "stickman"


def test_long_compilation_uses_3d_art_per_story(settings):
    bank = load_bank(settings.topics_path)
    chosen = bank[:3]
    script = build_long_script(chosen)
    scenes = [_scene("hook", i) for i in range(len(script.scenes))]
    images, mode = render.art_for_render(settings, script, scenes)
    assert mode == render.ART_MODE_3D
    assert set(images) == set(range(len(script.scenes)))
    assert all(path.is_file() for path in images.values())


def test_generic_alex_set_covers_any_scene_list(settings):
    images, mode = alex.images_for_scenes(settings, "historia-sin-arte", _scenes(6, 4))
    assert mode == "stickman-generico"
    names = [path.name for path in images.values()]
    assert names[0] == "gancho.png" and names[-1] == "cierre.png"
    assert names[1:5] == ["idea_01.png", "idea_02.png", "idea_03.png", "idea_01.png"]
    with pytest.raises(KeyError):
        images[6]
