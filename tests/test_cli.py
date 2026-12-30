"""Pruebas de la CLI: ayuda, listado de temas e historial en un directorio temporal."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from shorts.cli import build_parser, main

ROOT = Path(__file__).resolve().parents[1]


def _run_cli(args, tmp_path, extra_env=None):
    env = os.environ.copy()
    env.update({"SHORTS_STATE_DIR": str(tmp_path / "state"), "SHORTS_OUTPUT_DIR": str(tmp_path / "output"), "SHORTS_LOGS_DIR": str(tmp_path / "logs")})
    if extra_env:
        env.update(extra_env)
    return subprocess.run([sys.executable, "-m", "shorts", *args], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120)


def test_help_and_version():
    for args in (["--help"], ["make", "--help"], ["publish", "--help"], ["topics", "--help"], ["batch", "--help"], ["history", "--help"], ["doctor", "--help"]):
        proc = _run_cli(args, Path("/tmp"))
        assert proc.returncode == 0, proc.stderr
        assert "usage:" in proc.stdout.lower() or "uso:" in proc.stdout.lower()
    proc = _run_cli(["--version"], Path("/tmp"))
    assert proc.returncode == 0 and "bit-curioso-shorts" in proc.stdout


def test_make_requires_auto_or_topic():
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["make"])
    with pytest.raises(SystemExit):
        parser.parse_args(["make", "--auto", "--topic", "venus-dia-largo"])


def test_topics_json_lists_bank_and_rotation(tmp_path):
    proc = _run_cli(["topics", "--json"], tmp_path)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert len(data["topics"]) >= 20
    assert data["rotation"]["total_topics"] == len(data["topics"])
    assert data["rotation"]["cycle"] == 1
    ids = {t["id"] for t in data["topics"]}
    assert {"por-que-marte-es-rojo", "por-que-la-luna-cambia-de-forma", "por-que-hay-agujeros-negros"} <= ids


def test_history_empty_and_after_manual_record(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("SHORTS_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("SHORTS_OUTPUT_DIR", str(tmp_path / "output"))
    monkeypatch.setenv("SHORTS_LOGS_DIR", str(tmp_path / "logs"))
    proc = _run_cli(["history"], tmp_path)
    assert proc.returncode == 0 and "Sin ejecuciones" in proc.stdout
    state = tmp_path / "state"
    state.mkdir(parents=True, exist_ok=True)
    (state / "history.json").write_text(
        json.dumps({"version": 1, "entries": [{"run_id": "2026-01-01_demo", "status": "failed", "errors": ["fallo de prueba"], "video_path": None, "title": "Demo"}]}),
        encoding="utf-8",
    )
    rc = main(["history"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "2026-01-01_demo" in out and "FAILED" in out
    assert "fallo de prueba" in out


def test_topics_text_output(tmp_path):
    proc = _run_cli(["topics"], tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "Banco local: 37 temas" in proc.stdout
    assert "por-que-marte-es-rojo" in proc.stdout
    assert "por-que-marte-tiene-dos-lunas" in proc.stdout


def test_publish_parser_accepts_visibility_and_schedule():
    parser = build_parser()
    args = parser.parse_args(["publish", "--video", "output/x/y.mp4", "--visibility", "private", "--publish-at", "2026-12-20T15:00:00Z"])
    assert args.command == "publish" and args.visibility == "private" and args.publish_at == "2026-12-20T15:00:00Z"
    make = parser.parse_args(["make", "--auto", "--publish", "--visibility", "unlisted"])
    assert make.publish is True and make.visibility == "unlisted"
    assert parser.parse_args(["make", "--auto"]).publish is False
    long_make = parser.parse_args(["make", "--auto", "--long", "--publish"])
    assert long_make.long is True and long_make.auto is True and long_make.publish is True
    with pytest.raises(SystemExit):
        parser.parse_args(["publish", "--video", "x.mp4", "--visibility", "oculto"])


def test_publish_without_credentials_fails_clearly_and_records_failure(tmp_path):
    video = tmp_path / "output" / "2026-12-19_demo" / "2026-12-19_demo.mp4"
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"demo" * 200)
    (video.parent / "manifest.json").write_text(
        json.dumps({"run_id": video.parent.name, "topic": {"id": "demo", "title": "Demo", "subject": "Demo", "category": "ciencia"},
                    "script": {"title": "Demo", "category": "ciencia", "full_text": "Texto de prueba."}}),
        encoding="utf-8",
    )
    env = {"GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": "", "YOUTUBE_REFRESH_TOKEN": ""}
    proc = _run_cli(["publish", "--video", str(video)], tmp_path, extra_env=env)
    assert proc.returncode == 1
    assert "GOOGLE_CLIENT_ID" in proc.stderr and "YOUTUBE_REFRESH_TOKEN" in proc.stderr
    assert "youtube.status='failed'" in proc.stderr
    proc_hist = _run_cli(["history", "--json"], tmp_path, extra_env=env)
    entries = json.loads(proc_hist.stdout)
    assert entries and entries[0]["youtube"]["status"] == "failed"
    assert "GOOGLE_CLIENT_ID" in entries[0]["youtube"]["error"]
    proc_txt = _run_cli(["history"], tmp_path, extra_env=env)
    assert "youtube: FAILED" in proc_txt.stdout


def test_publish_missing_video_fails_clearly(tmp_path):
    env = {"GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": "", "YOUTUBE_REFRESH_TOKEN": ""}
    proc = _run_cli(["publish", "--video", str(tmp_path / "no-existe.mp4")], tmp_path, extra_env=env)
    assert proc.returncode == 1
    assert "No existe el video" in proc.stderr


def test_doctor_without_publication_credentials_is_warning_not_failure(tmp_path):
    env = {"GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": "", "YOUTUBE_REFRESH_TOKEN": ""}
    proc = _run_cli(["doctor"], tmp_path, extra_env=env)
    # Las comprobaciones obligatorias no deben fallar por publicar (puede faltar FFmpeg en otro entorno, pero aquí existe).
    assert "Publicación YouTube" in proc.stdout
    assert "GOOGLE_CLIENT_ID" in proc.stdout
    if "[OK]   FFmpeg" in proc.stdout and "[OK]   Voz Piper" in proc.stdout:
        assert proc.returncode == 0, proc.stdout
