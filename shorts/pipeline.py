"""Orquestador del pipeline completo (FASE 1): tema -> guion -> voz -> subtítulos -> música -> render -> MP4."""
from __future__ import annotations

import logging
import random
import re
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

from . import __version__
from .audio import build_voice_track, mix_audio
from .config import Settings
from .history import HistoryStore
from .longform import LongStoryRotation, build_story_script, load_long_stories
from .music import generate_music, seed_from_text, write_music_license
from .render import (
    ART_CHARACTER_3D, RenderError, STICKMAN_ART_MODE, STICKMAN_CHARACTER,
    VerificationError, art_for_render, render_final_video,
)
from .script import VideoScript, build_long_script, estimate_story_seconds, generate_script
from .subtitles import build_cues, write_srt
from .timeline import Timeline, build_timeline, extend_last_scene
from .topics import Topic, TopicRotation, get_topic, load_bank, make_custom_topic
from .utils import (
    ShortsError, atomic_write_json, now_iso, read_json, retry_call, run_command, slugify, today_str,
    unique_directory,
)
from .voice import TTSUnavailableError, make_voice, wav_duration, wav_params


class PipelineError(ShortsError):
    """Falló una etapa del pipeline; el historial guarda el motivo."""


def _rel(settings: Settings, path: Path | str | None) -> str | None:
    if path is None:
        return None
    try:
        return str(Path(path).resolve().relative_to(settings.root))
    except ValueError:
        return str(path)


def _log(settings: Settings, logger: logging.Logger | None) -> logging.Logger:
    return logger or logging.getLogger("shorts")


def _synthesize_timeline(
    settings: Settings,
    script: VideoScript,
    voice: Any,
    run_dir: Path,
    scale: float,
    log: logging.Logger,
) -> Timeline:
    paths: list[Path] = []
    durations: list[float] = []
    for scene in script.scenes:
        wav_path = run_dir / "audio" / f"escena_{scene.index:02d}.wav"
        duration = retry_call(
            lambda s=scene, p=wav_path: voice.synthesize(s.text, p, length_scale=scale),
            attempts=max(1, int(settings.retries)), delay=settings.retry_delay,
            label=f"Síntesis de voz (escena {scene.index + 1}/{len(script.scenes)})", logger=log,
            retry_on=(TTSUnavailableError, OSError),
        )
        paths.append(wav_path)
        durations.append(float(duration))
        log.info("  Voz escena %d/%d: %.2f s", scene.index + 1, len(script.scenes), duration)
    return build_timeline(script.scenes, paths, durations, fps=settings.fps, length_scale=scale)


def _speed_up_timeline(
    settings: Settings, timeline: Timeline, factor: float, run_dir: Path, log: logging.Logger
) -> Timeline:
    """Último recurso si el guion excede los 40 s: acelera cada escena con atempo y reconstruye la línea de tiempo."""
    ffmpeg = settings.require_ffmpeg()
    scene_lines = []
    for scene in timeline.scenes:
        scene_lines.append(
            type("L", (), {"kind": scene.kind, "text": scene.text, "visual": scene.visual, "label": scene.label, "key": scene.key, "title": getattr(scene, "title", "")})()
        )
    paths: list[Path] = []
    durations: list[float] = []
    for scene in timeline.scenes:
        rate, _, _ = wav_params(scene.audio_path)
        out = scene.audio_path.with_name(scene.audio_path.stem + "_acelerado.wav")
        run_command(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(scene.audio_path),
             "-filter:a", f"atempo={factor:.4f}", "-ar", str(rate), "-ac", "1", "-c:a", "pcm_s16le", str(out)],
            logger=log,
        )
        paths.append(out)
        durations.append(wav_duration(out))
    log.warning("Audio acelerado x%.3f para entrar en el límite de duración.", factor)
    return build_timeline(scene_lines, paths, durations, fps=settings.fps, length_scale=timeline.tts_length_scale)


