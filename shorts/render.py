"""Render de video vertical 1080x1920 a 30 fps, subtítulos quemados y exportación MP4 H.264 + AAC."""
from __future__ import annotations

import json
import logging
import math
import subprocess
import time
from pathlib import Path
from typing import Any, Sequence

from PIL import Image, ImageDraw

from . import alex
from .art import H, IDEA_THEME_ORDER, INK, THEMES, W, WHITE, ease_in_out, fit_lines, load_font, mix
from .scenes import FONT_NAMES, ScenePainter
from .subtitles import active_cue
from .topics import load_bank
from .utils import ExternalCommandError, ToolMissingError, retry_call, run_command

TRANSITION_SECONDS = 0.28
CAPTION_BOTTOM = 1684
CAPTION_TOP_LIMIT = 1420
STICKMAN_CHARACTER = "Stickman"
STICKMAN_ART_MODE = "stickman"
ART_CHARACTER_3D = "Stickman"
ART_MODE_VIDEO = "video-ia"
ART_MODE_IMAGES = "imagenes-3d"
CLIP_SUFFIXES = (".mp4", ".mov", ".webm")


def _kind_for_local(local: int, count: int) -> str:
    if local == 0:
        return "hook"
    if local >= count - 1:
        return "outro"
    return "idea"


def _mode_for_paths(paths: dict[int, Path]) -> str:
    """Modo de arte resultante: 'video-ia' si todas las escenas son clips; si no, 'imagenes-3d'."""
    if paths and all(Path(p).suffix.lower() in CLIP_SUFFIXES for p in paths.values()):
        return ART_MODE_VIDEO
    return ART_MODE_IMAGES


def art_for_render(settings: Any, script: Any, scenes: Sequence[Any]) -> tuple[dict[int, Path], str]:
    """Arte de Nico 3D para todas las escenas: clips animados (video IA) o, si faltan, imágenes 3D.

    En un Short usa el arte propio de la historia completado con el set genérico. En un compilado
    usa el arte propio de cada historia y, para lo que falta, el set genérico. Si no hay arte 3D,
    devuelve ({}, 'stickman') y el render cae al dibujo 2D por código.
    """
    scenes_list = list(scenes)
    extras = getattr(script, "extras", {}) or {}
    topic_ids = extras.get("topics") if isinstance(extras, dict) else None
    if topic_ids:
        try:
            by_id = {t.id: t for t in load_bank(settings.topics_path)}
        except Exception:
            by_id = {}
        art: dict[int, Path] = {}
        cursor = 0
        for tid in topic_ids:
            topic = by_id.get(str(tid))
            count = (len(topic.ideas) + 2) if topic is not None else 5
            local_scenes = [{"kind": _kind_for_local(local, count)} for local in range(count)]
            specific, _ = alex.art_for_scenes(settings, str(tid), local_scenes)
            if not specific:
                return {}, STICKMAN_ART_MODE
            for local in range(count):
                index = cursor + local
                if index >= len(scenes_list):
                    break
                art[index] = specific[local]
            cursor += count
        if art and len(art) == len(scenes_list):
            return art, _mode_for_paths(art)
        return {}, STICKMAN_ART_MODE
    art, mode = alex.art_for_scenes(settings, str(getattr(script, "topic_id", "") or ""), scenes_list)
    if art and mode != alex.MODE_NONE:
        return art, _mode_for_paths(art)
    return {}, STICKMAN_ART_MODE


class RenderError(RuntimeError):
    """Falló el render de video."""


class VerificationError(RenderError):
    """El MP4 generado no cumple las especificaciones obligatorias."""


def pick_theme(kind: str, idea_index: int = 1) -> str:
    if kind in ("hook", "outro"):
        return "cosmos"
    return IDEA_THEME_ORDER[(max(1, idea_index) - 1) % len(IDEA_THEME_ORDER)]


