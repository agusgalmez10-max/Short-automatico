"""Interfaz de línea de comandos: python -m shorts {make,publish,topics,history,batch,doctor}."""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any, Sequence

from . import __version__
from .config import Settings
from .history import HistoryStore
from .topics import CATEGORY_LABELS, TopicRotation, load_bank
from .utils import ShortsError, read_json


def setup_logging(settings: Settings, verbose: bool = False) -> logging.Logger:
    """Configura el logger 'shorts' con archivo (logs/shorts.log) y consola (stderr)."""
    logs_dir = Path(settings.logs_dir)
    logs_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("shorts")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_handler = logging.FileHandler(logs_dir / "shorts.log", encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    console = logging.StreamHandler(sys.stderr)
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(console)
    return logger


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m shorts",
        description="Generador automático de videos educativos verticales (Short) en español latino, con publicación real en YouTube (OAuth 2.0 + YouTube Data API v3).",
    )
    parser.add_argument("--version", action="version", version=f"bit-curioso-shorts {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_make = sub.add_parser("make", help="Genera un video completo (guion, voz, escenas, subtítulos, música y MP4).")
    group = p_make.add_mutually_exclusive_group(required=True)
    group.add_argument("--auto", action="store_true", help="Elige el tema automáticamente con rotación sin repeticiones.")
    group.add_argument("--topic", metavar="ID_O_FRASE", help="ID del banco de temas o una frase libre (usa plantillas locales).")
    group.add_argument("--teaser", action="store_true", help="Genera un Short avance de una historia larga (usa --story ID).")
    group.add_argument("--teaser-of-last", action="store_true", help="Genera un Short avance de la última historia larga publicada (para las 13:00/20:00).")
    p_make.add_argument("--provider", choices=["auto", "local"], default="auto", help="Guion: 'auto' usa el LLM gratuito si está configurado; si no, plantillas locales.")
    p_make.add_argument("--long", action="store_true", help="Genera el video largo diario (14-20 min): una historia completa de un solo tema (shorts/data/long_stories.json) con Nico en 3D animado.")
    p_make.add_argument("--teasers", action="store_true", help="Con --long: genera y (si --publish) publica 2-3 Shorts avance de la misma historia.")
    p_make.add_argument("--story", metavar="ID", default="", help="ID de la historia larga para --teaser (ej. agujero-negro-cerca-tierra).")
    p_make.add_argument("--teaser-index", type=int, default=0, help="Índice del avance a generar (0, 1 o 2).")
    p_make.add_argument("--publish", action="store_true", help="Tras generar y verificar el MP4, lo publica en YouTube.")
    p_make.add_argument("--visibility", choices=["public", "private", "unlisted"], default=None, help="Visibilidad en YouTube (por defecto SHORTS_YT_VISIBILITY o public).")
    p_make.add_argument("--publish-at", metavar="ISO8601", default=None, help="Programa la publicación (ISO 8601 con zona horaria, p. ej. 2026-12-20T15:00:00Z). Se sube como private con publishAt.")
    p_make.add_argument("-v", "--verbose", action="store_true", help="Muestra logs detallados en consola.")

    p_pub = sub.add_parser("publish", help="Publica en YouTube un MP4 ya generado (o comprueba si ya estaba publicado).")
    p_pub.add_argument("--video", metavar="RUTA", required=True, help="Ruta del MP4 (p. ej. output/2026-12-19_hipo/2026-12-19_hipo.mp4).")
    p_pub.add_argument("--visibility", choices=["public", "private", "unlisted"], default=None, help="Visibilidad en YouTube (por defecto SHORTS_YT_VISIBILITY o public).")
    p_pub.add_argument("--publish-at", metavar="ISO8601", default=None, help="Programa la publicación (ISO 8601 con zona horaria). Se sube como private con publishAt.")
    p_pub.add_argument("-v", "--verbose", action="store_true", help="Muestra logs detallados en consola.")

    p_topics = sub.add_parser("topics", help="Lista el banco de temas y el estado de rotación.")
    p_topics.add_argument("--json", action="store_true", help="Salida en JSON.")

    p_hist = sub.add_parser("history", help="Muestra el historial de ejecuciones (state/history.json).")
    p_hist.add_argument("--limit", type=int, default=10, help="Número de entradas a mostrar (por defecto 10).")
    p_hist.add_argument("--json", action="store_true", help="Salida en JSON.")

    p_batch = sub.add_parser("batch", help="Genera varios videos en secuencia (pensado para cron/systemd).")
    p_batch.add_argument("--count", type=int, default=2, help="Cuántos videos generar (por defecto 2).")
    p_batch.add_argument("--provider", choices=["auto", "local"], default="auto")
    p_batch.add_argument("--stop-on-error", action="store_true", help="Detente en el primer fallo (por defecto continúa).")
    p_batch.add_argument("-v", "--verbose", action="store_true")

    p_clips = sub.add_parser("clips", help="Genera con IA (PixVerse) los clips animados 3D que faltan a partir de las imágenes de assets/nico.")
    p_clips.add_argument("--topic", metavar="ID", default="", help="Genera solo los clips de esta historia (usa 'generico' para el set genérico).")
    p_clips.add_argument("--all", action="store_true", help="Genera los clips de todas las historias del banco y del set genérico.")
    p_clips.add_argument("--long-stories", action="store_true", help="Incluye las carpetas de las historias largas del banco (genérico + historia del día).")
    p_clips.add_argument("--generic", action="store_true", help="Genera solo el set genérico de clips (gancho, ideas, cierre).")
    p_clips.add_argument("--force", action="store_true", help="Regenera los clips aunque ya existan.")
    p_clips.add_argument("-v", "--verbose", action="store_true")

    sub.add_parser("doctor", help="Comprueba FFmpeg, ffprobe, paquetes, fuentes, voz, temas y carpetas.")
    return parser


def _cmd_make(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    log = setup_logging(settings, verbose=getattr(args, "verbose", False))
    from .pipeline import make_long_video, make_teaser_video, make_video

    log.info("Comando: make %s%s", "--auto" if args.auto else f"--topic {args.topic!r}", " --long" if getattr(args, "long", False) else "")
    if getattr(args, "long", False) and not args.auto:
        print("ERROR: --long se usa con --auto (la rotación elige la historia larga del banco).", file=sys.stderr)
        return 2
    if getattr(args, "teaser_of_last", False):
        import json
        from pathlib import Path

        settings.ensure_dirs()
        last_path = Path(settings.state_dir) / "last_long_story.json"
        story_id = ""
        if last_path.is_file():
            try:
                data = json.loads(last_path.read_text(encoding="utf-8"))
                story_id = str(data.get("story_id") or "").strip()
            except Exception:
                story_id = ""
        if not story_id:
            print("No hay historia larga registrada; genero un Short independiente.", file=sys.stderr)
            try:
                result = make_video(settings, auto=True, topic_arg=args.topic, provider=args.provider, logger=log)
            except KeyboardInterrupt:
                print("Interrumpido por el usuario.", file=sys.stderr)
                return 130
            except Exception as exc:
                print(f"\nERROR: {exc}", file=sys.stderr)
                return 1
            s = result["summary"]
            print("\nShort generado y verificado:")
            print(f"  Título:   {result['title']}")
            print(f"  Archivo:  {result['video_path']}")
            if args.publish:
                return _publish_and_report(settings, result["video_path"], visibility=args.visibility, publish_at=args.publish_at, log=log)
            return 0
        try:
            result = make_teaser_video(settings, story_id=story_id, teaser_index=0, logger=log)
        except KeyboardInterrupt:
            print("Interrumpido por el usuario.", file=sys.stderr)
            return 130
        except Exception as exc:
            print(f"\nERROR: {exc}", file=sys.stderr)
            return 1
        print("\nShort avance generado y verificado:")
        print(f"  Título:   {result['title']}")
        print(f"  Archivo:  {result['video_path']}")
        if args.publish:
            return _publish_and_report(settings, result["video_path"], visibility=args.visibility, publish_at=args.publish_at, log=log)
        return 0

    if getattr(args, "teaser", False):
        story_id = str(getattr(args, "story", "") or "").strip()
        if not story_id:
            print("ERROR: --teaser requiere --story ID (historia larga).", file=sys.stderr)
            return 2
        try:
            result = make_teaser_video(settings, story_id=story_id, teaser_index=int(getattr(args, "teaser_index", 0) or 0), logger=log)
        except KeyboardInterrupt:
            print("Interrumpido por el usuario.", file=sys.stderr)
            return 130
        except Exception as exc:
            print(f"\nERROR: {exc}", file=sys.stderr)
            return 1
        s = result["summary"]
        print("\nShort avance generado y verificado:")
        print(f"  Título:   {result['title']}")
        print(f"  Archivo:  {result['video_path']}")
        if args.publish:
            return _publish_and_report(settings, result["video_path"], visibility=args.visibility, publish_at=args.publish_at, log=log)
        return 0
    try:
        if getattr(args, "long", False):
            result = make_long_video(settings, logger=log)
            if getattr(args, "teasers", False):
                story_id = str((result.get("entry") or {}).get("topic_id") or result.get("topic") or "").strip()
                log.info("Generando Shorts avance de la historia larga: %s", story_id)
                for ti in range(1):
                    try:
                        t_result = make_teaser_video(settings, story_id=story_id, teaser_index=ti, logger=log)
                        print(f"  Short avance {ti + 1}/3: {t_result['title']} -> {t_result['video_path']}")
                        if args.publish:
                            _publish_and_report(settings, t_result["video_path"], visibility=args.visibility, publish_at=args.publish_at, log=log)
                    except Exception as exc:
                        log.warning("No se pudo generar/publicar el avance %d: %s", ti + 1, exc)
                        print(f"  Short avance {ti + 1}/3: ERROR {exc}", file=sys.stderr)
        else:
            result = make_video(settings, auto=bool(args.auto), topic_arg=args.topic, provider=args.provider, logger=log)
    except KeyboardInterrupt:
        print("Interrumpido por el usuario.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        print("Revisa logs/shorts.log y state/history.json para más detalles.", file=sys.stderr)
        return 1
    s = result["summary"]
    print("\nVideo generado y verificado:")
    print(f"  Título:   {result['title']}")
    print(f"  Tema:     {result['topic']} ({result['entry']['topic_id']})")
    if s["duration_seconds"] >= 120:
        print(f"  Duración: {s['duration_seconds']:.2f} s ({s['duration_seconds'] / 60.0:.2f} min) | {s['width']}x{s['height']} | {s['fps']:.0f} fps | {s['video_codec']} + {s['audio_codec']}")
    else:
        print(f"  Duración: {s['duration_seconds']:.2f} s | {s['width']}x{s['height']} | {s['fps']:.0f} fps | {s['video_codec']} + {s['audio_codec']}")
    print(f"  Archivo:  {result['video_path']}")
    print(f"  Carpeta:  {result['run_dir']}")
    if args.publish:
        return _publish_and_report(settings, result["video_path"], visibility=args.visibility, publish_at=args.publish_at, log=log)
    return 0


def _print_publish_report(pub: dict[str, Any]) -> None:
    print("\nPublicación en YouTube:")
    if pub.get("duplicate"):
        print(f"  Resultado: DUPLICADO (ya estaba publicado; no se subió de nuevo; coincidencia por {pub.get('matched_by') or 'registro'})")
    else:
        print("  Resultado: SUBIDO")
    print(f"  Título:    {pub.get('title')}")
    print(f"  Video ID:  {pub.get('video_id')}")
    print(f"  URL:       {pub.get('url')}")
    state = pub.get("state")
    labels = {
        "published": "publicado", "private": "privado", "unlisted": "oculto (unlisted)",
        "processing": "procesando", "failed": "falló el procesamiento", "unknown": "desconocido",
    }
    print(f"  Estado:    {state} ({labels.get(str(state), 'sin verificar')})")
    print(f"  Privacidad: {pub.get('visibility')}")
    if pub.get("publish_at"):
        print(f"  Programado: se hará público en {pub['publish_at']} (publishAt)")
    if pub.get("attempts") is not None:
        print(f"  Intentos:  {pub.get('attempts')}")


def _publish_and_report(settings: Settings, video_path: str, *, visibility: str | None, publish_at: str | None, log: logging.Logger) -> int:
    from .publish import publish_video

    try:
        pub = publish_video(settings, video_path, visibility=visibility, publish_at=publish_at, logger=log)
    except Exception as exc:
        print(f"\nERROR al publicar en YouTube: {exc}", file=sys.stderr)
        print("El intento quedó registrado en state/history.json (youtube.status='failed').", file=sys.stderr)
        return 1
    _print_publish_report(pub)
    return 0


def _cmd_publish(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    log = setup_logging(settings, verbose=getattr(args, "verbose", False))
    log.info("Comando: publish --video %r", args.video)
    return _publish_and_report(settings, args.video, visibility=args.visibility, publish_at=args.publish_at, log=log)


def _cmd_batch(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    log = setup_logging(settings, verbose=getattr(args, "verbose", False))
    from .pipeline import make_video

    count = max(1, int(args.count))
    log.info("Comando: batch --count %d", count)
    failures = 0
    for i in range(1, count + 1):
        log.info("--- Lote %d/%d ---", i, count)
        try:
            result = make_video(settings, auto=True, provider=args.provider, logger=log)
            print(f"[{i}/{count}] OK  {result['title']} -> {result['video_path']} ({result['duration']:.2f} s)")
        except Exception as exc:
            failures += 1
            print(f"[{i}/{count}] ERROR: {exc}", file=sys.stderr)
            if args.stop_on_error:
                break
    print(f"Lote terminado: {count - failures} correctos, {failures} fallidos.")
    return 0 if failures == 0 else 1


def _cmd_topics(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    bank = load_bank(settings.topics_path)
    rotation = TopicRotation(settings.topic_state_path, bank)
    status = rotation.status()
    rows = []
    for t in bank:
        h = status["history"].get(t.id, {})
        rows.append(
            {
                "id": t.id, "category": t.category, "subject": t.subject, "title": t.title,
                "uses": int(h.get("uses", 0) or 0), "last_used": h.get("last_used"),
                "used_in_cycle": t.id in status["used_in_cycle"],
            }
        )
    if args.json:
        print(json.dumps({"rotation": status, "topics": rows}, ensure_ascii=False, indent=2))
        return 0
    print(f"Banco local: {len(bank)} temas | ciclo {status['cycle']} | usados en este ciclo: {len(status['used_in_cycle'])} | restantes: {status['remaining_in_cycle']}")
    print("")
    current_cat = None
    for row in rows:
        if row["category"] != current_cat:
            current_cat = row["category"]
            print(f"== {CATEGORY_LABELS.get(current_cat, current_cat)} ==")
        mark = "*" if row["used_in_cycle"] else " "
        last = (row["last_used"] or "-")[:10]
        print(f"{mark} {row['id']:<24} usos:{row['uses']:<3} último:{last:<10} {row['title']}")
    print("\n(*) ya usado en el ciclo actual. Usa: python -m shorts make --topic <id>")
    return 0


def _cmd_history(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    store = HistoryStore(settings.history_path)
    entries = store.entries()
    if args.json:
        print(json.dumps(entries[: max(0, args.limit)], ensure_ascii=False, indent=2))
        return 0
    if not entries:
        print("Sin ejecuciones registradas todavía.")
        return 0
    print(f"Historial: {len(entries)} ejecución(es) en {settings.history_path}\n")
    for e in entries[: max(0, args.limit)]:
        status = str(e.get("status", "?")).upper()
        duration = e.get("duration_seconds")
        dur_txt = f"{float(duration):.2f} s" if duration is not None else "-"
        print(f"{e.get('run_id', '?'):<34} {status:<8} {dur_txt:<9} {e.get('title') or e.get('topic') or ''}")
        print(f"    video: {e.get('video_path') or '-'}")
        yt = e.get("youtube") if isinstance(e.get("youtube"), dict) else None
        if yt:
            extra = f" | programado: {yt.get('publish_at')}" if yt.get("publish_at") else ""
            print(f"    youtube: {str(yt.get('status') or '?').upper()} | id: {yt.get('video_id') or '-'} | estado: {yt.get('state') or '-'}")
            if yt.get("url"):
                print(f"    url: {yt['url']}{extra}")
            if yt.get("error"):
                print(f"    youtube error: {yt['error']}")
        for err in e.get("errors") or []:
            print(f"    error: {err}")
    return 0


def _cmd_clips(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    log = setup_logging(settings, verbose=getattr(args, "verbose", False))
    from . import alex
    from .ai_video import generate_missing_clips

    topic = str(getattr(args, "topic", "") or "").strip()
    use_all = bool(getattr(args, "all", False))
    use_generic = bool(getattr(args, "generic", False)) or topic == alex.GENERIC_DIR
    use_long = bool(getattr(args, "long_stories", False))
    include_generic = use_all or use_generic or topic == alex.GENERIC_DIR
    include_long_stories = use_all or use_long
    if not use_all and not topic and not use_generic and not use_long:
        print("ERROR: indica --topic ID, --generic, --long-stories o --all.", file=sys.stderr)
        return 2
    if use_all:
        topic_ids = None
    elif topic and topic != alex.GENERIC_DIR:
        topic_ids = [topic]
    else:
        topic_ids = []
    log.info(
        "Comando: clips %s",
        "--all" if use_all else ("--generic" if use_generic else ("--long-stories" if use_long else f"--topic {topic!r}")),
    )
    try:
        created = generate_missing_clips(
            settings, topic_ids=topic_ids, include_generic=include_generic,
            include_long_stories=include_long_stories,
            force=bool(getattr(args, "force", False)), logger=log,
        )
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Clips animados generados: {len(created)}")
    for path in created:
        print(f"  {path}")
    return 0


def _cmd_doctor(_args: argparse.Namespace) -> int:
    from .doctor import format_doctor, run_doctor

    settings = Settings.from_env()
    checks = run_doctor(settings)
    print(format_doctor(checks))
    return 0 if all(c.ok or not c.required for c in checks) else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "make": _cmd_make,
        "publish": _cmd_publish,
        "batch": _cmd_batch,
        "topics": _cmd_topics,
        "history": _cmd_history,
        "clips": _cmd_clips,
        "doctor": _cmd_doctor,
    }
    try:
        return int(handlers[args.command](args))
    except ShortsError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrumpido por el usuario.", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