def _check_audio_signal(settings: Settings, video_path: Path, log: logging.Logger) -> float | None:
    """Comprueba con FFmpeg que la pista de audio del MP4 tiene señal real (no silencio)."""
    ffmpeg = settings.require_ffmpeg()
    proc = run_command([ffmpeg, "-hide_banner", "-nostats", "-i", str(video_path), "-map", "0:a:0", "-af", "volumedetect", "-f", "null", "-"])
    match = re.search(r"mean_volume:\s*(-?[\d.]+|-inf)\s*dB", proc.stderr or "")
    if not match:
        log.warning("No se pudo medir el volumen medio del MP4; ffprobe ya confirmó la pista de audio.")
        return None
    value = match.group(1)
    if value == "-inf" or float(value) < -55.0:
        raise VerificationError(f"La pista de audio del MP4 es silenciosa (volumen medio {value} dB).")
    return float(value)


def _build_entry(
    settings: Settings, *, run_id: str, run_dir: Path, mode: str, topic: Topic, status: str,
) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "finished_at": None,
        "status": status,
        "mode": mode,
        "topic_id": topic.id,
        "topic": topic.subject,
        "category": topic.category,
        "title": topic.title,
        "video_path": None,
        "run_dir": _rel(settings, run_dir),
        "duration_seconds": None,
        "script": None,
        "generator": None,
        "tts": None,
        "music_license": None,
        "subtitles_path": None,
        "verification": None,
        "errors": [],
        "app_version": __version__,
    }