def check_fonts(settings: Any) -> None:
    missing = [name for name in FONT_NAMES.values() if not (Path(settings.fonts_dir) / name).is_file()]
    if missing:
        raise ToolMissingError(
            "Faltan fuentes en assets/fonts: " + ", ".join(missing) + ". Ejecuta 'bash scripts/setup.sh' para descargarlas."
        )


class CaptionPainter:
    """Dibuja los subtítulos quemados como tarjetas de alto contraste, legibles en móvil."""

    def __init__(self, fonts_dir: Path | str, accent: str = "#FFD43B") -> None:
        self.fonts_dir = Path(fonts_dir)
        self.font_path = self.fonts_dir / FONT_NAMES["black"]
        self.accent = accent
        self._cache: dict[str, Image.Image] = {}

    def image_for(self, text: str) -> Image.Image:
        if text in self._cache:
            return self._cache[text]
        font, lines = fit_lines(
            text, self.font_path, max_width=W - 150, max_lines=2,
            sizes=[70, 64, 58, 52, 46, 40],
        )
        line_h = font.size * 1.12
        probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        text_w = max(probe.textlength(line, font=font) for line in lines) if lines else 0
        pad_x, pad_y = 36, 20
        box_w = int(text_w + pad_x * 2)
        box_h = int(len(lines) * line_h + pad_y * 2 - (line_h - font.size) + 8)
        img = Image.new("RGBA", (box_w + 20, box_h + 24), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        # Sombra y tarjeta oscura con borde del color de acento.
        d.rounded_rectangle((10, 14, 10 + box_w, 14 + box_h), radius=30, fill=(2, 4, 14, 170))
        d.rounded_rectangle((4, 4, 4 + box_w, 4 + box_h), radius=30, fill=(7, 11, 34, 242), outline=self.accent, width=5)
        y = 4 + pad_y - 2
        for line in lines:
            width = d.textlength(line, font=font)
            x = 4 + (box_w - width) / 2
            d.text((x + 3, y + 4), line, font=font, fill=(0, 0, 0, 220), anchor="la")
            d.text((x, y), line, font=font, fill=(255, 255, 255, 255), anchor="la")
            y += line_h
        # Si la tarjeta crece demasiado hacia arriba, se reduce (no debería ocurrir con 2 líneas).
        self._cache[text] = img
        return img

    def paste(self, frame: Image.Image, text: str) -> None:
        img = self.image_for(text)
        x = int(round((W - img.width) / 2))
        y = int(round(CAPTION_BOTTOM - img.height))
        frame.paste(img, (x, y), img)


def _wipe(frame: Image.Image, cover: float, accent: str, accent2: str, ink: str = INK) -> None:
    """Transición de barrido diagonal. cover=0 no tapa nada; cover=W+320 tapa todo el cuadro."""
    cover = max(0.0, min(float(W + 320), cover))
    if cover <= 0.5:
        return
    d = ImageDraw.Draw(frame)
    xt = W - cover + 160.0   # borde superior izquierdo de la banda
    xb = xt - 130.0          # borde inferior izquierdo (inclinación)
    right_top, right_bottom = W + 260.0, W + 130.0
    d.polygon([(xt, 0), (right_top, 0), (right_bottom, H), (xb, H)], fill=accent)
    # Franja decorativa en el borde de ataque.
    d.polygon([(xt, 0), (xt + 46, 0), (xb + 46, H), (xb, H)], fill=accent2)
    # Línea oscura fina junto a la franja para dar contraste.
    d.line((xt + 46, 0, xb + 46, H), fill=ink, width=8)
    # Dos estrellas decorativas dentro de la banda.
    if cover > 420:
        cx = xt + 150
        for cy, r in ((430, 34), (1180, 46)):
            if 40 < cx + r < W + 200:
                pts = []
                for i in range(8):
                    ang = -math.pi / 2 + i * math.pi / 4
                    rad = r if i % 2 == 0 else r * 0.26
                    pts.append((cx + math.cos(ang) * rad, cy + math.sin(ang) * rad))
                d.polygon(pts, fill=ink)


class ClipPlayer:
    """Entrega los fotogramas de un clip animado 3D ya escalados a 1080x1920 a 30 fps, en bucle.

    Lee el clip con FFmpeg por tubería (rawvideo rgb24) y lo repite si la escena dura más que el clip.
    """

    def __init__(self, path: Path | str, ffmpeg: str, fps: int, width: int, height: int) -> None:
        self.path = Path(path)
        self.ffmpeg = ffmpeg
        self.fps = int(fps)
        self.width = int(width)
        self.height = int(height)
        self._frame_bytes = self.width * self.height * 3
        self._proc: subprocess.Popen | None = None
        self._next = 0
        self._loop_len = 0  # fotogramas del clip, se aprende al llegar al final

    def _start(self) -> None:
        self._close()
        cmd = [
            self.ffmpeg, "-v", "error", "-nostdin", "-i", str(self.path), "-an",
            "-vf", f"scale={self.width}:{self.height}:force_original_aspect_ratio=increase,crop={self.width}:{self.height},fps={self.fps}",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ]
        self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=self._frame_bytes * 2)
        self._next = 0

    def _read_frame(self) -> bytes | None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return None
        buf = b""
        while len(buf) < self._frame_bytes:
            chunk = proc.stdout.read(self._frame_bytes - len(buf))
            if not chunk:
                break
            buf += chunk
        return buf if len(buf) == self._frame_bytes else None

    def frame(self, index: int) -> Image.Image | None:
        """Fotograma `index` del clip (0 = primero). Devuelve None si el clip no se puede leer."""
        index = int(index)
        if self._loop_len:
            index %= self._loop_len
        if self._proc is None or index != self._next:
            self._start()
        empty_restarts = 0
        while self._next <= index:
            data = self._read_frame()
            if data is None:
                # Fin del clip: se aprende su largo y se repite desde el principio.
                if self._next == 0:
                    empty_restarts += 1
                    if empty_restarts > 1:
                        return None
                else:
                    self._loop_len = self._next
                self._start()
                if self._loop_len:
                    index %= self._loop_len
                continue
            self._next += 1
            if self._next - 1 == index:
                return Image.frombytes("RGB", (self.width, self.height), data)
        return None

    def _close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.stdout is not None:
                proc.stdout.close()
        except OSError:
            pass
        try:
            proc.kill()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except Exception:
            pass

    def close(self) -> None:
        self._close()


