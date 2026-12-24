"""Pruebas de la miniatura 1280x720 de los videos largos."""
from __future__ import annotations

from PIL import Image

from shorts.thumbnail import (
    BG_STYLES, GROUND_STYLES, PLANET_KINDS, SCENES, STAGE_STYLES, THEME_KEYS, THUMB_H, THUMB_W, POSES,
    _scene_plan, default_art_path, make_thumbnail,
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


def test_scene_matches_the_topic():
    # Cada tema usa una escena acorde (luna, agujero negro, astronautas, etc.).
    assert _scene_plan("vid|luna|LA LUNA DESAPARECE")["scene"] == "moon"
    assert _scene_plan("vid|por-que-hay-agujeros-negros|QUÉ SON LOS AGUJEROS NEGROS")["scene"] == "blackhole"
    assert _scene_plan("vid|astronautas|¿POR QUÉ FLOTAN LOS ASTRONAUTAS?")["scene"] == "orbit"
    assert _scene_plan("vid|por-que-saturno-tiene-anillos|SATURNO")["scene"] == "saturn"
    assert _scene_plan("vid|por-que-marte-es-rojo|MARTE")["scene"] == "planets"


def test_no_scene_or_fondo_se_repite_en_40_videos():
    # 40 videos sin pista de tema: las escenas, poses y fondos salen variados.
    keys = [f"run-{i}|tema-{i}|TITULO {i}" for i in range(40)]
    plans = [_scene_plan(k) for k in keys]
    assert len({p["scene"] for p in plans}) >= 6
    assert len({p["pose"] for p in plans}) == len(POSES)
    assert all(p["scene"] in SCENES for p in plans)


def test_wide_thumbnail_can_put_the_text_on_either_side():
    sides = {_scene_plan(f"vid-{i}|x|TITULO {i}")["text_side"] for i in range(20)}
    assert sides == {"left", "right"}


def test_cada_video_arma_una_composicion_distinta():
    # Mismo tipo de escena (luna) pero cada video cambia fondo, suelo, encuadre y pose.
    plans = [_scene_plan(f"run-{i}|luna|LA LUNA DESAPARECE {i}") for i in range(16)]
    assert all(p["scene"] == "moon" for p in plans)
    combos = {(p["bg_style"], p["ground_style"], p["stage"], p["pose"]) for p in plans}
    assert len(combos) >= 13
    assert len({p["bg_style"] for p in plans}) >= 5
    assert len({p["ground_style"] for p in plans}) >= 3


def test_no_se_repiten_combinaciones_en_60_notas():
    plans = [_scene_plan(f"run-{i}|tema-{i}|TITULO {i}") for i in range(60)]
    combos = [(p["scene"], p["bg_style"], p["stage"], p["ground_style"], p["pose"], p["text_side"]) for p in plans]
    assert len(set(combos)) >= 54


def test_dos_miniaturas_del_mismo_tema_se_ven_distintas(settings, tmp_path):
    a = make_thumbnail(settings, title="La luna desaparece", out_path=tmp_path / "a.jpg", seed="run-1", topic_id="luna")
    b = make_thumbnail(settings, title="La luna desaparece", out_path=tmp_path / "b.jpg", seed="run-2", topic_id="luna")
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
