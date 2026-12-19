"""Pruebas de línea de tiempo, música CC0, verificación de MP4, voz, publicación y utilidades."""
from __future__ import annotations

import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from shorts.audio import build_voice_track
from shorts.history import HistoryStore
from shorts.music import generate_music, seed_from_text, write_music_license
from shorts.publish import Publisher, YouTubePublisher
from shorts.render import VerificationError, probe_media, render_final_video, verify_video
from shorts.script import LocalTemplateGenerator
from shorts.timeline import build_timeline, extend_last_scene
from shorts.topics import load_bank
from shorts.utils import atomic_write_json, read_json, retry_call, slugify
from shorts.voice import PiperVoice, TTSUnavailableError, wav_duration


# --------------------------------------------------------------------------- #
# Utilidades e historial
# --------------------------------------------------------------------------- #
def test_slugify_and_json_atomic(tmp_path):
    assert slugify("¿Por qué flota el hielo?") == "por-que-flota-el-hielo"
    assert slugify("Venus: ¡un día dura más que un año!") == "venus-un-dia-dura-mas-que-un-ano"
    assert slugify("!!!") == "video"
    target = tmp_path / "a" / "b.json"
    atomic_write_json(target, {"ok": True, "texto": "ñandú"})
    assert read_json(target) == {"ok": True, "texto": "ñandú"}


def test_retry_call_retries_and_then_raises():
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ValueError("fallo temporal")
        return "listo"

    assert retry_call(flaky, attempts=3, delay=0.0, label="prueba") == "listo"
    assert calls["n"] == 3

    calls["n"] = 0

    def always_fail():
        calls["n"] += 1
        raise RuntimeError("siempre falla")

    with pytest.raises(RuntimeError):
        retry_call(always_fail, attempts=3, delay=0.0, label="prueba")
    assert calls["n"] == 3


def test_history_upsert_updates_same_run(tmp_path):
    store = HistoryStore(tmp_path / "history.json")
    store.upsert({"run_id": "r1", "status": "running", "errors": []})
    store.upsert({"run_id": "r1", "status": "success", "errors": [], "duration_seconds": 31.2})
    store.upsert({"run_id": "r2", "status": "failed", "errors": ["x"]})
    entries = store.entries()
    assert [e["run_id"] for e in entries] == ["r2", "r1"]
    assert store.get("r1")["status"] == "success"
    assert store.get("r1")["updated_at"]


# --------------------------------------------------------------------------- #
# Voz
# --------------------------------------------------------------------------- #
def test_voice_missing_model_fails_loudly(tmp_path):
    voice = PiperVoice(tmp_path / "no-existe.onnx")
    with pytest.raises(TTSUnavailableError) as exc:
        voice.synthesize("Hola mundo.", tmp_path / "out.wav")
    assert "no existe.onnx" in str(exc.value) or "No se encontró" in str(exc.value)
    assert not (tmp_path / "out.wav").exists()


def test_wav_duration_rejects_invalid(tmp_path):
    assert wav_duration(tmp_path / "nada.wav") == 0.0


