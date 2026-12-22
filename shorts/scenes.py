"""Escenas animadas 2D hechas por código: portada, 17 visuales de ideas y cierre con stickman."""
from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw

from .art import (
    CREAM, H, IDEA_THEME_ORDER, INK, THEMES, W, WHITE,
    clamp, draw_ground_arc, draw_planet, draw_pill, draw_star_at, draw_stickman,
    draw_text_lines, draw_twinkle_stars, ease_in_out, ease_out_cubic, fit_lines,
    load_font, make_background, make_twinkle_stars, mix, pulse,
)

FONT_NAMES = {
    "display": "Bangers-Regular.ttf",
    "black": "Lato-Black.ttf",
    "bold": "Lato-Bold.ttf",
    "regular": "Lato-Regular.ttf",
}


def _cover(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Escala y recorta la imagen para cubrir exactamente target_w x target_h sin deformarla."""
    scale = max(target_w / img.width, target_h / img.height)
    new_w = max(target_w, int(round(img.width * scale)))
    new_h = max(target_h, int(round(img.height * scale)))
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left, top = (new_w - target_w) // 2, (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def _seg(d: ImageDraw.ImageDraw, p1: tuple[float, float], p2: tuple[float, float], width: float, color: Any, edge: int = 7) -> None:
    """Segmento grueso con contorno oscuro y extremos redondeados."""
    if edge:
        d.line((p1[0], p1[1], p2[0], p2[1]), fill=INK, width=int(round(width + edge)))
        for x, y in (p1, p2):
            r = (width + edge) / 2
            d.ellipse((x - r, y - r, x + r, y + r), fill=INK)
    d.line((p1[0], p1[1], p2[0], p2[1]), fill=color, width=int(round(width)))
    for x, y in (p1, p2):
        r = width / 2
        d.ellipse((x - r, y - r, x + r, y + r), fill=color)


def _arrow_head(d: ImageDraw.ImageDraw, tip: tuple[float, float], angle: float, size: float, color: Any) -> None:
    for delta in (-0.5, 0.5):
        x = tip[0] + math.cos(angle + delta) * size
        y = tip[1] + math.sin(angle + delta) * size
        d.line((tip[0], tip[1], x, y), fill=color, width=max(4, int(size * 0.28)))


def _heart_points(cx: float, cy: float, width: float, n: int = 56) -> list[tuple[float, float]]:
    scale = width / 32.0
    pts: list[tuple[float, float]] = []
    for i in range(n):
        th = 2 * math.pi * i / n
        x = 16 * math.sin(th) ** 3
        y = -(13 * math.cos(th) - 5 * math.cos(2 * th) - 2 * math.cos(3 * th) - math.cos(4 * th))
        pts.append((cx + x * scale, cy + y * scale))
    return pts


def _draw_heart(d: ImageDraw.ImageDraw, cx: float, cy: float, width: float, *, fill: str = "#FF4D6D", stroke: int = 10) -> None:
    pts = _heart_points(cx + 5, cy + 7, width)
    d.polygon(pts, fill="#12051A")
    pts = _heart_points(cx, cy, width)
    d.polygon(pts, fill=fill)
    d.line(pts + [pts[0]], fill=INK, width=stroke, joint="curve")
    hl = (cx - width * 0.27, cy - width * 0.21, cx - width * 0.09, cy - width * 0.07)
    d.ellipse(hl, fill=mix(fill, "#FFFFFF", 0.62))


def _dashed_polyline(d: ImageDraw.ImageDraw, points: list[tuple[float, float]], color: Any, width: int, on: float = 24, off: float = 18) -> None:
    """Dibuja una polilínea con guiones (para trayectorias y señales)."""
    carry = 0.0
    drawing = True
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 1e-6:
            continue
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        pos = 0.0
        while pos < length:
            remaining = (on if drawing else off) - carry
            step = min(remaining, length - pos)
            if drawing:
                d.line((x1 + ux * pos, y1 + uy * pos, x1 + ux * (pos + step), y1 + uy * (pos + step)), fill=color, width=width)
            pos += step
            carry += step
            if carry >= (on if drawing else off) - 1e-6:
                carry = 0.0
                drawing = not drawing


def pick_theme(kind: str, idea_index: int = 1) -> str:
    """Tema de color: cosmos para portada/cierre y rotación de paletas para las ideas."""
    if kind in ("hook", "outro"):
        return "cosmos"
    return IDEA_THEME_ORDER[(max(1, idea_index) - 1) % len(IDEA_THEME_ORDER)]


class ScenePainter:
    """Pinta un fotograma de una escena (fondo + ilustración + textos)."""

    def __init__(
        self,
        scene: Any,
        *,
        title: str,
        brand: str,
        fonts_dir: Path | str,
        theme_name: str,
        total_scenes: int,
        seed: int = 0,
        is_custom_idea_index: int = 0,
        image_path: Path | str | None = None,
    ) -> None:
        self.scene = scene
        self.title = title
        self.brand = brand.strip() or "Mundo Stickman"
        self.fonts_dir = Path(fonts_dir)
        self.theme_name = theme_name
        self.theme = THEMES[theme_name]
        self.total_scenes = total_scenes
        self.seed = seed + scene.index * 101
        self.dur = float(scene.duration)
        self.background = make_background(self.theme, self.seed)
        self.stars = make_twinkle_stars(self.seed, 40)
        self.accent = self.theme["accent"]
        self.accent2 = self.theme["accent2"]
        self._fonts: dict[tuple[str, int], Any] = {}

        # Textos precalculados.
        self.title_font = None
        self.title_lines: list[str] = []
        if scene.kind == "hook":
            self.title_font, self.title_lines = fit_lines(
                title, self.fonts_dir / FONT_NAMES["display"], max_width=960, max_lines=4,
                sizes=[142, 130, 118, 108, 98, 90, 82, 74, 68, 62], max_chars=96,
            )
        self.heading_font = None
        self.heading_lines: list[str] = []
        if scene.kind == "idea":
            self.heading_font, self.heading_lines = fit_lines(
                str(scene.label or title), self.fonts_dir / FONT_NAMES["black"], max_width=940, max_lines=2,
                sizes=[74, 68, 62, 56, 50, 45, 40], max_chars=64,
            )

        # Arte de Alex: si hay imagen para esta escena, se usa a pantalla completa.
        self.image: Image.Image | None = None
        if image_path is not None and Path(image_path).is_file():
            with Image.open(image_path) as src:
                self.image = _cover(src.convert("RGB"), int(round(W * 1.12)), int(round(H * 1.12)))

    def font(self, kind: str, size: int) -> Any:
        key = (kind, int(size))
        if key not in self._fonts:
            self._fonts[key] = load_font(str(self.fonts_dir / FONT_NAMES[kind]), int(size))
        return self._fonts[key]

    # ------------------------------------------------------------------ #
    # Composición
    # ------------------------------------------------------------------ #
    def render(self, t: float) -> Image.Image:
        if self.image is not None:
            frame = self._render_image(t)
            self._draw_chrome(ImageDraw.Draw(frame))
            return frame
        frame = self.background.copy()
        d = ImageDraw.Draw(frame)
        draw_twinkle_stars(d, self.stars, t, self.theme)
        if self.scene.kind == "hook":
            self._draw_hook(d, frame, t)
        elif self.scene.kind == "outro":
            self._draw_outro(d, frame, t)
        else:
            self._draw_idea(d, frame, t)
        self._draw_chrome(d)
        return frame

    def render_overlay(self, frame: Image.Image, t: float) -> Image.Image:
        """Dibuja títulos y marca sobre un fotograma de clip animado ya renderizado."""
        d = ImageDraw.Draw(frame)
        if self.scene.kind == "hook":
            self._draw_overlay_title(d, t)
        elif self.scene.kind == "outro":
            self._draw_overlay_outro(d, t)
        self._draw_chrome(d)
        return frame

    def _render_image(self, t: float) -> Image.Image:
        """Escena con Alex: imagen a pantalla completa con zoom y paneo suave (estilo Ken Burns)."""
        base = self.image
        assert base is not None
        p = clamp(t / max(self.dur, 0.1))
        # Variacion por escena para que las imagenes repetidas no se vean iguales.
        zoom_amount = 0.06 + 0.06 * ((self.scene.index * 37) % 5) / 4.0
        zoom = 1.0 + zoom_amount * ease_in_out(p)
        vw, vh = base.width / zoom, base.height / zoom
        h_dir = 1.0 if self.scene.index % 2 == 0 else -1.0
        v_dir = 1.0 if (self.scene.index // 2) % 2 == 0 else -1.0
        cx = base.width / 2.0 + h_dir * (p - 0.5) * (base.width - vw) * 0.9
        cy = base.height / 2.0 + v_dir * (p - 0.5) * (base.height - vh) * 0.6
        left = max(0.0, min(base.width - vw, cx - vw / 2.0))
        top = max(0.0, min(base.height - vh, cy - vh / 2.0))
        frame = base.crop((left, top, left + vw, top + vh)).resize((W, H), Image.Resampling.BILINEAR)
        # Tinte suave por escena para diferenciar imagenes repetidas.
        tint = Image.new("RGB", (W, H), self.accent)
        frame = Image.blend(frame, tint, 0.08)
        d = ImageDraw.Draw(frame)
        if self.scene.kind == "hook":
            self._draw_overlay_title(d, t)
        elif self.scene.kind == "outro":
            self._draw_overlay_outro(d, t)
        return frame

    def _draw_overlay_title(self, d: ImageDraw.ImageDraw, t: float) -> None:
        progress = ease_out_cubic(t / 0.45)
        top = 170 - (1 - progress) * 70
        fill = mix(self.theme["top"], self.accent, 0.25 + 0.75 * progress)
        draw_text_lines(
            d, self.title_lines, self.title_font, cx=W / 2, top=top,
            line_height=self.title_font.size * 1.02, fill=fill, stroke_width=11, shadow=(6, 9),
        )

    def _draw_overlay_outro(self, d: ImageDraw.ImageDraw, t: float) -> None:
        title_font = self.font("display", 176)
        draw_text_lines(
            d, ["¡SÍGUEME!"], title_font, cx=W / 2, top=150, line_height=158,
            fill=self.accent, stroke_width=13, shadow=(7, 10),
        )
        draw_pill(
            d, W / 2, 392, "MÁS HISTORIAS CADA DÍA", self.font("black", 41), fill=self.accent2, fg=INK,
            pad_x=32, pad_y=13, outline=INK, outline_width=4,
        )
        for i in range(5):
            sx = 250 + i * 142 + 30 * math.sin(t * 1.3 + i * 1.9)
            sy = 540 + 36 * math.sin(t * 1.7 + i * 2.3)
            draw_star_at(d, sx, sy, 12 + 4 * pulse(t * 2.4 + i), mix(self.accent2, WHITE, 0.35))

    def _draw_chrome(self, d: ImageDraw.ImageDraw) -> None:
        brand_text = self.brand.upper()
        font = self.font("black", 27)
        w = d.textlength(brand_text, font=font)
        x0, y0 = 46, 56
        box = (x0, y0, x0 + w + 74, y0 + 58)
        d.rounded_rectangle((box[0] + 4, box[1] + 5, box[2] + 4, box[3] + 5), radius=29, fill="#030614")
        d.rounded_rectangle(box, radius=29, fill=mix(self.theme["top"], "#000000", 0.35), outline=self.accent, width=3)
        draw_star_at(d, x0 + 32, y0 + 29, 15, self.accent)
        d.text((x0 + 56, y0 + 29), brand_text, font=font, fill=WHITE, anchor="lm")
        counter = f"{self.scene.index + 1}/{self.total_scenes}"
        cfont = self.font("black", 28)
        cw = d.textlength(counter, font=cfont)
        cbox = (W - 46 - cw - 40, y0 + 4, W - 46, y0 + 54)
        d.rounded_rectangle((cbox[0] + 4, cbox[1] + 5, cbox[2] + 4, cbox[3] + 5), radius=25, fill="#030614")
        d.rounded_rectangle(cbox, radius=25, fill=mix(self.theme["top"], "#000000", 0.35), outline=mix(self.accent, self.theme["top"], 0.35), width=3)
        d.text(((cbox[0] + cbox[2]) / 2, (cbox[1] + cbox[3]) / 2), counter, font=cfont, fill=WHITE, anchor="mm")

    def _badge(self, d: ImageDraw.ImageDraw, cx: float, cy: float, key: str | None = None, *, max_width: float = 600) -> None:
        """Etiqueta con la cifra o dato clave de la idea (fondo accent, texto oscuro)."""
        text = str(key if key is not None else self.scene.key).strip()
        if not text:
            return
        font, lines = fit_lines(
            text, self.fonts_dir / FONT_NAMES["black"], max_width=max_width - 96, max_lines=1,
            sizes=[60, 54, 48, 42, 37, 33, 29, 26],
        )
        line = lines[0]
        width = font.getlength(line)
        pad_l, pad_r, height = 74, 34, font.size + 34
        box = (cx - (width + pad_l + pad_r) / 2, cy - height / 2, cx + (width + pad_l + pad_r) / 2, cy + height / 2)
        d.rounded_rectangle((box[0] + 6, box[1] + 8, box[2] + 6, box[3] + 8), radius=28, fill="#030614")
        d.rounded_rectangle(box, radius=28, fill=self.accent, outline=INK, width=5)
        draw_star_at(d, box[0] + 38, cy, 17, INK, INK)
        d.text((box[0] + pad_l, cy - 1), line, font=font, fill=INK, anchor="lm")

    def _heading(self, d: ImageDraw.ImageDraw) -> None:
        kicker = f"IDEA {self.scene.index}"
        draw_pill(
            d, W / 2, 196, kicker, self.font("black", 31), fill=self.accent, fg=INK,
            pad_x=25, pad_y=8, outline=INK, outline_width=4, shadow=True,
        )
        draw_text_lines(
            d, self.heading_lines, self.heading_font, cx=W / 2, top=236,
            line_height=self.heading_font.size * 1.08, fill=WHITE, stroke_width=8,
        )

    # ------------------------------------------------------------------ #
    # Personaje
    # ------------------------------------------------------------------ #
    def _character(
        self, d: ImageDraw.ImageDraw, t: float, *, x: float, feet_y: float, facing: int = 1,
        kind: str = "idea", accent: str | None = None, scale: float = 1.0,
    ) -> None:
        acc = accent or self.accent
        if kind == "wave":
            draw_stickman(d, x, feet_y, t=t, pose="wave", facing=facing, accent=acc, scale=scale)
            return
        if t < 0.85:
            draw_stickman(d, x, feet_y, t=t, pose="walk", facing=facing, accent=acc, scale=scale)
            return
        jump_at = self.dur * (0.52 if kind == "idea" else 0.56)
        jump_len = 0.56
        if jump_at <= t < jump_at + jump_len:
            draw_stickman(d, x, feet_y, t=t - jump_at, pose="jump", facing=facing, accent=acc, scale=scale)
        else:
            draw_stickman(d, x, feet_y, t=t, pose="point", facing=facing, accent=acc, scale=scale)

    # ------------------------------------------------------------------ #
    # Portada (gancho)
    # ------------------------------------------------------------------ #
    def _draw_hook(self, d: ImageDraw.ImageDraw, frame: Image.Image, t: float) -> None:
        th = self.theme
        # Planeta anillado protagonista.
        py = 735 + 10 * math.sin(t * 1.5)
        draw_planet(d, 838, py, 132, "#F6B44A", "#FFE3A3", "#A85C1C", ring="#FFE9B8", ring_light="#FFFFFF", ring_tilt=0.34, bands=True)
        draw_planet(d, 622, 640 + 6 * math.sin(t * 1.8 + 1), 34, "#9BD8FF", "#E6F6FF", "#2A6C9E")
        # Estrellas fugaces decorativas.
        for i in range(3):
            sx = 90 + i * 280 + ((t * 40 + i * 60) % 80)
            sy = 560 + i * 34
            draw_star_at(d, sx, sy, 13 + 3 * pulse(t * 2 + i), mix(th["accent"], "#FFFFFF", 0.5))

        # Suelo curvo.
        gy = 2260 - math.sqrt(max(0.0, 1000.0 ** 2 - 180.0 ** 2))
        draw_ground_arc(d, 540, 2260, 1000, 1260, th["ground"], th["ground_rim"], rim_width=13)

        # Telescopio apuntando al planeta.
        pivot = (708.0, 1108.0)
        tip = (800.0, 842.0)
        angle = math.atan2(tip[1] - pivot[1], tip[0] - pivot[0])
        for foot in ((626, 1300), (784, 1312), (708, 1322)):
            _seg(d, pivot, foot, 15, "#C9D6F5", edge=7)
        mid = ((pivot[0] + tip[0]) / 2, (pivot[1] + tip[1]) / 2)
        nx, ny = -math.sin(angle), math.cos(angle)
        ux, uy = math.cos(angle), math.sin(angle)
        half_len, half_w = 122.0, 41.0
        rect = [
            (mid[0] - ux * half_len - nx * half_w, mid[1] - uy * half_len - ny * half_w),
            (mid[0] + ux * half_len - nx * half_w, mid[1] + uy * half_len - ny * half_w),
            (mid[0] + ux * half_len + nx * half_w, mid[1] + uy * half_len + ny * half_w),
            (mid[0] - ux * half_len + nx * half_w, mid[1] - uy * half_len + ny * half_w),
        ]
        d.polygon(rect, fill=self.accent2, outline=INK, width=9)
        band1 = (mid[0] - ux * 55 - nx * half_w, mid[1] - uy * 55 - ny * half_w)
        band2 = (mid[0] - ux * 55 + nx * half_w, mid[1] - uy * 55 + ny * half_w)
        _seg(d, band1, band2, 12, INK, edge=0)
        d.ellipse((tip[0] - 34, tip[1] - 34, tip[0] + 34, tip[1] + 34), fill="#0B2C4A", outline=INK, width=9)
        d.ellipse((tip[0] - 21, tip[1] - 21, tip[0] + 21, tip[1] + 21), fill="#B8F4FF")
        d.ellipse((pivot[0] - 24, pivot[1] - 24, pivot[0] + 24, pivot[1] + 24), fill=INK)

        # Personaje: entra caminando, señala y salta.
        cx = 84 + (342 - 84) * ease_out_cubic(t / 1.0) if t < 1.0 else 342.0
        self._character(d, t, x=cx, feet_y=gy + 8, facing=1, kind="hook", accent=self.accent)

        # Título llamativo con entrada desde arriba.
        progress = ease_out_cubic(t / 0.45)
        top = 150 - (1 - progress) * 70
        alpha_color = mix(th["top"], self.accent, 0.25 + 0.75 * progress)
        draw_text_lines(
            d, self.title_lines, self.title_font, cx=W / 2, top=top,
            line_height=self.title_font.size * 1.02, fill=alpha_color, stroke_width=11,
            shadow=(6, 9),
        )

    # ------------------------------------------------------------------ #
    # Cierre (outro)
    # ------------------------------------------------------------------ #
    def _draw_outro(self, d: ImageDraw.ImageDraw, frame: Image.Image, t: float) -> None:
        th = self.theme
        title_font = self.font("display", 196)
        draw_text_lines(
            d, ["¡SÍGUEME!"], title_font, cx=W / 2, top=150, line_height=170,
            fill=self.accent, stroke_width=13, shadow=(7, 10),
        )
        sub_font = self.font("black", 41)
        draw_pill(
            d, W / 2, 405, "MÁS HISTORIAS CADA DÍA", sub_font, fill=th["accent2"], fg=INK,
            pad_x=32, pad_y=13, outline=INK, outline_width=4,
        )

        # Planeta decorativo arriba a la izquierda.
        draw_planet(d, 196, 700 + 9 * math.sin(t * 1.6), 78, "#9AD8FF", "#E6F6FF", "#2A6C9E", ring=None)
        draw_planet(d, 880, 630 + 8 * math.sin(t * 1.3 + 1), 46, "#FF8FAB", "#FFD0DC", "#8A2C4E")

        # Suelo.
        draw_ground_arc(d, 540, 2260, 1000, 1260, th["ground"], th["ground_rim"], rim_width=13)
        ground_y = 2260 - math.sqrt(max(0.0, 1000.0 ** 2 - 90.0 ** 2))

        # Cohete despegando a la derecha.
        rx, rcy = 822.0, 930.0 - 16 * ease_in_out(clamp(t / max(self.dur, 0.1)))
        by = rcy + 160
        flick = math.sin(t * 21.0)
        d.polygon(
            [(rx - 44, by), (rx + 44, by), (rx + 10 * math.sin(t * 17), by + 190 + 26 * flick)],
            fill="#FF8C1A", outline=INK, width=8,
        )
        d.polygon(
            [(rx - 22, by + 4), (rx + 22, by + 4), (rx + 7 * math.sin(t * 19 + 1), by + 116 + 16 * flick)],
            fill="#FFE066",
        )
        rng = random.Random(31)
        for i in range(6):
            puff_t = (t * 0.55 + i / 6.0) % 1.0
            px = rx - 150 * puff_t + 45 * math.sin(i * 2.1 + t)
            py = by + 90 + 150 * puff_t + 20 * math.cos(i * 1.7)
            pr = 26 + 40 * puff_t
            d.ellipse((px - pr, py - pr, px + pr, py + pr), fill=mix(th["bottom"], "#DDE6FF", 0.30 + 0.35 * puff_t))
        d.polygon([(rx - 68, rcy + 46), (rx - 142, rcy + 162), (rx - 68, rcy + 126)], fill="#FF5D73", outline=INK, width=8)
        d.polygon([(rx + 68, rcy + 46), (rx + 142, rcy + 162), (rx + 68, rcy + 126)], fill="#FF5D73", outline=INK, width=8)
        d.polygon([(rx - 62, rcy - 92), (rx, rcy - 222), (rx + 62, rcy - 92)], fill="#FF5D73", outline=INK, width=9)
        d.rounded_rectangle((rx - 72, rcy - 104, rx + 72, rcy + 154), radius=58, fill="#F7F9FF", outline=INK, width=9)
        d.rounded_rectangle((rx - 71, rcy + 96, rx + 71, rcy + 130), radius=14, fill="#FF5D73")
        d.ellipse((rx - 44, rcy - 26, rx + 44, rcy + 62), fill="#39C6F4", outline=INK, width=10)
        d.arc((rx - 30, rcy - 14, rx + 28, rcy + 46), 200, 262, fill=WHITE, width=8)

        # Personaje: saluda y salta de alegría.
        cyc = t % 2.6
        if cyc < 1.9:
            draw_stickman(d, 430, ground_y + 8, t=t, pose="wave", facing=1, accent=self.accent, scale=1.08)
        else:
            draw_stickman(d, 430, ground_y + 8, t=cyc - 1.9, pose="jump", facing=1, accent=self.accent, scale=1.08)

        # Destellos.
        for i in range(5):
            sx = 250 + i * 142 + 30 * math.sin(t * 1.3 + i * 1.9)
            sy = 560 + 36 * math.sin(t * 1.7 + i * 2.3)
            draw_star_at(d, sx, sy, 12 + 4 * pulse(t * 2.4 + i), mix(self.accent2, WHITE, 0.35))

    # ------------------------------------------------------------------ #
    # Ideas
    # ------------------------------------------------------------------ #
    def _draw_idea(self, d: ImageDraw.ImageDraw, frame: Image.Image, t: float) -> None:
        self._heading(d)
        visual = str(self.scene.visual)
        painter: Callable[[ImageDraw.ImageDraw, float], None] | None = getattr(self, f"_visual_{visual}", None)
        if painter is None:
            painter = self._visual_screen
        painter(d, t)

    # -- órbitas -------------------------------------------------------- #
    def _visual_orbit(self, d: ImageDraw.ImageDraw, t: float) -> None:
        cx, cy = 590.0, 862.0
        for rx, ry in ((420, 158), (318, 116), (224, 80)):
            d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), outline=mix(self.theme["star_dim"], self.theme["bottom"], 0.35), width=5)
        # Sol con rayos.
        for i in range(14):
            ang = i * math.tau / 14 + t * 0.35
            r1, r2 = 114, 142 + 10 * math.sin(t * 3 + i)
            d.line((cx + math.cos(ang) * r1, cy + math.sin(ang) * r1, cx + math.cos(ang) * r2, cy + math.sin(ang) * r2), fill="#FFB020", width=8)
        d.ellipse((cx - 106, cy - 106, cx + 106, cy + 106), fill="#FFC93C", outline=INK, width=9)
        d.ellipse((cx - 78, cy - 82, cx + 18, cy + 10), fill="#FFE38A")
        d.arc((cx - 92, cy - 92, cx + 92, cy + 92), 18, 120, fill="#E08A1E", width=13)
        # Planetas en órbita.
        specs = [
            (420, 158, 0.55, 0.5, 36, "#5EF2D6", "#C4FFF4", "#0B5C74", False),
            (318, 116, -0.82, 2.5, 27, "#FF8FAB", "#FFD6E0", "#7A2346", True),
            (224, 80, 0.95, 4.2, 21, "#FFD43B", "#FFF0AE", "#8A5A10", False),
        ]
        for rx, ry, speed, phase, r, base, light, dark, has_ring in specs:
            ang = t * speed + phase
            px, py = cx + rx * math.cos(ang), cy + ry * math.sin(ang)
            draw_planet(d, px, py, r, base, light, dark, ring=("#E6F6FF" if has_ring else None), ring_light="#FFFFFF", ring_tilt=0.3)
            if has_ring:
                d.ellipse((px + 30, py - 22, px + 42, py - 10), fill=WHITE)
        draw_planet(d, 904, 596 + 8 * math.sin(t * 1.4), 62, "#8FA8FF", "#D6E0FF", "#2E3E8A", ring="#FFE9B8", ring_light=WHITE)
        self._character(d, t, x=172, feet_y=1392, facing=1)
        self._badge(d, 630, 1322, max_width=620)

    # -- planetas ------------------------------------------------------- #
    def _visual_planets(self, d: ImageDraw.ImageDraw, t: float) -> None:
        draw_planet(
            d, 344, 862 + 10 * math.sin(t * 1.6), 172, "#F6B44A", "#FFE3A3", "#A85C1C",
            ring="#FFE9B8", ring_light="#FFFFFF", ring_tilt=0.34, bands=True,
        )
        draw_planet(d, 770, 760 + 8 * math.sin(t * 1.9 + 1.2), 94, "#4CC9F0", "#C9F6FF", "#155E8A")
        draw_planet(d, 800, 1075 + 10 * math.sin(t * 1.3 + 0.5), 44, "#D9D7E8", "#FFFFFF", "#5E6288")
        draw_planet(d, 900, 590 + 7 * math.sin(t * 2.0), 34, "#FF8FAB", "#FFD6E0", "#7A2346")
        for i, (sx, sy, sr) in enumerate(((600, 590, 15), (170, 720, 12), (940, 1010, 14), (520, 1130, 11))):
            draw_star_at(d, sx, sy, sr + 4 * pulse(t * 2.2 + i), mix(self.accent, WHITE, 0.45))
        self._character(d, t, x=168, feet_y=1392, facing=1)
        self._badge(d, 640, 1322, max_width=600)

    # -- cohete --------------------------------------------------------- #
    def _rocket(self, d: ImageDraw.ImageDraw, cx: float, cy: float, t: float, *, scale: float = 1.0, smoke: bool = True, theme: dict[str, str] | None = None) -> None:
        th = theme or self.theme
        s = scale
        by = cy + 160 * s
        flick = math.sin(t * 21.0)
        if smoke:
            for i in range(5):
                puff_t = (t * 0.6 + i / 5.0) % 1.0
                px = cx - 140 * s * puff_t + 36 * s * math.sin(i * 2.1 + t)
                py = by + 80 * s + 130 * s * puff_t + 16 * s * math.cos(i * 1.7)
                pr = (22 + 34 * puff_t) * s
                d.ellipse((px - pr, py - pr, px + pr, py + pr), fill=mix(th["bottom"], "#DDE6FF", 0.28 + 0.3 * puff_t))
        d.polygon([(cx - 44 * s, by - 4), (cx + 44 * s, by - 4), (cx + 10 * s * math.sin(t * 17), by + (184 + 24 * flick) * s)], fill="#FF8C1A", outline=INK, width=max(5, int(8 * s)))
        d.polygon([(cx - 21 * s, by), (cx + 21 * s, by), (cx + 7 * s * math.sin(t * 19 + 1), by + (112 + 15 * flick) * s)], fill="#FFE066")
        d.polygon([(cx - 68 * s, cy + 44 * s), (cx - 140 * s, cy + 160 * s), (cx - 68 * s, cy + 124 * s)], fill="#FF5D73", outline=INK, width=max(5, int(8 * s)))
        d.polygon([(cx + 68 * s, cy + 44 * s), (cx + 140 * s, cy + 160 * s), (cx + 68 * s, cy + 124 * s)], fill="#FF5D73", outline=INK, width=max(5, int(8 * s)))
        d.polygon([(cx - 62 * s, cy - 92 * s), (cx, cy - 220 * s), (cx + 62 * s, cy - 92 * s)], fill="#FF5D73", outline=INK, width=max(5, int(9 * s)))
        d.rounded_rectangle((cx - 72 * s, cy - 104 * s, cx + 72 * s, cy + 152 * s), radius=58 * s, fill="#F7F9FF", outline=INK, width=max(5, int(9 * s)))
        d.rounded_rectangle((cx - 71 * s, cy + 94 * s, cx + 71 * s, cy + 128 * s), radius=14 * s, fill="#FF5D73")
        d.ellipse((cx - 44 * s, cy - 26 * s, cx + 44 * s, cy + 62 * s), fill="#39C6F4", outline=INK, width=max(5, int(10 * s)))
        d.arc((cx - 29 * s, cy - 13 * s, cx + 28 * s, cy + 46 * s), 200, 262, fill=WHITE, width=max(4, int(8 * s)))

    def _visual_rocket(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        rng = random.Random(77)
        for i in range(15):
            x = rng.uniform(40, W - 40)
            y = (rng.uniform(0, 820) + t * (260 + i * 16)) % 820 + 500
            length = rng.uniform(34, 78)
            d.line((x, y, x, y + length), fill=mix(th["star_dim"], "#FFFFFF", 0.45), width=4)
        draw_planet(d, 158, 640 + 8 * math.sin(t * 1.4), 58, "#8FA8FF", "#D6E0FF", "#2E3E8A", ring="#FFE9B8", ring_light=WHITE)
        cy = 888 - 34 * ease_in_out(clamp(t / max(self.dur, 0.1))) + 7 * math.sin(t * 5.0)
        self._rocket(d, 622, cy, t, scale=1.0, smoke=True)
        draw_stickman(d, 196, 1392, t=t, pose="jump", facing=1, accent=self.accent)
        self._badge(d, 600, 1322, max_width=580)

    # -- telescopio ----------------------------------------------------- #
    def _visual_telescope(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        # Planeta objetivo con anillos.
        px, py = 822.0, 668.0 + 9 * math.sin(t * 1.5)
        draw_planet(d, px, py, 108, "#FF9F5A", "#FFD8AE", "#8A3E1C", ring="#FFE9B8", ring_light=WHITE, ring_tilt=0.35, bands=True)
        draw_planet(d, 618, 576 + 6 * math.sin(t * 1.9), 30, "#B8C6FF", "#EDF1FF", "#4A5AA8")
        for i, (sx, sy) in enumerate(((720, 520), (960, 880), (430, 640), (250, 560))):
            draw_star_at(d, sx, sy, 12 + 4 * pulse(t * 2 + i), mix(th["accent"], WHITE, 0.4))

        # Línea de visión punteada, animada hacia el planeta.
        start, end = (676.0, 1010.0), (772.0, 742.0)
        points = []
        for k in range(15):
            f = (k + ((t * 1.7) % 1.0)) / 15.0
            if f < 0.95:
                points.append((start[0] + (end[0] - start[0]) * f, start[1] + (end[1] - start[1]) * f))
        for p in points:
            d.ellipse((p[0] - 6, p[1] - 6, p[0] + 6, p[1] + 6), fill=mix(self.accent, WHITE, 0.5))

        # Telescopio y trípode.
        pivot = (606.0, 1134.0)
        tip = (722.0, 918.0)
        for foot in ((522, 1392), (682, 1398), (606, 1402)):
            _seg(d, pivot, foot, 14, "#C9D6F5", edge=7)
        angle = math.atan2(tip[1] - pivot[1], tip[0] - pivot[0])
        ux, uy = math.cos(angle), math.sin(angle)
        nx, ny = -uy, ux
        mid = ((pivot[0] + tip[0]) / 2, (pivot[1] + tip[1]) / 2)
        half_len, half_w = 132.0, 43.0
        rect = [
            (mid[0] - ux * half_len - nx * half_w, mid[1] - uy * half_len - ny * half_w),
            (mid[0] + ux * half_len - nx * half_w, mid[1] + uy * half_len - ny * half_w),
            (mid[0] + ux * half_len + nx * half_w, mid[1] + uy * half_len + ny * half_w),
            (mid[0] - ux * half_len + nx * half_w, mid[1] - uy * half_len + ny * half_w),
        ]
        d.polygon(rect, fill=self.accent, outline=INK, width=9)
        _seg(d, (mid[0] - ux * 58 - nx * half_w, mid[1] - uy * 58 - ny * half_w), (mid[0] - ux * 58 + nx * half_w, mid[1] - uy * 58 + ny * half_w), 12, INK, edge=0)
        d.ellipse((tip[0] - 36, tip[1] - 36, tip[0] + 36, tip[1] + 36), fill="#0B2C4A", outline=INK, width=9)
        d.ellipse((tip[0] - 22, tip[1] - 22, tip[0] + 22, tip[1] + 22), fill="#B8F4FF")
        d.ellipse((pivot[0] - 24, pivot[1] - 24, pivot[0] + 24, pivot[1] + 24), fill=INK)
        d.ellipse((pivot[0] - 11, pivot[1] - 11, pivot[0] + 11, pivot[1] + 11), fill=self.accent2)
        self._character(d, t, x=276, feet_y=1398, facing=1)
        self._badge(d, 566, 1320, max_width=560)

    # -- comparación ---------------------------------------------------- #
    def _visual_scale(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        card_fill = mix(th["mid"], "#000000", 0.30)
        # Tarjeta izquierda (grande).
        d.rounded_rectangle((258, 596, 600, 1082), radius=40, fill="#030614")
        d.rounded_rectangle((250, 586, 592, 1072), radius=40, fill=card_fill, outline=self.accent, width=7)
        # Tarjeta derecha (pequeña).
        d.rounded_rectangle((636, 596, 978, 1082), radius=40, fill="#030614")
        d.rounded_rectangle((628, 586, 970, 1072), radius=40, fill=card_fill, outline=self.accent2, width=7)

        # Iconos: planeta grande vs. pequeño, con anillos/barras comparativas.
        bob = 8 * math.sin(t * 2.0)
        draw_planet(d, 421, 786 + bob, 102, "#FF8FAB", "#FFD0DC", "#8A2C4E", ring="#FFE9B8", ring_light=WHITE, ring_tilt=0.32, bands=True)
        draw_planet(d, 799, 820 - bob * 0.7, 47, "#5EF2D6", "#C4FFF4", "#0B5C74")
        d.rounded_rectangle((326, 958, 516, 1002), radius=22, fill=mix(card_fill, self.accent, 0.25))
        d.rounded_rectangle((326, 958, 516, 1002), radius=22, fill=self.accent)
        d.rounded_rectangle((718, 968, 880, 1002), radius=17, fill=mix(card_fill, self.accent2, 0.25))
        d.rounded_rectangle((718, 968, 812, 1002), radius=17, fill=self.accent2)

        # Insignia central "VS".
        d.ellipse((548, 782, 668, 902), fill="#030614")
        d.ellipse((540, 772, 660, 892), fill=WHITE, outline=INK, width=8)
        d.text((600, 830), "VS", font=self.font("display", 62), fill=INK, anchor="mm")

        for i, (sx, sy) in enumerate(((300, 640), (906, 640), (600, 620), (226, 880), (1000, 900))):
            draw_star_at(d, sx, sy, 12 + 4 * pulse(t * 2.1 + i), mix(self.accent, WHITE, 0.4))
        self._character(d, t, x=150, feet_y=1396, facing=1)
        self._badge(d, 590, 1172, max_width=680)

    # -- reloj ---------------------------------------------------------- #
    def _visual_clock(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        cx, cy, r = 590.0, 862.0, 208.0
        # Órbita exterior con planeta.
        ox, oy = 400.0, 150.0
        d.ellipse((cx - ox, cy - oy, cx + ox, cy + oy), outline=mix(th["star_dim"], th["bottom"], 0.35), width=5)
        ang = t * 1.15 + 0.5
        draw_planet(d, cx + ox * math.cos(ang), cy + oy * math.sin(ang), 30, "#FF8FAB", "#FFD6E0", "#7A2346", ring="#FFFFFF", ring_light=WHITE, ring_tilt=0.3)
        # Caja del reloj.
        d.ellipse((cx - r - 8, cy - r - 4, cx + r + 8, cy + r + 12), fill="#030614")
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=mix(th["bottom"], "#050818", 0.45), outline=self.accent, width=16)
        d.ellipse((cx - 180, cy - 180, cx + 180, cy + 180), fill="#F8FAFF", outline=INK, width=7)
        for i in range(60):
            a = i * math.tau / 60 - math.pi / 2
            major = i % 5 == 0
            r1 = 146 if major else 158
            r2 = 170
            d.line((cx + math.cos(a) * r1, cy + math.sin(a) * r1, cx + math.cos(a) * r2, cy + math.sin(a) * r2), fill=INK, width=9 if major else 4)
        for label, a in (("12", -math.pi / 2), ("3", 0.0), ("6", math.pi / 2), ("9", math.pi)):
            d.text((cx + math.cos(a) * 114, cy + math.sin(a) * 114), label, font=self.font("black", 44), fill=INK, anchor="mm")
        # Agujas.
        for speed, length, width, color in ((0.55, 96, 17, INK), (1.7, 140, 11, "#1E3A8A"), (3.6, 154, 6, "#E4572E")):
            a = t * speed - math.pi / 2 + 0.6
            ex, ey = cx + math.cos(a) * length, cy + math.sin(a) * length
            d.line((cx, cy, ex, ey), fill=color, width=width)
            d.ellipse((ex - width * 0.7, ey - width * 0.7, ex + width * 0.7, ey + width * 0.7), fill=color)
        d.ellipse((cx - 16, cy - 16, cx + 16, cy + 16), fill=self.accent, outline=INK, width=6)
        self._character(d, t, x=158, feet_y=1392, facing=1)
        self._badge(d, 590, 1322, max_width=640)

    # -- agujero negro -------------------------------------------------- #
    def _visual_blackhole(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        cx, cy = 600.0, 874.0
        rings = [(392, 132, "#B23A8C", 8), (330, 108, "#FF8C42", 18), (288, 92, "#FFD166", 11)]
        for rx, ry, color, width in rings:
            d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), outline=color, width=width)
        # Estrellas atrapadas en órbita.
        for i in range(9):
            ang = t * 1.45 + i * math.tau / 9
            px, py = cx + 410 * math.cos(ang), cy + 140 * math.sin(ang)
            col = mix(self.accent, WHITE, 0.35 + 0.4 * pulse(t * 2 + i))
            d.ellipse((px - 6, py - 6, px + 6, py + 6), fill=col)
        # Esfera negra.
        d.ellipse((cx - 168, cy - 168, cx + 168, cy + 168), fill="#03040C")
        d.ellipse((cx - 162, cy - 162, cx + 162, cy + 162), outline="#FFB347", width=7)
        # Mitad delantera del disco (pasa por delante de la esfera).
        for rx, ry, color, width in rings:
            d.arc((cx - rx, cy - ry, cx + rx, cy + ry), 0, 180, fill=color, width=width)
        d.arc((cx - 392, cy - 150, cx + 392, cy + 150), 195, 345, fill="#FFB347", width=5)
        for i, (sx, sy) in enumerate(((210, 600), (960, 620), (270, 1150), (910, 1110))):
            draw_star_at(d, sx, sy, 13 + 4 * pulse(t * 2.3 + i), mix(th["accent"], WHITE, 0.45))
        self._character(d, t, x=160, feet_y=1392, facing=1)
        self._badge(d, 600, 1322, max_width=600)

    # -- pantalla ------------------------------------------------------- #
    def _visual_screen(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        off = 7 * math.sin(t * 2.1)
        x0, y0, x1, y1 = 196.0, 574.0 + off, 826.0, 1136.0 + off
        d.rounded_rectangle((x0 + 12, y0 + 16, x1 + 12, y1 + 16), radius=58, fill="#030614")
        d.rounded_rectangle((x0, y0, x1, y1), radius=58, fill="#0A0F2E", outline=self.accent, width=14)
        d.rounded_rectangle((x0 + 30, y0 + 34, x1 - 30, y1 - 34), radius=36, fill=mix(th["mid"], "#060A24", 0.45))
        d.ellipse((524, y0 + 13, 548, y0 + 37), fill=mix(self.accent, INK, 0.25))
        d.rounded_rectangle((560, y0 + 19, 660, y0 + 31), radius=6, fill="#27305C")

        # Icono animado: átomo / sistema con órbitas.
        icx, icy = 511.0, y0 + 168
        for i, rot in enumerate((0.0, 0.55, -0.55)):
            rx, ry = 108.0, 40.0
            pts = []
            for k in range(49):
                a = k * math.tau / 48
                ex, ey = rx * math.cos(a), ry * math.sin(a)
                pts.append((icx + ex * math.cos(rot) - ey * math.sin(rot), icy + ex * math.sin(rot) + ey * math.cos(rot)))
            d.line(pts, fill=mix(self.accent2, "#FFFFFF", 0.2 + 0.3 * (i == 0)), width=6)
            ea = t * (1.8 + i * 0.3) + i * 2.1
            ex, ey = rx * math.cos(ea), ry * math.sin(ea)
            px, py = icx + ex * math.cos(rot) - ey * math.sin(rot), icy + ex * math.sin(rot) + ey * math.cos(rot)
            d.ellipse((px - 11, py - 11, px + 11, py + 11), fill=self.accent, outline=INK, width=4)
        d.ellipse((icx - 24, icy - 24, icx + 24, icy + 24), fill=self.accent2, outline=INK, width=5)

        # Texto clave dentro de la pantalla.
        key_text = str(self.scene.key or self.scene.label or self.title).strip()
        font, lines = fit_lines(
            key_text, self.fonts_dir / FONT_NAMES["black"], max_width=540, max_lines=2,
            sizes=[88, 78, 68, 60, 52, 46, 40, 34, 30], max_chars=42,
        )
        top = y0 + (285 if len(lines) == 1 else 258)
        draw_text_lines(
            d, lines, font, cx=511, top=top, line_height=font.size * 1.1,
            fill=mix(self.accent, WHITE, 0.25), stroke_width=0, shadow=(4, 5),
        )
        # Indicadores decorativos animados.
        for i in range(3):
            col = mix(self.accent2, self.accent, pulse(t * 2.6 - i * 0.8))
            d.rounded_rectangle((438 + i * 50, y1 - 92, 474 + i * 50, y1 - 70), radius=11, fill=mix(tuple(col), self.theme["mid"], 0.2))
        # Destellos fuera de la pantalla.
        for i, (sx, sy) in enumerate(((140, 620), (892, 690), (120, 1040), (884, 1040))):
            draw_star_at(d, sx, sy, 13 + 4 * pulse(t * 2.0 + i), mix(self.accent, WHITE, 0.4))
        self._character(d, t, x=902, feet_y=1392, facing=-1)

    # -- chip ----------------------------------------------------------- #
    def _visual_chip(self, d: ImageDraw.ImageDraw, t: float) -> None:
        cx, cy, half = 590.0, 858.0, 178.0
        x0, y0, x1, y1 = cx - half, cy - half, cx + half, cy + half
        pin_ys = [y0 + 32 + i * 58 for i in range(6)]
        pin_fill = mix(self.accent2, self.theme["bottom"], 0.15)
        for py in pin_ys:
            _seg(d, (x0 - 44, py), (x0, py), 12, pin_fill, edge=6)
            _seg(d, (x1, py), (x1 + 44, py), 12, pin_fill, edge=6)
        for i, px in enumerate((x0 + 50, x0 + 128, x0 + 206, x0 + 284)):
            _seg(d, (px, y0 - 44), (px, y0), 12, pin_fill, edge=6)
            _seg(d, (px, y1), (px, y1 + 44), 12, pin_fill, edge=6)

        # Circuitos animados a izquierda y derecha.
        pulses = []
        for side in (-1, 1):
            edge_x = x0 - 44 if side < 0 else x1 + 44
            for i, py in enumerate((pin_ys[1], pin_ys[3], pin_ys[5])):
                end_x = edge_x + side * 150
                end_y = py + (70 if i == 0 else (-70 if i == 2 else 0))
                path = [(edge_x, py), (edge_x + side * 60, py), (end_x, end_y)]
                d.line(path, fill=mix(self.accent2, self.theme["bottom"], 0.45), width=7, joint="curve")
                d.ellipse((end_x - 14, end_y - 14, end_x + 14, end_y + 14), fill=mix(self.theme["bottom"], "#050818", 0.3), outline=self.accent2, width=5)
                pulses.append((path, (i * 0.37 + (0.2 if side > 0 else 0.0))))
        for path, phase in pulses:
            f = (t * 0.55 + phase) % 1.0
            (ax, ay), (bx, by), (cx2, cy2) = path
            l1 = math.hypot(bx - ax, by - ay)
            l2 = math.hypot(cx2 - bx, cy2 - by)
            dist = f * (l1 + l2)
            if dist <= l1:
                px, py = ax + (bx - ax) * dist / max(l1, 1e-6), ay + (by - ay) * dist / max(l1, 1e-6)
            else:
                px, py = bx + (cx2 - bx) * (dist - l1) / max(l2, 1e-6), by + (cy2 - by) * (dist - l1) / max(l2, 1e-6)
            d.ellipse((px - 12, py - 12, px + 12, py + 12), fill=mix(self.accent, WHITE, 0.35))

        # Cuerpo del chip.
        d.rounded_rectangle((x0 + 10, y0 + 14, x1 + 10, y1 + 14), radius=50, fill="#030614")
        d.rounded_rectangle((x0, y0, x1, y1), radius=50, fill="#111A45", outline=self.accent, width=12)
        glow = 8 * pulse(t * 3.0)
        d.rounded_rectangle((x0 + 62 - glow, y0 + 62 - glow, x1 - 62 + glow, y1 - 62 + glow), radius=34, fill=mix(self.accent, WHITE, 0.12 + 0.22 * pulse(t * 3.0)), outline=INK, width=6)
        d.text((cx, cy - 2), "BIT", font=self.font("black", 62), fill=INK, anchor="mm")
        for i, (sx, sy) in enumerate(((190, 570), (970, 640), (200, 1120), (950, 1100))):
            draw_star_at(d, sx, sy, 13 + 4 * pulse(t * 2.2 + i), mix(self.accent2, WHITE, 0.4))
        self._character(d, t, x=160, feet_y=1392, facing=1)
        self._badge(d, 590, 1322, max_width=620)

    # -- robot ---------------------------------------------------------- #
    def _visual_robot(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        off = 6 * math.sin(t * 2.2)
        rx, top = 676.0, 716.0 + off
        # Sombra.
        d.ellipse((560, 1344, 800, 1380), fill="#030614")
        # Piernas y pies.
        for lx in (624.0, 706.0):
            d.rounded_rectangle((lx, 1206 + off, lx + 48, 1330 + off), radius=20, fill="#C9D6F5", outline=INK, width=9)
            d.ellipse((lx - 16, 1312 + off, lx + 62, 1362 + off), fill=self.accent2, outline=INK, width=9)
        # Brazo izquierdo (abajo).
        _seg(d, (592, 986 + off), (528, 1120 + off), 30, "#C9D6F5", edge=9)
        hold = (524, 1146 + off)
        d.ellipse((hold[0] - 32, hold[1] - 32, hold[0] + 32, hold[1] + 32), fill=self.accent2, outline=INK, width=8)
        # Cuerpo.
        d.rounded_rectangle((580, 944 + off, 792, 1244 + off), radius=48, fill=self.accent, outline=INK, width=10)
        d.rounded_rectangle((628, 1000 + off, 744, 1128 + off), radius=26, fill="#0C1438", outline=INK, width=7)
        # Corazón latiendo en el pecho.
        _draw_heart(d, 686, 1058 + off, 72 + 10 * pulse(t * 5.2), fill=self.accent2, stroke=5)
        for i in range(3):
            col = mix("#5EF2D6", "#FFD43B", pulse(t * 4 + i * 1.3))
            d.rounded_rectangle((652 + i * 24, 1150 + off, 664 + i * 24, 1196 + off), radius=6, fill=col)
        # Brazo derecho saludando.
        wave = math.sin(t * 9.0) * 26
        _seg(d, (782, 990 + off), (872, 1024 + off), 30, "#C9D6F5", edge=9)
        _seg(d, (872, 1024 + off), (902 + wave, 906 + off), 28, "#C9D6F5", edge=9)
        d.ellipse((902 + wave - 32, 906 + off - 32, 902 + wave + 32, 906 + off + 32), fill=self.accent2, outline=INK, width=8)
        # Antena.
        _seg(d, (rx, top + 2), (rx, top - 62), 12, "#C9D6F5", edge=6)
        ant = mix(self.accent2, "#FFFFFF", 0.2 + 0.6 * pulse(t * 4.0))
        d.ellipse((rx - 24, top - 92, rx + 24, top - 44), fill=ant, outline=INK, width=8)
        # Cabeza.
        d.rounded_rectangle((560, top, 796, top + 198), radius=58, fill="#E9F1FF", outline=INK, width=10)
        d.rounded_rectangle((548, top + 72, 578, top + 132), radius=14, fill=self.accent2, outline=INK, width=7)
        d.rounded_rectangle((778, top + 72, 808, top + 132), radius=14, fill=self.accent2, outline=INK, width=7)
        blink = 0.12 if math.sin(t * 2.3) > 0.965 else 1.0
        for ex in (638.0, 718.0):
            eye_h = 50 * blink
            ey = top + 78
            d.rounded_rectangle((ex - 25, ey - eye_h / 2, ex + 25, ey + eye_h / 2), radius=min(24, eye_h / 2), fill="#1B2A6B", outline=INK, width=6)
            if blink > 0.5:
                d.ellipse((ex - 10 + 5 * math.sin(t * 1.8), ey - 16, ex + 4 + 5 * math.sin(t * 1.8), ey - 2), fill=WHITE)
        # Boca tipo ecualizador.
        d.rounded_rectangle((622, top + 132, 762, top + 172), radius=18, fill="#0A0F2E", outline=INK, width=7)
        for i in range(5):
            bar = 8 + 16 * abs(math.sin(t * 9 + i * 1.2))
            bx = 638 + i * 23
            d.rounded_rectangle((bx, top + 152 - bar / 2, bx + 11, top + 152 + bar / 2), radius=5, fill=self.accent)
        # Burbujas de datos.
        for i, (bx, by) in enumerate(((856, 760), (900, 850), (500, 860))):
            rr = 24 + 6 * pulse(t * 2.2 + i)
            d.ellipse((bx - rr, by - rr + off, bx + rr, by + rr + off), fill=mix(self.accent2, "#FFFFFF", 0.35), outline=INK, width=6)
            d.text((bx, by + off), str((i + int(t * 2)) % 2), font=self.font("black", 28), fill=INK, anchor="mm")
        draw_star_at(d, 360, 1010, 14 + 4 * pulse(t * 2), mix(self.accent, WHITE, 0.4))
        self._badge(d, 300, 610, max_width=500)
        self._character(d, t, x=196, feet_y=1396, facing=1, kind="wave")

    # -- satélite ------------------------------------------------------- #
    def _visual_satellite(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        # Tierra en la parte baja.
        draw_planet(d, 556, 2110, 800, "#2E86DE", "#57CC7A", "#14508C", earth=True)
        # Ondas de radio hacia la Tierra.
        for i in range(4):
            phase = (t * 2.2 - i * 0.75) % 4.0
            if phase < 2.6:
                r = 140 + i * 68
                col = mix(th["bottom"], self.accent, max(0.15, 1.0 - phase / 2.6))
                d.arc((566 - r, 900 - r, 566 + r, 900 + r), 54, 126, fill=col, width=11)
        # Satélite.
        bob = 10 * math.sin(t * 2.0)
        sx, sy = 566.0, 780.0 + bob
        d.rounded_rectangle((284, sy - 62, 482, sy + 62), radius=14, fill="#2B5BFF", outline=INK, width=9)
        d.rounded_rectangle((650, sy - 62, 848, sy + 62), radius=14, fill="#2B5BFF", outline=INK, width=9)
        for gx in (333, 382, 431, 699, 748, 797):
            x0, x1 = (284, 482) if gx < 566 else (650, 848)
            d.line((gx, sy - 58, gx, sy + 58), fill=mix("#2B5BFF", WHITE, 0.45), width=4)
        for gy in (sy - 20, sy + 22):
            d.line((290, gy, 476, gy), fill=mix("#2B5BFF", WHITE, 0.45), width=4)
            d.line((656, gy, 842, gy), fill=mix("#2B5BFF", WHITE, 0.45), width=4)
        _seg(d, (482, sy), (512, sy), 12, "#C9D6F5", edge=6)
        _seg(d, (620, sy), (650, sy), 12, "#C9D6F5", edge=6)
        d.rounded_rectangle((496, sy - 52, 636, sy + 52), radius=20, fill="#E9F1FF", outline=INK, width=9)
        d.rounded_rectangle((520, sy - 26, 612, sy + 6), radius=10, fill=self.accent, outline=INK, width=5)
        d.ellipse((544, sy + 14, 588, sy + 40), fill=self.accent2)
        # Antena y plato.
        _seg(d, (566, sy - 52), (566, sy - 100), 9, "#C9D6F5", edge=5)
        d.ellipse((546, sy - 124, 586, sy - 84), fill="#FF5D73", outline=INK, width=7)
        _seg(d, (566, sy + 52), (566, sy + 88), 12, "#C9D6F5", edge=6)
        d.pieslice((506, sy + 72, 626, sy + 132), 0, 180, fill=self.accent, outline=INK, width=8)
        # Personaje sobre una roca flotante.
        rx, ry = 150.0, 1394.0
        d.ellipse((rx - 126, ry - 10, rx + 126, ry + 44), fill=th["ground"], outline=th["ground_rim"], width=6)
        self._character(d, t, x=rx, feet_y=ry, facing=1)
        self._badge(d, 716, 1290, max_width=540)
        for i, (x, y) in enumerate(((170, 640), (950, 670), (250, 960))):
            draw_star_at(d, x, y, 13 + 4 * pulse(t * 2 + i), mix(th["accent"], WHITE, 0.45))

    # -- corazón -------------------------------------------------------- #
    def _visual_heart(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        beat = max(0.0, math.sin(t * 5.4)) ** 2
        # Anillos de latido.
        for i in range(2):
            rr = 178 + 30 * i + 26 * beat
            d.ellipse((660 - rr, 836 - rr, 660 + rr, 836 + rr), outline=mix(th["bottom"], self.accent2, 0.45 - i * 0.16 + 0.25 * beat), width=7)
        # Tres corazones (como los del pulpo) latiendo.
        beats = ((660, 836, 300, 1.0), (418, 1030, 164, 0.72), (856, 1082, 136, 0.58))
        for i, (hx, hy, width, gain) in enumerate(beats):
            hy2 = hy + 7 * math.sin(t * 2.0 + i * 1.3)
            _draw_heart(d, hx, hy2, width * (1.0 + 0.065 * gain * beat), fill=("#FF4D6D" if i == 0 else "#FF7A93" if i == 1 else "#FF9FB2"), stroke=10 if i == 0 else 8)
        # Línea de electrocardiograma bajo los corazones.
        pts = []
        for k in range(0, 61):
            f = k / 60.0
            x = 250 + f * 650
            y = 1240.0
            if 0.34 < f < 0.42:
                y -= 58 * math.sin((f - 0.34) / 0.08 * math.pi)
            elif 0.42 < f < 0.48:
                y += 38 * math.sin((f - 0.42) / 0.06 * math.pi)
            elif 0.48 < f < 0.54:
                y -= 22 * math.sin((f - 0.48) / 0.06 * math.pi)
            pts.append((x, y))
        d.line(pts, fill=mix(th["star_dim"], th["bottom"], 0.25), width=7, joint="curve")
        # Punto luminoso que recorre el ECG.
        idx = int(((t * 0.55) % 1.0) * 60)
        px, py = pts[idx]
        d.ellipse((px - 14, py - 14, px + 14, py + 14), fill=mix(self.accent, WHITE, 0.35))
        for i, (sx, sy) in enumerate(((250, 650), (960, 660), (540, 620))):
            draw_star_at(d, sx, sy, 13 + 4 * pulse(t * 2.3 + i), mix(self.accent, WHITE, 0.4))
        self._character(d, t, x=164, feet_y=1392, facing=1)
        self._badge(d, 600, 1330, max_width=600)

    # -- ondas ---------------------------------------------------------- #
    def _visual_wave(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        # Fuente emisora.
        fx, fy = 196.0, 848.0
        d.ellipse((fx - 60, fy - 60, fx + 60, fy + 60), fill=self.accent2, outline=INK, width=9)
        d.ellipse((fx - 22, fy - 22, fx + 22, fy + 22), fill=INK)
        # Arcos de onda hacia la derecha.
        for i in range(5):
            r = 104 + i * 76
            strength = max(0.0, math.cos(t * 3.0 - i * 0.75)) ** 2
            col = mix(th["bottom"], self.accent if i % 2 == 0 else self.accent2, 0.28 + 0.72 * strength)
            d.arc((fx - r, fy - r, fx + r, fy + r), -46, 46, fill=col, width=15)
        # Receptor (teléfono/módem) a la derecha.
        rx0, ry0, rx1, ry1 = 866.0, 690.0, 966.0, 992.0
        d.rounded_rectangle((rx0 + 7, ry0 + 9, rx1 + 7, ry1 + 9), radius=26, fill="#030614")
        d.rounded_rectangle((rx0, ry0, rx1, ry1), radius=26, fill="#E9F1FF", outline=INK, width=9)
        d.rounded_rectangle((rx0 + 13, ry0 + 40, rx1 - 13, ry1 - 76), radius=8, fill=mix(th["mid"], "#060A24", 0.35))
        for i in range(3):
            col = mix(self.accent2, self.accent, pulse(t * 3.2 - i * 0.6))
            d.ellipse((rx0 + 23 + i * 22, ry1 - 44, rx0 + 37 + i * 22, ry1 - 30), fill=col)
        # Onda senoidal viajera.
        pts = []
        for k in range(0, 77):
            f = k / 76.0
            x = 250 + f * 580
            y = 1100 + math.sin(f * math.tau * 2.4 - t * 5.2) * 58
            pts.append((x, y))
        d.line(pts, fill=INK, width=17, joint="curve")
        d.line(pts, fill=self.accent, width=9, joint="curve")
        for i, (sx, sy) in enumerate(((560, 590), (810, 1080), (420, 1260))):
            draw_star_at(d, sx, sy, 13 + 4 * pulse(t * 2.2 + i), mix(self.accent2, WHITE, 0.4))
        self._character(d, t, x=168, feet_y=1392, facing=1)
        self._badge(d, 600, 1330, max_width=600)

    # -- batería -------------------------------------------------------- #
    def _visual_battery(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        x0, y0, x1, y1 = 442.0, 664.0, 706.0, 1158.0
        d.rounded_rectangle((x0 + 12, y0 + 16, x1 + 12, y1 + 16), radius=50, fill="#030614")
        d.rounded_rectangle((528, 606, 620, 680), radius=18, fill=self.accent, outline=INK, width=10)
        d.rounded_rectangle((x0, y0, x1, y1), radius=50, fill="#0C1438", outline=self.accent, width=14)
        # Nivel de carga animado.
        level = 0.52 + 0.30 * pulse(t * 2.1, phase=-0.5)
        inner_top, inner_bottom = y0 + 36, y1 - 36
        fill_top = inner_bottom - (inner_bottom - inner_top) * level
        d.rounded_rectangle((x0 + 28, fill_top, x1 - 28, inner_bottom), radius=26, fill=self.accent2)
        for k in range(3):
            ly = fill_top + 34 + k * 62
            if ly < inner_bottom - 18:
                d.line((x0 + 50, ly, x1 - 50, ly), fill=mix(self.accent2, "#FFFFFF", 0.35), width=9)
        # Rayo.
        by = 6 * math.sin(t * 3.2)
        bolt = [(598, 782 + by), (522, 902 + by), (574, 902 + by), (548, 1006 + by), (654, 868 + by), (596, 868 + by), (626, 782 + by)]
        d.polygon([(x + 6, y + 8) for x, y in bolt], fill="#030614")
        d.polygon(bolt, fill="#FFD43B", outline=INK, width=9)
        # Chispas orbitando.
        for i in range(8):
            ang = t * 1.2 + i * math.tau / 8
            sx, sy = 574 + 235 * math.cos(ang), 900 + 300 * math.sin(ang)
            draw_star_at(d, sx, sy, 10 + 4 * pulse(t * 3 + i), mix(self.accent, WHITE, 0.4))
        self._character(d, t, x=168, feet_y=1392, facing=1)
        self._badge(d, 590, 1322, max_width=600)

    # -- ADN ------------------------------------------------------------ #
    def _visual_dna(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        cx, top, height, amp, turns = 590.0, 548.0, 700.0, 142.0, 2.15
        phase = t * 1.7
        steps = 84
        pts1, pts2 = [], []
        for i in range(steps + 1):
            f = i / steps
            y = top + f * height
            ang = f * turns * math.tau + phase
            pts1.append((cx + amp * math.sin(ang), y))
            pts2.append((cx - amp * math.sin(ang), y))
        # Peldaños.
        for i in range(0, steps + 1, 3):
            col = self.accent if (i // 3) % 2 == 0 else self.accent2
            d.line((pts1[i][0], pts1[i][1], pts2[i][0], pts2[i][1]), fill=INK, width=14)
            d.line((pts1[i][0], pts1[i][1], pts2[i][0], pts2[i][1]), fill=col, width=7)
        # Hebras.
        for pts, col in ((pts1, self.accent), (pts2, self.accent2)):
            d.line(pts, fill=INK, width=23, joint="curve")
            d.line(pts, fill=col, width=13, joint="curve")
            for i in range(0, steps + 1, 2):
                x, y = pts[i]
                d.ellipse((x - 6, y - 6, x + 6, y + 6), fill=mix(col, WHITE, 0.55))
        for i, (sx, sy) in enumerate(((300, 660), (900, 720), (270, 1080), (900, 1120), (590, 520))):
            draw_star_at(d, sx, sy, 13 + 4 * pulse(t * 2.3 + i), mix(th["accent"], WHITE, 0.45))
        self._character(d, t, x=164, feet_y=1392, facing=1)
        self._badge(d, 590, 1322, max_width=600)

    # -- flotación / agua ----------------------------------------------- #
    def _visual_float(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        # Capas de agua con olas animadas.
        layers = [("#1B5E9E", 980.0, 13.0, 1.3, 0.0), ("#134A82", 1012.0, 12.0, 1.8, 1.1), ("#0E3A6B", 1050.0, 10.0, 2.2, 2.2)]
        for color, base_y, amp, speed, phase in layers[:1]:
            pts = [(x, base_y + amp * math.sin(x * 0.011 + t * speed + phase)) for x in range(0, W + 31, 30)]
            d.polygon(pts + [(W, 1500), (0, 1500)], fill=color)
        # Bloque de hielo flotando.
        ix, iy = 612.0, 934.0 + 12 * math.sin(t * 2.3)
        d.rounded_rectangle((ix - 108, iy - 86, ix + 108, iy + 86), radius=30, fill="#030614")
        d.rounded_rectangle((ix - 100, iy - 78, ix + 100, iy + 78), radius=28, fill="#DDF6FF", outline=INK, width=9)
        d.rounded_rectangle((ix - 78, iy - 56, ix + 76, iy - 30), radius=13, fill="#FFFFFF")
        d.line((ix - 54, iy + 40, ix + 10, iy - 12), fill="#9BD8FF", width=9)
        d.line((ix + 6, iy + 46, ix + 56, iy + 6), fill="#9BD8FF", width=9)
        for k in range(3):
            bx = ix - 120 + k * 26
            by = iy - 118 - 8 * pulse(t * 2 + k, phase=k)
            draw_star_at(d, bx, by, 11, "#FFFFFF")
        # Olas delanteras (tapan la base del hielo).
        for color, base_y, amp, speed, phase in layers[1:]:
            pts = [(x, base_y + amp * math.sin(x * 0.012 + t * speed + phase)) for x in range(0, W + 31, 30)]
            d.polygon(pts + [(W, 1500), (0, 1500)], fill=color)
            d.line(pts, fill=mix(color, "#B8F4FF", 0.45), width=6, joint="curve")
        # Burbujas.
        for i in range(7):
            bx = 420 + i * 58 + 12 * math.sin(t * 1.4 + i)
            by = 1390 - ((t * 46 + i * 47) % 260)
            r = 6 + (i % 3) * 3
            d.ellipse((bx - r, by - r, bx + r, by + r), outline="#B8F4FF", width=4)
        self._character(d, t, x=166, feet_y=1392, facing=1)
        self._badge(d, 590, 1318, max_width=600)

    # -- cable submarino ------------------------------------------------ #
    def _visual_cable(self, d: ImageDraw.ImageDraw, t: float) -> None:
        th = self.theme
        # Agua y fondo marino.
        d.rectangle((0, 842, W, 1500), fill=mix(th["bottom"], "#082B4C", 0.55))
        wave_pts = [(x, 842 + 10 * math.sin(x * 0.012 + t * 1.5)) for x in range(0, W + 31, 30)]
        d.line(wave_pts, fill=mix(th["bottom"], "#8FE3FF", 0.55), width=8, joint="curve")
        # Haces de luz.
        for i in range(4):
            x = 170 + i * 240
            d.polygon([(x - 34, 850), (x + 34, 850), (x + 120, 1220), (x + 20, 1220)], fill=mix(mix(th["bottom"], "#082B4C", 0.55), "#8FE3FF", 0.08))
        # Suelo marino.
        floor = [(x, 1240 + 24 * math.sin(x * 0.006 + 0.6) + 14 * math.sin(x * 0.017)) for x in range(0, W + 31, 30)]
        d.polygon(floor + [(W, 1500), (0, 1500)], fill="#0A213C")
        d.line(floor, fill=mix("#0A213C", "#5A8FBF", 0.5), width=7, joint="curve")
        # Algas y rocas decorativas.
        for ax, ah in ((120, 90), (170, 64), (958, 86), (996, 58)):
            d.line((ax, 1260, ax - 18 + 10 * math.sin(t * 2.2 + ax), 1260 - ah), fill="#1E8F7A", width=12)
            d.line((ax, 1260, ax + 18 + 10 * math.sin(t * 1.8 + ax), 1260 - ah * 0.8), fill="#2FB89C", width=10)
        # Cable con curva suave.
        def cable_y(x: float) -> float:
            return 1120 + 42 * math.sin(x / 1080.0 * math.tau * 1.1 + 0.3) + 22 * math.sin(x / 1080.0 * math.tau * 2.3 + 1.2)

        pts = [(x, cable_y(x)) for x in range(30, W - 20, 18)]
        d.line(pts, fill="#030A16", width=30, joint="curve")
        d.line(pts, fill=mix(self.accent, "#116A8A", 0.35), width=17, joint="curve")
        d.line(pts, fill=mix(self.accent, WHITE, 0.55), width=5, joint="curve")
        # Pulsos de luz viajando por el cable.
        for i in range(5):
            f = (t * 0.21 + i / 5.0) % 1.0
            x = 40 + f * 980
            y = cable_y(x)
            glow = 24 + 6 * pulse(t * 5 + i)
            d.ellipse((x - glow, y - glow, x + glow, y + glow), outline=mix(self.accent, WHITE, 0.3), width=6)
            d.ellipse((x - 12, y - 12, x + 12, y + 12), fill="#FFF8C4")
        # Burbujas.
        for i in range(6):
            bx = 250 + i * 112 + 14 * math.sin(t * 1.5 + i)
            by = 1330 - ((t * 40 + i * 37) % 320)
            r = 7 + (i % 2) * 4
            d.ellipse((bx - r, by - r, bx + r, by + r), outline="#8FE3FF", width=4)
        self._character(d, t, x=172, feet_y=1392, facing=1)
        self._badge(d, 612, 1318, max_width=600)

    def _visual_screen_fallback(self, d: ImageDraw.ImageDraw, t: float) -> None:
        self._visual_screen(d, t)


__all__ = ["ScenePainter", "FONT_NAMES", "pick_theme"]