class VideoRenderer:
    """Genera el video silencioso fotograma a fotograma y lo envía a FFmpeg por tubería."""

    def __init__(
        self,
        settings: Any,
        timeline: Any,
        title: str,
        cues: Sequence[Any],
        *,
        art_images: dict[int, Path] | None = None,
        seed: int = 0,
        logger: logging.Logger | None = None,
    ) -> None:
        self.settings = settings
        self.timeline = timeline
        self.cues = list(cues)
        self.log = logger or logging.getLogger("shorts.render")
        self.fps = int(timeline.fps)
        self.width = int(settings.width)
        self.height = int(settings.height)
        check_fonts(settings)
        self.title = title
        self._seed = seed
        self._art_images = dict(art_images or {})
        # Los pintores se crean bajo demanda y se conservan solo los últimos: en compilados
        # largos (más de 100 escenas) así no se acumulan fondos en memoria.
        self._painters: dict[int, ScenePainter] = {}
        self._painter_order: list[int] = []
        self._clips: dict[int, ClipPlayer] = {}
        self.caption = CaptionPainter(settings.fonts_dir, accent=THEMES["cosmos"]["accent"])

    def _painter_for(self, index: int) -> ScenePainter:
        painter = self._painters.get(index)
        if painter is not None:
            return painter
        scene = self.timeline.scenes[index]
        theme = pick_theme(scene.kind, scene.index if scene.kind == "idea" else 1)
        art = self._art_images.get(scene.index)
        image_path = art if art is not None and Path(art).suffix.lower() not in CLIP_SUFFIXES else None
        painter = ScenePainter(
            scene, title=str(getattr(scene, "title", "") or "") or self.title, brand=self.settings.brand,
            fonts_dir=self.settings.fonts_dir, theme_name=theme, total_scenes=len(self.timeline.scenes),
            seed=self._seed, image_path=image_path,
        )
        self._painters[index] = painter
        self._painter_order.append(index)
        while len(self._painter_order) > 2:
            old = self._painter_order.pop(0)
            self._painters.pop(old, None)
            old_clip = self._clips.pop(old, None)
            if old_clip is not None:
                old_clip.close()
        return painter

    def _clip_for(self, scene_index: int) -> ClipPlayer | None:
        """Clip animado 3D de la escena (si el arte es un video), creado bajo demanda."""
        clip = self._clips.get(scene_index)
        if clip is not None:
            return clip
        art = self._art_images.get(scene_index)
        if art is None or Path(art).suffix.lower() not in CLIP_SUFFIXES:
            return None
        clip = ClipPlayer(art, self.settings.require_ffmpeg(), self.fps, self.width, self.height)
        self._clips[scene_index] = clip
        return clip

    def close_clips(self) -> None:
        for clip in self._clips.values():
            clip.close()
        self._clips.clear()

    def _draw_caption(self, frame: Image.Image, cue: Any | None) -> None:
        if cue is None:
            return
        self.caption.paste(frame, cue.text)

    def iter_frames(self):
        transition = TRANSITION_SECONDS
        cue_index = 0
        cues = self.cues
        n_scenes = len(self.timeline.scenes)
        try:
            for i, scene in enumerate(self.timeline.scenes):
                painter = self._painter_for(i)
                clip = self._clip_for(scene.index)
                accent = THEMES[painter.theme_name]["accent"]
                accent2 = THEMES[painter.theme_name]["accent2"]
                for f in range(scene.frames):
                    t_local = f / self.fps
                    t_global = (scene.start * self.fps + f) / self.fps
                    frame = clip.frame(f) if clip is not None else None
                    if frame is not None:
                        frame = painter.render_overlay(frame, t_local)
                    else:
                        clip = None
                        frame = painter.render(t_local)
                    while cue_index < len(cues) and cues[cue_index].end <= t_global:
                        cue_index += 1
                    cue = active_cue(cues, t_global)
                    self._draw_caption(frame, cue)
                    # Transición de entrada (barrido que se retira).
                    if i > 0 and t_local < transition:
                        p = ease_in_out(t_local / transition)
                        _wipe(frame, (1.0 - p) * (W + 320), accent, accent2)
                    # Transición de salida (barrido que entra desde la derecha).
                    remaining = scene.duration - t_local
                    if i < n_scenes - 1 and remaining <= transition:
                        p = ease_in_out(clamp01(1.0 - remaining / transition))
                        _wipe(frame, p * (W + 320), accent, accent2)
                    yield frame
        finally:
            self.close_clips()

    def render_silent(self, out_path: Path | str) -> Path:
        ffmpeg = self.settings.require_ffmpeg()
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".part.mp4")
        log_path = out.parent / "ffmpeg_render.log"
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "warning",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{self.width}x{self.height}", "-r", str(self.fps), "-i", "-",
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.2",
            "-movflags", "+faststart", str(tmp),
        ]
        self.log.info("Renderizando %d fotogramas (%dx%d, %d fps) con FFmpeg...", self.timeline.total_frames, self.width, self.height, self.fps)
        started = time.time()
        with log_path.open("w", encoding="utf-8") as err_fh:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_fh)
            assert proc.stdin is not None
            written = 0
            try:
                for index, frame in enumerate(self.iter_frames()):
                    if frame.size != (self.width, self.height):
                        raise RenderError(f"Fotograma {index} con tamaño inesperado {frame.size}.")
                    proc.stdin.write(frame.convert("RGB").tobytes())
                    written += 1
                    if written % 150 == 0:
                        self.log.info("  %d/%d fotogramas (%.0f%%)", written, self.timeline.total_frames, 100.0 * written / max(1, self.timeline.total_frames))
                proc.stdin.close()
                code = proc.wait(timeout=300)
            except BrokenPipeError:
                code = proc.wait(timeout=30)
                detail = log_path.read_text(encoding="utf-8", errors="replace")[-1000:] if log_path.exists() else ""
                raise RenderError(f"FFmpeg cerró la tubería de video (código {code}). {detail}")
            except Exception:
                proc.kill()
                proc.wait(timeout=30)
                raise
        if written != self.timeline.total_frames:
            raise RenderError(f"Se escribieron {written} fotogramas, pero se esperaban {self.timeline.total_frames}.")
        if code != 0 or not tmp.is_file() or tmp.stat().st_size < 10_000:
            detail = log_path.read_text(encoding="utf-8", errors="replace")[-1200:] if log_path.exists() else ""
            raise RenderError(f"FFmpeg falló al codificar el video (código {code}). {detail}")
        tmp.replace(out)
        self.log.info("Video silencioso listo: %s (%.1f s de render).", out.name, time.time() - started)
        return out


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def mux_audio(settings: Any, video_path: Path | str, audio_wav: Path | str, out_path: Path | str, total_duration: float, *, logger: logging.Logger | None = None) -> Path:
    """Une el video H.264 con el audio (AAC 192 kbps) en un MP4 apto para móvil."""
    ffmpeg = settings.require_ffmpeg()
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(video_path), "-i", str(audio_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", f"{total_duration:.3f}", "-movflags", "+faststart", str(tmp),
    ]
    run_command(cmd, logger=logger)
    if not tmp.is_file() or tmp.stat().st_size < 10_000:
        raise RenderError("FFmpeg no generó el MP4 final.")
    tmp.replace(out)
    return out


