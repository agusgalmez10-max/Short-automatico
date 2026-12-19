"""Pruebas del personaje Alex: imágenes por historia, render con imagen y voz fija."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from shorts import alex
from shorts.config import Settings
from shorts.scenes import ScenePainter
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


def test_alex_voice_and_bank_art(settings):
    assert settings.piper_voice == "es_MX-ald-medium"
    assert alex.has_character(settings)
    bank = load_bank(settings.topics_path)
    with_art = [t for t in bank if alex.scene_images(settings, t.id, len(t.ideas) + 2)]
    assert with_art, "Al menos una historia del banco debe tener sus imágenes de Alex."
    for topic in with_art:
        assert len(alex.scene_images(settings, topic.id, len(topic.ideas) + 2)) == len(topic.ideas) + 2