def make_video(
    settings: Settings,
    *,
    auto: bool = False,
    topic_arg: str | None = None,
    provider: str = "auto",
    logger: logging.Logger | None = None,
    topic_override: Any = None,
    script_override: Any = None,
) -> dict[str, Any]:
    """Ejecuta el pipeline completo y devuelve el resultado. Registra éxito o fracaso en state/history.json."""
    log = _log(settings, logger)
    if topic_override is None:
        if auto and topic_arg:
            raise PipelineError("Usa --auto o --topic, no ambos a la vez.")
        if not auto and not topic_arg:
            raise PipelineError("Debes indicar --auto o --topic '<id o frase>'.")
    settings.ensure_dirs()

    bank = load_bank(settings.topics_path)
    rotation = TopicRotation(settings.topic_state_path, bank)
    if topic_override is not None:
        topic = topic_override
        mode = "teaser"
    elif auto:
        topic = rotation.choose_auto()
        mode = "auto"
    else:
        found = get_topic(str(topic_arg).strip(), bank)
        topic = found if found is not None else make_custom_topic(str(topic_arg), settings.templates_path)
        mode = "topic"

    slug = slugify(topic.id if not topic.custom else topic.subject, 44)
    run_dir = unique_directory(Path(settings.output_dir), f"{today_str()}_{slug}")
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "audio").mkdir(parents=True, exist_ok=True)
    (run_dir / "render").mkdir(parents=True, exist_ok=True)
    run_id = run_dir.name
    video_name = f"{run_id}.mp4"
    final_path = run_dir / video_name

    history = HistoryStore(settings.history_path)
    entry = _build_entry(settings, run_id=run_id, run_dir=run_dir, mode=mode, topic=topic, status="running")
    entry["title"] = topic.title
    history.upsert(entry)
    log.info("=== Inicio %s | tema: %s (%s) | modo: %s ===", run_id, topic.id, topic.subject, mode)

    try:
        # 1) Guion original -------------------------------------------------
        if script_override is not None:
            script = script_override
        else:
            script = generate_script(topic, settings, provider=provider, logger=log)
        script_doc = {
            "topic": topic.to_dict(),
            "script": script.to_dict(),
            "saved_at": now_iso(),
        }
        atomic_write_json(run_dir / "guion.json", script_doc)
        entry.update({"script": script.to_dict(), "generator": script.generator, "title": script.title})
        log.info("Guion: «%s» (%d palabras, %d escenas, generador=%s).", script.title, script.word_count, len(script.scenes), script.generator)

        # 2) Voz de narración (Edge neural con respaldo Piper; falla si ninguna está) --
        voice = make_voice(settings, logger=log)
        voice.check_available()
        log.info("Voz: %s (%s).", voice.voice_name, voice.describe()["language"])
        length_scale = float(settings.tts_length_scale)
        timeline = _synthesize_timeline(settings, script, voice, run_dir, length_scale, log)

        # Ajuste automático de duración: si queda fuera de 20-40 s, re-sintetiza con otra velocidad.
        for _ in range(3):
            total = timeline.total_duration
            if (settings.min_duration + 0.6) <= total <= (settings.max_duration - 0.6):
                break
            target_narration = max(12.0, min(34.0, settings.target_duration - timeline.overhead))
            factor = target_narration / max(timeline.narration_duration, 0.1)
            new_scale = max(0.80, min(1.28, length_scale * factor))
            if abs(new_scale - length_scale) < 0.025:
                break
            log.warning("Duración %.1f s fuera del rango objetivo; re-sintetizo voz con length_scale=%.2f.", total, new_scale)
            length_scale = new_scale
            timeline = _synthesize_timeline(settings, script, voice, run_dir, length_scale, log)

        if timeline.total_duration < settings.min_duration + 0.25:
            timeline = extend_last_scene(timeline, settings.min_duration + 0.5)
            log.info("Escena final alargada para superar el mínimo de 20 s: %.2f s.", timeline.total_duration)
        if timeline.total_duration > settings.max_duration - 0.25:
            factor = timeline.total_duration / (settings.max_duration - 0.8)
            if factor > 1.35:
                raise PipelineError(
                    f"El guion es demasiado largo incluso acelerando la voz ({timeline.total_duration:.1f} s). "
                    "Acorta el texto o usa las plantillas locales."
                )
            timeline = _speed_up_timeline(settings, timeline, factor, run_dir, log)
        if not (settings.min_duration <= timeline.total_duration <= settings.max_duration):
            raise PipelineError(f"La duración planificada ({timeline.total_duration:.2f} s) queda fuera de 20-40 s.")
        log.info("Duración planificada: %.2f s (%d fotogramas), voz: %.2f s, length_scale=%.3f.", timeline.total_duration, timeline.total_frames, timeline.narration_duration, timeline.tts_length_scale)

        # 3) Subtítulos a partir de la duración real del audio -----------------
        cues = build_cues(timeline.scenes)
        if not cues:
            raise PipelineError("No se pudieron generar subtítulos.")
        srt_path = write_srt(cues, run_dir / "subtitles.srt")
        entry["subtitles_path"] = _rel(settings, srt_path)
        log.info("Subtítulos: %d frases sincronizadas (%s).", len(cues), srt_path.name)

        # 4) Música libre generada por código + mezcla -------------------------
        voice_track = build_voice_track(timeline, run_dir / "audio" / "voz_completa.wav")
        music_wav = run_dir / "audio" / "musica.wav"
        music_meta = retry_call(
            lambda: generate_music(timeline.total_duration, music_wav, seed=seed_from_text(topic.id + "|" + script.title)),
            attempts=max(1, int(settings.retries)), delay=settings.retry_delay, label="Generación de música", logger=log,
        )
        write_music_license(music_meta, run_dir / "music_license.json")
        entry["music_license"] = {"license": music_meta["license"], "title": music_meta["title"], "source": music_meta["source"]}
        audio_wav = mix_audio(settings, voice_track, music_wav, run_dir / "audio" / "audio_final.wav", timeline.total_duration, logger=log)
        log.info("Audio mezclado (música %s, volumen %.2f).", music_meta["license"], settings.music_volume)

        # 5) Línea de tiempo y voz en disco -----------------------------------
        timeline_doc = timeline.to_dict(run_dir)
        timeline_doc["voice"] = voice.describe()
        timeline_doc["captions"] = [c.to_dict() for c in cues]
        timeline_doc["music"] = music_meta
        atomic_write_json(run_dir / "timeline.json", timeline_doc)
        entry["tts"] = voice.describe()

        # 6) Arte: stickman 2D dibujado por código (sin imágenes 3D ni personas).
        log.info("Arte: stickman 2D dibujado por código.")
        # 6) Render + unión + verificación ------------------------------------
        render_result = render_final_video(
            settings, timeline, script, cues, audio_wav,
            silent_path=run_dir / "render" / "video_silencioso.mp4", final_path=final_path,
            seed=seed_from_text(topic.id), logger=log,
        )
        summary = dict(render_result["summary"])
        mean_volume = _check_audio_signal(settings, final_path, log)
        if mean_volume is not None:
            summary["audio_mean_volume_db"] = round(mean_volume, 2)
            log.info("Señal de audio confirmada: volumen medio %.1f dB.", mean_volume)
        atomic_write_json(run_dir / "probe.json", render_result["probe"])

        # 7) Registro de rotación e historial ---------------------------------
        if not topic.custom and get_topic(topic.id, bank) is not None:
            rotation.mark_used(topic.id)
        finished = now_iso()
        entry.update(
            {
                "status": "success",
                "finished_at": finished,
                "video_path": _rel(settings, final_path),
                "run_dir": _rel(settings, run_dir),
                "title": script.title,
                "topic": topic.subject,
                "duration_seconds": summary["duration_seconds"],
                "verification": summary,
                "errors": [],
            }
        )
        history.upsert(entry)
        # Miniatura personalizada del Short: stickman 2D centrado + título grande.
        thumb_name = "thumbnail.jpg"
        try:
            from .thumbnail import make_thumbnail

            short_title = re.sub(r"\s*#Shorts\s*$", "", script.title, flags=re.IGNORECASE).strip() or script.title
            make_thumbnail(
                settings, title=short_title, out_path=run_dir / thumb_name, layout="short",
                seed=run_id, topic_id=topic.id,
            )
            log.info("Miniatura lista: %s.", thumb_name)
        except Exception as exc:  # la miniatura es opcional: no frena la publicación
            log.warning("No se pudo crear la miniatura: %s.", exc)
            thumb_name = ""
        art_images, art_mode = art_for_render(settings, script, timeline.scenes)
        art_character = ART_CHARACTER_3D if art_mode != STICKMAN_ART_MODE else STICKMAN_CHARACTER
        manifest = {
            "app_version": __version__,
            "run_id": run_id,
            "finished_at": finished,
            "mode": mode,
            "format": "short",
            "video": {"file": video_name, "path": str(final_path), "verification": summary},
            "art": {
                "character": art_character,
                "mode": art_mode,
                "images": [_rel(settings, path) for path in art_images.values()],
            },
            "topic": topic.to_dict(),
            "script": script.to_dict(),
            "timeline": timeline_doc,
            "subtitles": {"srt": "subtitles.srt", "count": len(cues), "cues": [c.to_dict() for c in cues]},
            "audio": {
                "voice_wav": "audio/voz_completa.wav",
                "music_wav": "audio/musica.wav",
                "mixed_wav": "audio/audio_final.wav",
                "music": music_meta,
                "tts": voice.describe(),
            },
            "files": {
                "guion": "guion.json", "timeline": "timeline.json", "probe": "probe.json",
                "music_license": "music_license.json", "subtitles": "subtitles.srt",
                "silent_video": "render/video_silencioso.mp4",
                **({"thumbnail": thumb_name} if thumb_name else {}),
            },
            "publish": {"status": "pending", "phase": 2},
        }
        atomic_write_json(run_dir / "manifest.json", manifest)
        log.info("=== Éxito %s | %s | %.2f s | %s ===", run_id, script.title, summary["duration_seconds"], _rel(settings, final_path))
        return {
            "entry": entry,
            "summary": summary,
            "video_path": str(final_path),
            "run_dir": str(run_dir),
            "title": script.title,
            "duration": summary["duration_seconds"],
            "topic": topic.subject,
        }
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        entry.update({"status": "failed", "finished_at": now_iso(), "errors": [message]})
        try:
            history.upsert(entry)
        except Exception:  # pragma: no cover - proteger el error original
            log.exception("No se pudo actualizar el historial.")
        log.error("Fallo en %s: %s", run_id, message)
        if isinstance(exc, KeyboardInterrupt):
            raise
        if isinstance(exc, PipelineError):
            raise
        raise PipelineError(f"No se pudo generar el video ({run_id}): {exc}") from exc