def probe_media(settings: Any, path: Path | str) -> dict[str, Any]:
    """Ejecuta ffprobe y devuelve el JSON con formato y flujos."""
    ffprobe = settings.require_ffprobe()
    cmd = [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    try:
        proc = run_command(cmd)
    except ExternalCommandError as exc:
        raise VerificationError(f"ffprobe no pudo analizar {path}: {exc}") from exc
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise VerificationError("ffprobe devolvió una salida no válida.") from exc


def _parse_fps(rate: str | None) -> float:
    if not rate:
        return 0.0
    if "/" in rate:
        num, den = rate.split("/", 1)
        try:
            return float(num) / float(den) if float(den) else 0.0
        except ValueError:
            return 0.0
    try:
        return float(rate)
    except ValueError:
        return 0.0


def verify_video(probe: dict[str, Any], settings: Any) -> dict[str, Any]:
    """Comprueba duración 20-40 s, 1080x1920, H.264 y pista de audio AAC. Lanza VerificationError si falla."""
    streams = probe.get("streams") or []
    fmt = probe.get("format") or {}
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    errors: list[str] = []
    if video is None:
        errors.append("no hay pista de video")
        video = {}
    if audio is None:
        errors.append("no hay pista de audio")
        audio = {}
    try:
        duration = float(fmt.get("duration") or video.get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    width = int(video.get("width") or 0)
    height = int(video.get("height") or 0)
    fps = _parse_fps(video.get("avg_frame_rate") or video.get("r_frame_rate"))
    video_codec = str(video.get("codec_name") or "")
    pix_fmt = str(video.get("pix_fmt") or "")
    audio_codec = str(audio.get("codec_name") or "")
    audio_channels = int(audio.get("channels") or 0)
    audio_rate = int(audio.get("sample_rate") or 0)
    try:
        audio_duration = float(audio.get("duration") or duration or 0.0)
    except (TypeError, ValueError):
        audio_duration = 0.0

    if not (settings.min_duration <= duration <= settings.max_duration):
        errors.append(f"duración {duration:.2f} s fuera del rango {settings.min_duration:.0f}-{settings.max_duration:.0f} s")
    if (width, height) != (settings.width, settings.height):
        errors.append(f"resolución {width}x{height} distinta de {settings.width}x{settings.height}")
    if abs(fps - settings.fps) > 0.05:
        errors.append(f"fps {fps:.2f} distinto de {settings.fps}")
    if video_codec != "h264":
        errors.append(f"códec de video '{video_codec}' distinto de h264")
    if pix_fmt != "yuv420p":
        errors.append(f"formato de píxel '{pix_fmt}' distinto de yuv420p")
    if audio_codec != "aac":
        errors.append(f"códec de audio '{audio_codec}' distinto de aac")
    if audio_channels < 1 or audio_duration < 1.0:
        errors.append("la pista de audio está vacía o no tiene canales")
    if errors:
        raise VerificationError("El MP4 no cumple las especificaciones: " + "; ".join(errors))

    return {
        "duration_seconds": round(duration, 3),
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "video_codec": video_codec,
        "pix_fmt": pix_fmt,
        "video_profile": video.get("profile"),
        "audio_codec": audio_codec,
        "audio_channels": audio_channels,
        "audio_sample_rate": audio_rate,
        "audio_duration_seconds": round(audio_duration, 3),
        "has_audio": True,
        "size_bytes": int(fmt.get("size") or 0),
        "bit_rate": int(fmt.get("bit_rate") or 0),
        "format_name": fmt.get("format_name"),
    }


def render_final_video(
    settings: Any,
    timeline: Any,
    script: Any,
    cues: Sequence[Any],
    audio_wav: Path | str,
    silent_path: Path | str,
    final_path: Path | str,
    *,
    seed: int = 0,
    logger: logging.Logger | None = None,
) -> dict[str, Any]:
    """Renderiza, mezcla, une y verifica el MP4. Reintenta el render si algo falla."""
    log = logger or logging.getLogger("shorts.render")
    art_images, art_mode = art_for_render(settings, script, timeline.scenes)
    n_scenes = len(timeline.scenes)
    n_clips = sum(1 for path in art_images.values() if Path(path).suffix.lower() in CLIP_SUFFIXES)
    if art_mode == ART_MODE_VIDEO:
        log.info("Arte: %s 3D animado (video IA) en las %d escenas.", ART_CHARACTER_3D, n_scenes)
    elif art_mode == ART_MODE_IMAGES:
        log.info("Arte: %s 3D en imágenes fijas (%d/%d escenas con clip animado).", ART_CHARACTER_3D, n_clips, n_scenes)
    else:
        log.info("Arte: dibujo 2D por código en las %d escenas.", n_scenes)
    renderer = VideoRenderer(
        settings, timeline, script.title, cues, art_images=art_images, seed=seed, logger=log
    )
    attempts = max(1, int(settings.retries))
    retry_call(
        lambda: renderer.render_silent(silent_path), attempts=attempts, delay=settings.retry_delay,
        label="Render de video", logger=log,
    )
    retry_call(
        lambda: mux_audio(settings, silent_path, audio_wav, final_path, timeline.total_duration, logger=log),
        attempts=attempts, delay=settings.retry_delay, label="Unión video + audio", logger=log,
    )
    probe = probe_media(settings, final_path)
    summary = verify_video(probe, settings)
    log.info(
        "MP4 verificado: %.2f s, %dx%d, %.0f fps, %s + %s, %.2f MB.",
        summary["duration_seconds"], summary["width"], summary["height"], summary["fps"],
        summary["video_codec"], summary["audio_codec"], summary["size_bytes"] / 1_048_576,
    )
    return {"probe": probe, "summary": summary}


__all__ = [
    "CaptionPainter", "VideoRenderer", "RenderError", "VerificationError", "pick_theme", "check_fonts",
    "mux_audio", "probe_media", "verify_video", "render_final_video", "TRANSITION_SECONDS",
    "ClipPlayer", "STICKMAN_CHARACTER", "STICKMAN_ART_MODE", "ART_CHARACTER_3D", "ART_MODE_VIDEO",
    "ART_MODE_IMAGES", "CLIP_SUFFIXES", "art_for_render",
]
