"""Pruebas de la miniatura 1280x720 de los videos largos y Shorts (v4)."""
from __future__ import annotations

from PIL import Image

from shorts.thumbnail import (
    COVER_STYLES, POSES, SCENES, THUMB_H, THUMB_W, _clean_title, _scene_plan,
    default_art_path, make_thumbnail,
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


def test_hay_once_portadas_de_estructura_distinta():
    assert len(COVER_STYLES) == 11 and len(set(COVER_STYLES)) == 11


def test_cada_video_recibe_una_portada_distinta():
    plans = [_scene_plan(f"run-{i}|tema-{i}|TITULO {i}") for i in range(300)]
    assert {p["style"] for p in plans} == set(COVER_STYLES)
    combos = {(p["style"], p["scene"], p["pose"], p["mirror"]) for p in plans}
    assert len(combos) >= 180


def test_scene_matches_the_topic():
    # Cada tema usa un objeto acorde (luna, agujero negro, astronautas, etc.).
    assert _scene_plan("vid|luna|LA LUNA DESAPARECE")["scene"] == "moon"
    assert _scene_plan("vid|por-que-hay-agujeros-negros|QUÉ SON LOS AGUJEROS NEGROS")["scene"] == "blackhole"
    assert _scene_plan("vid|astronautas|¿POR QUÉ FLOTAN LOS ASTRONAUTAS?")["scene"] == "orbit"
    assert _scene_plan("vid|por-que-saturno-tiene-anillos|SATURNO")["scene"] == "saturn"
    assert _scene_plan("vid|por-que-marte-es-rojo|MARTE")["scene"] == "planets"


def test_dos_miniaturas_del_mismo_tema_se_ven_distintas(settings, tmp_path):
    a = make_thumbnail(settings, title="La luna desaparece", out_path=tmp_path / "a.jpg", seed="run-1", topic_id="luna")
    b = make_thumbnail(settings, title="La luna desaparece", out_path=tmp_path / "b.jpg", seed="run-2", topic_id="luna")
    assert a.read_bytes() != b.read_bytes()


def test_cada_portada_se_dibuja_distinta(settings, tmp_path):
    # Una miniatura de cada estilo: todas pesan distinto y no se repiten bytes.
    files = []
    for i in range(len(COVER_STYLES)):
        out = tmp_path / f"{i}.jpg"
        make_thumbnail(settings, title=f"Historia espacial {i}", subtitle="Que nadie te contó", out_path=out,
                       seed=f"seed-{i}", topic_id=f"tema-{i}", variant=i)
        files.append(out.read_bytes())
    assert len(set(files)) == len(COVER_STYLES)


def test_short_y_largo_del_mismo_video_son_distintos(settings, tmp_path):
    a = make_thumbnail(settings, title="La luna desaparece", out_path=tmp_path / "short.jpg", seed="run-9",
                       topic_id="luna", layout="short")
    b = make_thumbnail(settings, title="La luna desaparece", out_path=tmp_path / "wide.jpg", seed="run-9",
                       topic_id="luna", layout="wide")
    assert a.read_bytes() != b.read_bytes()


def test_short_layout_is_1280x720_jpeg(settings, tmp_path):
    out = tmp_path / "short_thumbnail.jpg"
    path = make_thumbnail(settings, title="La luna desaparece", out_path=out, seed=5, topic_id="luna", layout="short")
    assert path == out and out.stat().st_size <= 2_000_000
    with Image.open(out) as img:
        assert img.format == "JPEG" and img.size == (THUMB_W, THUMB_H)
    assert _scene_plan("5|luna|LA LUNA DESAPARECE", layout="short")["layout"] == "short"


def test_titulos_sin_emojis_y_cortos_por_palabra():
    assert _clean_title("¿POR QUÉ BOSTEZAMOS? 🥱", 46) == "¿POR QUÉ BOSTEZAMOS?"
    assert _clean_title("LA LUNA DESAPARECE: LO QUE NADIE TE CUENTA (PARTE 1)", 46) == "LA LUNA DESAPARECE"
    corto = _clean_title("NADIE ME INVITÓ A LA FIESTA DE GRADUACIÓN Y ME ENCONTRARON LLORANDO", 40)
    assert len(corto) <= 41 and corto.endswith("…")
    assert "😴" not in _clean_title("¿POR QUÉ BOSTEZAMOS? 😴 #Shorts", 46)


def test_todos_los_objetos_y_poses_son_validos():
    assert len(SCENES) == 16 and len(POSES) == 6
    plans = [_scene_plan(f"run-{i}|x|TITULO {i}") for i in range(80)]
    assert all(p["scene"] in SCENES for p in plans)
    assert all(p["pose"] in POSES for p in plans)
