"""Pruebas de la miniatura 1280x720 de los videos largos."""
from __future__ import annotations

from PIL import Image

from shorts.thumbnail import THUMB_H, THUMB_W, default_art_path, make_thumbnail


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
