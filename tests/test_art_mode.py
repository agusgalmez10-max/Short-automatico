"""Pruebas del modo de arte fijo (stickman 2D dibujado por código) y de la voz."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from shorts import render
from shorts.config import Settings
from shorts.script import build_long_script
from shorts.topics import load_bank


def _fake_settings(tmp_path: Path) -> Settings:
    return Settings(root=tmp_path, output_dir=tmp_path / "output", state_dir=tmp_path / "state", logs_dir=tmp_path / "logs")


def _scene(kind: str = "idea", index: int = 1, duration: float = 4.0) -> SimpleNamespace:
    return SimpleNamespace(kind=kind, index=index, duration=duration, text="Texto de prueba.", visual="screen", label="Etiqueta", key="Dato")


def _scenes(kind_count: int, idea_count: int) -> list[SimpleNamespace]:
    scenes = [_scene("hook", 0)]
    scenes += [_scene("idea", i) for i in range(1, idea_count + 1)]
    scenes.append(_scene("outro", len(scenes)))
    return scenes[: kind_count]


def test_voice_settings(settings):
    assert settings.piper_voice == "es_MX-ald-medium"
    assert settings.tts_engine == "edge"
    assert settings.edge_voice == "es-AR-TomasNeural"


def test_all_videos_use_stickman_2d_art(settings):
    assert render.STICKMAN_CHARACTER == "Stickman"
    bank = load_bank(settings.topics_path)
    for topic in bank:
        scenes = _scenes(len(topic.ideas) + 2, len(topic.ideas))
        images, mode = render.art_for_render(settings, SimpleNamespace(topic_id=topic.id, extras={}), scenes)
        assert images == {}, topic.id
        assert mode == render.STICKMAN_ART_MODE == "stickman", topic.id


def test_fallback_to_2d_without_art(tmp_path):
    empty = _fake_settings(tmp_path)
    images, mode = render.art_for_render(empty, SimpleNamespace(topic_id="sin-arte", extras={}), _scenes(5, 3))
    assert images == {}
    assert mode == render.STICKMAN_ART_MODE == "stickman"


def test_long_compilation_uses_stickman_2d_art(settings):
    bank = load_bank(settings.topics_path)
    chosen = bank[:3]
    script = build_long_script(chosen)
    scenes = [_scene("hook", i) for i in range(len(script.scenes))]
    images, mode = render.art_for_render(settings, script, scenes)
    assert images == {}
    assert mode == render.STICKMAN_ART_MODE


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
        looped = player.frame(75)
        assert first is not None and first.size == (1080, 1920)
        assert later is not None and later.size == (1080, 1920)
        assert first.tobytes() != later.tobytes()
        assert looped is not None and looped.size == (1080, 1920)
    finally:
        player.close()
