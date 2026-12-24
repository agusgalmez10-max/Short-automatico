"""Pruebas de la selección de videos del día: solo el más nuevo y solo con stickman 2D."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "publish_by_format", Path(__file__).resolve().parent.parent / "scripts" / "publish_by_format.py"
)
publish_by_format = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
_SPEC.loader.exec_module(publish_by_format)


def _make_run(root: Path, run_id: str, *, fmt: str, mode: str) -> Path:
    run_dir = root / "output" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    mp4 = run_dir / f"{run_id}.mp4"
    mp4.write_bytes(b"mp4")
    manifest = {
        "format": fmt,
        "run_id": run_id,
        "video": {"file": mp4.name},
        "art": {"mode": mode},
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return mp4


def test_only_latest_stickman_2d_short_is_selected(tmp_path):
    old_3d = _make_run(tmp_path, "2026-12-22_isla-3d", fmt="short", mode="imagenes-3d")
    old_2d = _make_run(tmp_path, "2026-12-23_viejo-2d", fmt="short", mode="stickman")
    new_2d = _make_run(tmp_path, "2026-12-24_nuevo-2d", fmt="short", mode="stickman")
    long_2d = _make_run(tmp_path, "2026-12-24_largo-2d", fmt="long", mode="stickman")

    assert old_3d not in publish_by_format.candidates("short", tmp_path)
    assert publish_by_format.candidates("short", tmp_path) == [old_2d, new_2d]
    assert publish_by_format.latest("short", tmp_path) == new_2d
    assert publish_by_format.latest("long", tmp_path) == long_2d


def test_no_candidates_returns_none(tmp_path):
    _make_run(tmp_path, "2026-12-22_solo-3d", fmt="short", mode="imagenes-3d")
    assert publish_by_format.latest("short", tmp_path) is None