def make_teaser_video(
    settings: Settings,
    *,
    story_id: str,
    teaser_index: int = 0,
    logger: logging.Logger | None = None,
) -> dict[str, Any]:
    """Genera un Short avance de una historia larga del banco."""
    log = _log(settings, logger)
    from .longform import build_teaser_scripts, get_long_story, load_long_stories

    stories = load_long_stories(settings.long_stories_path)
    story = get_long_story(story_id, stories)
    if story is None:
        raise PipelineError(f"No existe la historia larga '{story_id}'.")
    scripts = build_teaser_scripts(story)
    if not scripts:
        raise PipelineError(f"No se pudieron generar avances para '{story_id}'.")
    idx = max(0, min(teaser_index, len(scripts) - 1))
    script = scripts[idx]
    # Topic derivado del guion (custom) para el registro.
    topic = Topic(
        id=script.topic_id, category=story.category, subject=story.subject,
        title=script.title, hook=script.hook, ideas=[], closing=script.closing,
        custom=True, source="teaser",
    )
    log.info("Generando Short avance %d/%d de '%s'.", idx + 1, len(scripts), story.subject)
    return make_video(
        settings, topic_override=topic, script_override=script, logger=logger,
    )


def select_long_topics(
    bank: list[Topic], rotation: TopicRotation, *, target_seconds: float, max_seconds: float,
) -> list[Topic]:
    """Elige las historias del video largo: primero las menos usadas en la rotación, en orden al azar."""
    state = rotation.load_state()
    used = set(state.get("used_in_cycle", []))
    history = state.get("history", {}) if isinstance(state.get("history", {}), dict) else {}
    rng = random.Random()

    def priority(topic: Topic) -> tuple[int, int, str, float]:
        entry = history.get(topic.id) if isinstance(history.get(topic.id), dict) else {}
        return (
            1 if topic.id in used else 0,
            int(entry.get("uses", 0) or 0),
            str(entry.get("last_used") or ""),
            rng.random(),
        )

    chosen: list[Topic] = []
    estimate = 0.0
    for topic in sorted(bank, key=priority):
        add = estimate_story_seconds(topic)
        if chosen and estimate + add + 1.5 > max_seconds - 15.0:
            continue
        chosen.append(topic)
        estimate += add
        if estimate >= target_seconds:
            break
    if not chosen:
        raise PipelineError("El banco de historias está vacío; no se puede armar el video largo.")
    return chosen


