"""Pruebas de la miniatura 1280x720 de los videos largos."""
from __future__ import annotations

from PIL import Image

from shorts.thumbnail import (
    PLANET_KINDS, THEME_KEYS, THUMB_H, THUMB_W, POSES, _scene_plan, default_art_path, make_thumbnail,
)


def test_thumbnail_is_valid_1280x720_jpeg(settings, tmp_path):
    out = tmp_path / "thumbnail.jpg"
    path = make_thumbnail(
        settings, title="33 historias con giro final", subtitle="que te van a sorprender", out_path=out,
    )
    assert path == out and out.is_file()
    assert out.stat().st_size <= 2_000_000
    with Image.open(out) as img:
        assert img.format == "JPEG" and img.size == (THUMB_W, THUMB_H)


def test_thumbnail_falls_back_without_art(settings, tmp_path):
    out = tmp_path / "thumbnail.jpg"
    make_thumbnail(settings, title="Historia increíble", art_path=tmp_path / "no-existe.png", out_path=out)
    with Image.open(out) as img:
        assert img.size == (THUMB_W, THUMB_H)


def test_thumbnail_uses_stickman_2d_without_external_art(settings):
    # El canal dibuja stickman 2D por código: no usa imágenes 3D ni personas.
    assert default_art_path(settings) is None


def test_each_thumbnail_gets_a_different_scene():
    # Con temas, planetas y poses variados, cada miniatura es original.
    plans = [_scene_plan(f"run-{i}|tema-{i}|TITULO {i}") for i in range(40)]
    assert len({p["theme_key"] for p in plans}) >= 3
    assert len({p["kind"] for p in plans}) >= 5
    assert len({p["pose"] for p in plans}) >= 3
    assert len({p["planet"] for p in plans}) >= 4
    assert any(p["ground"] for p in plans) and any(not p["ground"] for p in plans)
    assert THEME_KEYS and PLANET_KINDS and POSES


def test_two_thumbnails_look_different(settings, tmp_path):
    a = make_thumbnail(settings, title="La luna desaparece", out_path=tmp_path / "a.jpg", seed=1, topic_id="luna")
    b = make_thumbnail(settings, title="Viaje al agujero negro", out_path=tmp_path / "b.jpg", seed=2, topic_id="agujero")
    assert a.read_bytes() != b.read_bytes()


def test_short_layout_is_1280x720_jpeg_and_centered(settings, tmp_path):
    out = tmp_path / "short_thumbnail.jpg"
    path = make_thumbnail(settings, title="La luna desaparece", out_path=out, seed=5, topic_id="luna", layout="short")
    assert path == out and out.stat().st_size <= 2_000_000
    with Image.open(out) as img:
        assert img.format == "JPEG" and img.size == (THUMB_W, THUMB_H)
    plan = _scene_plan("5|luna|LA LUNA DESAPARECE", layout="short")
    assert 400 <= plan["stickman_cx"] <= 880
    assert 380 <= plan["cx"] <= 880
