"""Pruebas del personaje Nico (3D animado), clips de video IA, render con clips y voz fija."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from shorts import alex, render
from shorts.ai_video import AiVideoError, PixVerseClient, clip_targets, generate_missing_clips
from shorts.config import Settings
from shorts.scenes import ScenePainter
from shorts.script import build_long_script
from shorts.topics import load_bank


def _fake_settings(tmp_path: Path) -> Settings:
    return Settings(root=tmp_path, output_dir=tmp_path / "output", state_dir=tmp_path / "state", logs_dir=tmp_path / "logs")


def _scene(kind: str = "idea", index: int = 1, duration: float = 4.0) -> SimpleNamespace:
    return SimpleNamespace(kind=kind, index=index, duration=duration, text="Texto de prueba.", visual="screen", label="Etiqueta", key="Dato")


def test_scene_images_lists_available_scenes(tmp_path):
    settings = _fake_settings(tmp_path)
    folder = alex.topic_dir(settings, "historia-demo")
    folder.mkdir(parents=True)
    assert alex.scene_images(settings, "historia-demo", 2) == {}
    for index in range(2):
        Image.new("RGB", (90, 160), (120, 60, 30)).save(folder / alex.scene_file(index))
    images = alex.scene_images(settings, "historia-demo", 2)
    assert set(images) == {0, 1}
    assert all(path.is_file() for path in images.values())
    assert set(alex.scene_images(settings, "historia-demo", 3)) == {0, 1}
    assert alex.scene_images(settings, "otra-historia", 2) == {}


def test_clips_take_priority_over_images(tmp_path):
    settings = _fake_settings(tmp_path)
    folder = alex.topic_dir(settings, "historia-demo")
    folder.mkdir(parents=True)
    for index in range(2):
        Image.new("RGB", (90, 160), (120, 60, 30)).save(folder / alex.scene_file(index))
    scenes = [{"kind": "hook"}, {"kind": "outro"}]
    # Con un solo clip (sin set genérico de clips) todavía se usan las imágenes 3D.
    (folder / alex.scene_clip(0)).write_bytes(b"mp4")
    art, mode = alex.art_for_scenes(settings, "historia-demo", scenes)
    assert mode == alex.MODE_IMAGE_TOPIC
    assert all(path.suffix == ".png" for path in art.values())
    # Con todos los clips de la historia, los clips animados ganan a las imágenes.
    (folder / alex.scene_clip(1)).write_bytes(b"mp4")
    art, mode = alex.art_for_scenes(settings, "historia-demo", scenes)
    assert mode == alex.MODE_VIDEO_TOPIC
    assert all(path.suffix == ".mp4" for path in art.values())


def test_painter_renders_nico_image_with_motion(tmp_path, settings):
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


def test_nico_voice_and_bank_art(settings):
    assert settings.piper_voice == "es_MX-ald-medium"
    assert settings.tts_engine == "edge"
    assert settings.edge_voice == "es-AR-TomasNeural"
    assert alex.has_character(settings)
    bank = load_bank(settings.topics_path)
    with_own_art = [t for t in bank if alex.scene_images(settings, t.id, len(t.ideas) + 2)]
    assert with_own_art, "Al menos una historia del banco debe tener sus propias imágenes 3D de Nico."
    valid = {alex.MODE_VIDEO_TOPIC, alex.MODE_VIDEO_GENERIC, alex.MODE_IMAGE_TOPIC, alex.MODE_IMAGE_GENERIC}
    # Todas las historias del banco muestran a Nico (3D animado o 3D en imágenes): arte propio o set genérico.
    for topic in bank:
        count = len(topic.ideas) + 2
        art, mode = alex.art_for_scenes(settings, topic.id, _scenes(count, len(topic.ideas)))
        assert mode in valid, topic.id
        assert set(art) == set(range(count)), topic.id
        assert all(path.is_file() for path in art.values()), topic.id
        assert all(path.suffix in (".mp4", ".png") for path in art.values()), topic.id


def test_all_videos_use_nico_3d_art(settings):
    assert render.ART_CHARACTER_3D == "Nico"
    assert render.ART_MODE_VIDEO == "video-ia"
    bank = load_bank(settings.topics_path)
    for topic in bank:
        scenes = _scenes(len(topic.ideas) + 2, len(topic.ideas))
        images, mode = render.art_for_render(settings, SimpleNamespace(topic_id=topic.id, extras={}), scenes)
        assert mode in (render.ART_MODE_VIDEO, render.ART_MODE_IMAGES), topic.id
        assert set(images) == set(range(len(scenes))), topic.id
        assert all(path.is_file() for path in images.values()), topic.id


def test_fallback_to_2d_without_art(tmp_path):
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
    assert mode in (render.ART_MODE_VIDEO, render.ART_MODE_IMAGES)
    assert set(images) == set(range(len(script.scenes)))
    assert all(path.is_file() for path in images.values())


def test_generic_set_covers_any_scene_list(settings):
    images, mode = alex.art_for_scenes(settings, "historia-sin-arte", _scenes(6, 4))
    assert mode in (alex.MODE_VIDEO_GENERIC, alex.MODE_IMAGE_GENERIC)
    names = [path.name for path in images.values()]
    suffixes = {path.suffix for path in images.values()}
    assert len(suffixes) == 1
    assert names[0].startswith("gancho") and names[-1].startswith("cierre")
    assert names[1:5] == ["idea_01" + next(iter(suffixes)), "idea_02" + next(iter(suffixes)), "idea_03" + next(iter(suffixes)), "idea_01" + next(iter(suffixes))]
    with pytest.raises(KeyError):
        images[6]


def test_clip_player_reads_and_loops_a_clip(tmp_path, settings):
    ffmpeg = settings.require_ffmpeg()
    clip = tmp_path / "clip.mp4"
    import subprocess

    proc = subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=270x480:rate=30:duration=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)],
        capture_output=True, text=True, timeout=60,
    )
    if proc.returncode != 0:
        pytest.skip(f"FFmpeg no pudo crear el clip de prueba: {proc.stderr[:200]}")
    player = render.ClipPlayer(clip, ffmpeg, 30, 1080, 1920)
    try:
        first = player.frame(0)
        later = player.frame(10)
        looped = player.frame(75)  # 2 s = 60 fotogramas; el clip se repite
        assert first is not None and first.size == (1080, 1920)
        assert later is not None and later.size == (1080, 1920)
        assert first.tobytes() != later.tobytes()
        assert looped is not None and looped.size == (1080, 1920)
    finally:
        player.close()


def test_ai_video_clip_targets_and_missing_key(tmp_path, settings):
    targets = clip_targets(settings, topic_ids=["fiesta-del-chico-rico"], include_generic=True)
    names = {image.relative_to(alex.alex_root(settings)).as_posix(): clip.name for image, clip in targets}
    assert names["generico/gancho.png"] == "gancho.mp4"
    assert names["fiesta-del-chico-rico/escena_01.png"] == "escena_01.mp4"
    empty = _fake_settings(tmp_path)
    with pytest.raises(AiVideoError):
        generate_missing_clips(empty, topic_ids=["x"])
    with pytest.raises(AiVideoError):
        PixVerseClient("")