def make_long_video(settings: Settings, *, logger: logging.Logger | None = None) -> dict[str, Any]:
    """Genera el video largo diario (14-20 min): una historia completa de un solo tema (con stickman 2D)."""
    log = _log(settings, logger)
    settings.ensure_dirs()
    stories = load_long_stories(settings.long_stories_path)
    rotation = LongStoryRotation(settings.long_state_path, stories)
    story = rotation.choose()
    script = build_story_script(story)
    long_settings = replace(
        settings, min_duration=settings.long_min_duration, max_duration=settings.long_max_duration,
        target_duration=settings.long_target_duration,
    )
    min_minutes, max_minutes = settings.long_min_duration / 60.0, settings.long_max_duration / 60.0
    slug = slugify(story.id, 44)
    run_dir = unique_directory(Path(settings.output_dir), f"{today_str()}_{slug}")
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "audio").mkdir(parents=True, exist_ok=True)
    (run_dir / "render").mkdir(parents=True, exist_ok=True)
    run_id = run_dir.name
    video_name = f"{run_id}.mp4"
    final_path = run_dir / video_name

    story_topic = Topic(
        id=story.id, category=story.category, subject=story.subject, title=script.title,
        hook=story.hook, ideas=[], closing=story.closing, custom=True, source=story.source,
    )
    history = HistoryStore(settings.history_path)
    entry = _build_entry(settings, run_id=run_id, run_dir=run_dir, mode="long", topic=story_topic, status="running")
    entry["title"] = script.title
    entry["story"] = {"id": story.id, "chapters": len(story.chapters)}
    history.upsert(entry)
    log.info(
        "=== Inicio %s | historia larga: %s (%s, %d capítulos, %d palabras) | modo: long ===",
        run_id, story.subject, story.id, len(story.chapters), script.word_count,
    )

    try:
        script_doc = {
            "topic": story_topic.to_dict(),
            "story": story.to_dict(),
            "script": script.to_dict(),
            "saved_at": now_iso(),
        }
        atomic_write_json(run_dir / "guion.json", script_doc)
        entry.update({"script": script.to_dict(), "generator": script.generator, "title": script.title})
        log.info(
            "Guion: «%s» (%d palabras, %d escenas, %d capítulos).",
            script.title, script.word_count, len(script.scenes), len(story.chapters),
        )

        # 1) Voz de narración: una sola voz para toda la historia -------------
        voice = make_voice(settings, logger=log)
        voice.check_available()
        log.info("Voz: %s (%s).", voice.voice_name, voice.describe()["language"])
        length_scale = float(settings.tts_length_scale)
        timeline = _synthesize_timeline(settings, script, voice, run_dir, length_scale, log)
        total = timeline.total_duration
        log.info("Duración sintetizada: %.2f s (%.2f min).", total, total / 60.0)
        if total < settings.long_min_duration:
            missing = settings.long_min_duration - total
            if missing > 30.0:
                raise PipelineError(
                    f"La historia dura {total / 60.0:.2f} min y no llega al mínimo de {min_minutes:.0f} min. "
                    "Agrega capítulos a la historia en shorts/data/long_stories.json o baja SHORTS_LONG_MIN_DURATION."
                )
            timeline = extend_last_scene(timeline, settings.long_min_duration + 5.0)
            total = timeline.total_duration
            log.info("Escena final alargada para superar el mínimo: %.2f s.", total)
        if total > settings.long_max_duration:
            factor = total / (settings.long_max_duration - 10.0)
            if factor > 1.15:
                raise PipelineError(
                    f"La historia dura {total / 60.0:.2f} min y supera el máximo de {max_minutes:.0f} min. "
                    "Acorta los capítulos en shorts/data/long_stories.json o sube SHORTS_LONG_MAX_DURATION."
                )
            timeline = _speed_up_timeline(settings, timeline, factor, run_dir, log)
            total = timeline.total_duration
        if not (settings.long_min_duration <= total <= settings.long_max_duration):
            raise PipelineError(
                f"La duración planificada ({total:.2f} s = {total / 60.0:.2f} min) queda fuera de {min_minutes:.0f}-{max_minutes:.0f} min."
            )
        log.info("Duración planificada: %.2f s (%.2f min, %d fotogramas).", total, total / 60.0, timeline.total_frames)

        # 2) Subtítulos a partir de la duración real del audio -----------------
        cues = build_cues(timeline.scenes)
        if not cues:
            raise PipelineError("No se pudieron generar subtítulos.")
        srt_path = write_srt(cues, run_dir / "subtitles.srt")
        entry["subtitles_path"] = _rel(settings, srt_path)
        log.info("Subtítulos: %d frases sincronizadas (%s).", len(cues), srt_path.name)

        # 3) Música libre generada por código + mezcla -------------------------
        voice_track = build_voice_track(timeline, run_dir / "audio" / "voz_completa.wav")
        music_wav = run_dir / "audio" / "musica.wav"
        music_meta = retry_call(
            lambda: generate_music(timeline.total_duration, music_wav, seed=seed_from_text("long|" + story.id)),
            attempts=max(1, int(settings.retries)), delay=settings.retry_delay, label="Generación de música", logger=log,
        )
        write_music_license(music_meta, run_dir / "music_license.json")
        entry["music_license"] = {"license": music_meta["license"], "title": music_meta["title"], "source": music_meta["source"]}
        audio_wav = mix_audio(settings, voice_track, music_wav, run_dir / "audio" / "audio_final.wav", timeline.total_duration, logger=log)
        log.info("Audio mezclado (música %s, volumen %.2f).", music_meta["license"], settings.music_volume)

        # 4) Línea de tiempo y voz en disco -----------------------------------
        timeline_doc = timeline.to_dict(run_dir)
        timeline_doc["voice"] = voice.describe()
        timeline_doc["captions"] = [c.to_dict() for c in cues]
        timeline_doc["music"] = music_meta
        atomic_write_json(run_dir / "timeline.json", timeline_doc)
        entry["tts"] = voice.describe()

        # 5) Arte: stickman 2D dibujado por código (sin imágenes 3D ni personas).
        log.info("Arte: stickman 2D dibujado por código.")
        # 5) Render + unión + verificación ------------------------------------
        render_result = render_final_video(
            long_settings, timeline, script, cues, audio_wav,
            silent_path=run_dir / "render" / "video_silencioso.mp4", final_path=final_path,
            seed=seed_from_text("long|" + run_id), logger=log,
        )
        summary = dict(render_result["summary"])
        mean_volume = _check_audio_signal(settings, final_path, log)
        if mean_volume is not None:
            summary["audio_mean_volume_db"] = round(mean_volume, 2)
            log.info("Señal de audio confirmada: volumen medio %.1f dB.", mean_volume)
        atomic_write_json(run_dir / "probe.json", render_result["probe"])

        # 6) Registro de rotación e historial ---------------------------------
        rotation.mark_used(story.id)
        # Registra la última historia larga para que los Shorts de las 13:00/20:00 sean avances de ella.
        try:
            atomic_write_json(settings.state_dir / "last_long_story.json", {"story_id": story.id, "run_id": run_id, "finished_at": now_iso()})
        except Exception:
            pass
        finished = now_iso()
        entry.update(
            {
                "status": "success", "finished_at": finished, "video_path": _rel(settings, final_path),
                "run_dir": _rel(settings, run_dir), "title": script.title, "topic": story.subject,
                "duration_seconds": summary["duration_seconds"], "verification": summary, "errors": [],
            }
        )
        history.upsert(entry)
        # Miniatura personalizada del video largo: stickman 2D + tema en grande (más clics).
        thumb_name = "thumbnail.jpg"
        try:
            from .thumbnail import make_thumbnail

            make_thumbnail(
                settings, title=story.subject, subtitle=script.title,
                out_path=run_dir / thumb_name,
                seed=run_id, topic_id=story.id,
            )
            log.info("Miniatura lista: %s.", thumb_name)
        except Exception as exc:  # la miniatura es opcional: no frena la publicación
            log.warning("No se pudo crear la miniatura: %s.", exc)
            thumb_name = ""
        art_images, art_mode = art_for_render(settings, script, timeline.scenes)
        art_character = ART_CHARACTER_3D if art_mode != STICKMAN_ART_MODE else STICKMAN_CHARACTER
        manifest = {
            "app_version": __version__,
            "run_id": run_id,
            "finished_at": finished,
            "mode": "long",
            "format": "long",
            "video": {"file": video_name, "path": str(final_path), "verification": summary},
            "art": {
                "character": art_character,
                "mode": art_mode,
                "images": [_rel(settings, path) for path in art_images.values()],
            },
            "topic": story_topic.to_dict(),
            "story": {
                "id": story.id, "subject": story.subject, "chapters": len(story.chapters),
                "chapter_titles": [c.get("title", "") for c in story.chapters],
            },
            "script": script.to_dict(),
            "timeline": timeline_doc,
            "subtitles": {"srt": "subtitles.srt", "count": len(cues), "cues": [c.to_dict() for c in cues]},
            "audio": {
                "voice_wav": "audio/voz_completa.wav",
                "music_wav": "audio/musica.wav",
                "mixed_wav": "audio/audio_final.wav",
                "music": music_meta,
                "tts": voice.describe(),
            },
            "files": {
                "guion": "guion.json", "timeline": "timeline.json", "probe": "probe.json",
                "music_license": "music_license.json", "subtitles": "subtitles.srt",
                "silent_video": "render/video_silencioso.mp4",
                **({"thumbnail": thumb_name} if thumb_name else {}),
            },
            "publish": {"status": "pending", "phase": 2},
        }
        atomic_write_json(run_dir / "manifest.json", manifest)
        log.info(
            "=== Éxito %s | %s | %.2f s (%.2f min) | %s ===", run_id, script.title,
            summary["duration_seconds"], summary["duration_seconds"] / 60.0, _rel(settings, final_path),
        )
        return {
            "entry": entry,
            "summary": summary,
            "video_path": str(final_path),
            "run_dir": str(run_dir),
            "title": script.title,
            "duration": summary["duration_seconds"],
            "topic": story.subject,
        }
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        entry.update({"status": "failed", "finished_at": now_iso(), "errors": [message]})
        try:
            history.upsert(entry)
        except Exception:  # pragma: no cover - proteger el error original
            log.exception("No se pudo actualizar el historial.")
        log.error("Fallo en %s: %s", run_id, message)
        if isinstance(exc, KeyboardInterrupt):
            raise
        if isinstance(exc, PipelineError):
            raise
        raise PipelineError(f"No se pudo generar el video largo ({run_id}): {exc}") from exc


def retry_note() -> str:
    """Texto informativo para el README/CLI sobre reintentos."""
    return "Voz, música, render, mezcla y unión se reintentan según SHORTS_RETRIES (por defecto 3)."


__all__ = ["make_video", "make_long_video", "make_teaser_video", "select_long_topics", "PipelineError", "retry_note"]