# --------------------------------------------------------------------------- #
# Línea de tiempo y audio
# --------------------------------------------------------------------------- #
def _write_silence_wav(path: Path, seconds: float, rate: int = 22050, amplitude: float = 0.0) -> None:
    import wave

    n = int(seconds * rate)
    t = np.arange(n) / rate
    data = (np.sin(2 * np.pi * 330 * t) * 32767 * amplitude).astype("<i2") if amplitude else np.zeros(n, dtype="<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(data.tobytes())


def test_timeline_respects_real_audio_and_frames(settings, tmp_path):
    bank = load_bank(settings.topics_path)
    script = LocalTemplateGenerator().generate(bank[0])
    paths, durations = [], []
    for i, text in enumerate(s.text for s in script.scenes):
        path = tmp_path / f"escena_{i}.wav"
        _write_silence_wav(path, 3.2 + i * 0.25, amplitude=0.2)
        paths.append(path)
        durations.append(wav_duration(path))
    tl = build_timeline(script.scenes, paths, durations, fps=30)
    assert tl.total_frames == sum(s.frames for s in tl.scenes)
    assert abs(tl.total_duration - tl.total_frames / 30) < 1e-9
    assert 20.0 <= tl.total_duration <= 40.0
    for s in tl.scenes:
        assert s.duration == s.frames / 30
        assert s.audio_start >= s.start + 0.4
        assert s.audio_end <= s.start + s.duration - 0.3 + 1e-6
        assert abs((s.audio_end - s.audio_start) - s.audio_duration) < 0.01
    short = extend_last_scene(tl, tl.total_duration + 1.0)
    assert short.total_duration >= tl.total_duration + 1.0
    assert short.scenes[-1].audio_start == tl.scenes[-1].audio_start
    # La pista de voz completa dura exactamente lo que el video y coloca cada escena en su sitio.
    track = build_voice_track(tl, tmp_path / "voz.wav")
    assert abs(wav_duration(track) - tl.total_duration) < 0.01


# --------------------------------------------------------------------------- #
# Música CC0
# --------------------------------------------------------------------------- #
def test_music_generation_license_and_duration(tmp_path):
    out = tmp_path / "musica.wav"
    meta = generate_music(4.25, out, seed=seed_from_text("venus-dia-largo"))
    assert out.is_file() and out.stat().st_size > 50_000
    assert meta["license"] == "CC0-1.0"
    assert meta["attribution_required"] is False
    assert meta["generator"] == "shorts.music"
    assert abs(meta["duration_seconds"] - 4.25) < 0.01
    lic = write_music_license(meta, tmp_path / "music_license.json")
    assert json.loads(lic.read_text(encoding="utf-8"))["license"] == "CC0-1.0"
    import wave

    with wave.open(str(out), "rb") as wav:
        assert wav.getnchannels() == 2
        assert wav.getframerate() == 48000
        assert wav.getsampwidth() == 2
        frames = wav.readframes(wav.getnframes())
    samples = np.frombuffer(frames, dtype="<i2").astype(np.float64) / 32768.0
    assert samples.size > 0 and np.isfinite(samples).all()
    rms = math.sqrt(float(np.mean(samples ** 2)))
    assert 0.01 < rms < 0.9  # hay música real, sin silencio ni saturación
    assert np.max(np.abs(samples)) <= 1.0


# --------------------------------------------------------------------------- #
# Verificación del MP4 (con datos de ffprobe simulados)
# --------------------------------------------------------------------------- #
def _probe(duration=31.2, width=1080, height=1920, fps="30/1", vcodec="h264", acodec="aac", pix="yuv420p", with_audio=True, audio_duration=None):
    streams = [{
        "codec_type": "video", "codec_name": vcodec, "width": width, "height": height,
        "avg_frame_rate": fps, "r_frame_rate": fps, "pix_fmt": pix, "profile": "High", "duration": str(duration),
    }]
    if with_audio:
        streams.append({
            "codec_type": "audio", "codec_name": acodec, "channels": 2, "sample_rate": "48000",
            "duration": str(audio_duration if audio_duration is not None else duration),
        })
    return {"format": {"duration": str(duration), "size": "2500000", "bit_rate": "600000", "format_name": "mov,mp4,m4a,3gp,3g2,mj2"}, "streams": streams}


def test_verify_video_accepts_valid_mp4(settings):
    summary = verify_video(_probe(), settings)
    assert summary["duration_seconds"] == 31.2
    assert (summary["width"], summary["height"]) == (1080, 1920)
    assert summary["fps"] == 30.0
    assert summary["video_codec"] == "h264" and summary["audio_codec"] == "aac"
    assert summary["has_audio"] is True


@pytest.mark.parametrize(
    "probe_kwargs, fragment",
    [
        ({"duration": 12.0}, "duración"),
        ({"duration": 41.5}, "duración"),
        ({"width": 720, "height": 1280}, "resolución"),
        ({"fps": "25/1"}, "fps"),
        ({"with_audio": False}, "audio"),
        ({"vcodec": "hevc"}, "h264"),
        ({"audio_duration": 0.0}, "audio"),
    ],
)
def test_verify_video_rejects_invalid_mp4(settings, probe_kwargs, fragment):
    with pytest.raises(VerificationError) as exc:
        verify_video(_probe(**probe_kwargs), settings)
    assert fragment in str(exc.value)


# --------------------------------------------------------------------------- #
# Publicación: interfaz común y cliente propio sin SDK de Google
# --------------------------------------------------------------------------- #
def test_youtube_publisher_implements_interface_with_own_rest_client():
    assert issubclass(YouTubePublisher, Publisher)
    import ast

    root = Path(__file__).resolve().parents[1]
    for rel in ("shorts/publish/youtube.py", "shorts/publish/service.py", "shorts/publish/http.py", "shorts/publish/metadata.py", "shorts/publish/registry.py"):
        source = (root / rel).read_text(encoding="utf-8")
        modules: list[str] = []
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                modules.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.append(node.module)
        assert all(not m.lower().startswith(("google", "googleapiclient", "google_auth")) for m in modules), (rel, modules)
    source = (root / "shorts/publish/youtube.py").read_text(encoding="utf-8")
    # Cliente REST propio: OAuth, sesión resumible y videos.list oficiales, sin SDK de Google.
    assert "https://oauth2.googleapis.com/token" in source
    assert "https://youtube.googleapis.com/upload/youtube/v3/videos" in source
    assert "https://youtube.googleapis.com/youtube/v3/videos" in source
    assert "uploadType" in source and "resumable" in source


# --------------------------------------------------------------------------- #
# End-to-end opcional (se ejecuta con SHORTS_RUN_E2E=1)
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(
    not __import__("os").environ.get("SHORTS_RUN_E2E") == "1",
    reason="Pipeline completo (lento). Actívalo con SHORTS_RUN_E2E=1 o usa: python -m shorts make --auto",
)
def test_full_pipeline_end_to_end(settings):
    from shorts.pipeline import make_video

    result = make_video(settings, auto=True, provider="local")
    video = Path(result["video_path"])
    assert video.is_file() and video.stat().st_size > 500_000
    summary = result["summary"]
    assert 20.0 <= summary["duration_seconds"] <= 40.0
    assert (summary["width"], summary["height"]) == (1080, 1920)
    assert summary["fps"] == 30.0
    assert summary["video_codec"] == "h264" and summary["audio_codec"] == "aac"
    assert summary["has_audio"] is True
    run_dir = Path(result["run_dir"])
    for name in ("guion.json", "timeline.json", "subtitles.srt", "music_license.json", "probe.json", "manifest.json"):
        assert (run_dir / name).is_file(), name
    # Segunda ejecución automática: no repite el tema y el historial guarda ambas.
    second = make_video(settings, auto=True, provider="local")
    assert second["entry"]["topic_id"] != result["entry"]["topic_id"]
    entries = HistoryStore(settings.history_path).entries()
    assert len(entries) == 2 and all(e["status"] == "success" for e in entries)
