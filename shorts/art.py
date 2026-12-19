"""Primitivas de dibujo 2D con Pillow: fondos, planetas, textos y el stickman animado."""
from __future__ import annotations

import math
import random
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
INK = "#060818"
WHITE = "#FFFFFF"
CREAM = "#FFE3BA"

THEMES: dict[str, dict[str, str]] = {
    "cosmos": {
        "top": "#050822", "mid": "#120E45", "bottom": "#2A1466",
        "accent": "#FFD43B", "accent2": "#FF6B8B", "glow1": "#4B2AA8", "glow2": "#1B5FA8",
        "star_dim": "#7F8BC4", "ground": "#1E4E68", "ground_rim": "#5EF2D6",
    },
    "ocean": {
        "top": "#03182B", "mid": "#062F4C", "bottom": "#0B4963",
        "accent": "#5EF2D6", "accent2": "#FFD166", "glow1": "#0E6E8C", "glow2": "#2F2C8C",
        "star_dim": "#6E9FBE", "ground": "#0D3B57", "ground_rim": "#5EF2D6",
    },
    "violet": {
        "top": "#130A35", "mid": "#2F135E", "bottom": "#561D79",
        "accent": "#FFD43B", "accent2": "#FF8FAB", "glow1": "#7A2BC2", "glow2": "#2B4FC2",
        "star_dim": "#9A8DCE", "ground": "#3A1A6B", "ground_rim": "#FF8FAB",
    },
    "ember": {
        "top": "#190A2D", "mid": "#401346", "bottom": "#742047",
        "accent": "#FFD166", "accent2": "#4CD4F0", "glow1": "#A62E5C", "glow2": "#5B2A9E",
        "star_dim": "#B58AA8", "ground": "#4B1A4C", "ground_rim": "#4CD4F0",
    },
}

IDEA_THEME_ORDER = ["ocean", "violet", "ember"]


# --------------------------------------------------------------------------- #
# Utilidades matemáticas y de color
# --------------------------------------------------------------------------- #
def rgb(color: str | tuple[int, int, int]) -> tuple[int, int, int]:
    if isinstance(color, tuple):
        return color
    value = color.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def mix(c1: str | tuple[int, int, int], c2: str | tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, float(t)))
    a, b = rgb(c1), rgb(c2)
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))  # type: ignore[return-value]


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def ease_out_cubic(t: float) -> float:
    t = clamp(t)
    return 1.0 - (1.0 - t) ** 3


def ease_in_out(t: float) -> float:
    t = clamp(t)
    return t * t * (3.0 - 2.0 * t)


def pulse(t: float, speed: float = 1.0, phase: float = 0.0) -> float:
    return 0.5 + 0.5 * math.sin(t * speed + phase)


# --------------------------------------------------------------------------- #
# Fuentes y texto
# --------------------------------------------------------------------------- #
@lru_cache(maxsize=256)
def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), int(size))


def wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: float) -> list[str]:
    words = str(text).split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if font.getlength(candidate) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def fit_lines(
    text: str,
    font_path: Path | str,
    *,
    max_width: float,
    max_lines: int,
    sizes: Sequence[int],
    max_chars: int | None = None,
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """Busca el mayor tamaño de fuente que quepa en max_lines sin cortar palabras."""
    source = str(text)
    if max_chars and len(source) > max_chars:
        source = source[: max_chars - 1].rstrip() + "…"
    fallback_font = load_font(str(font_path), int(sizes[-1]))
    fallback_lines = wrap_text(source, fallback_font, max_width)
    for size in sizes:
        font = load_font(str(font_path), int(size))
        lines = wrap_text(source, font, max_width)
        if len(lines) <= max_lines and all(font.getlength(line) <= max_width + 2 for line in lines):
            return font, lines
    return fallback_font, fallback_lines


def draw_text_lines(
    d: ImageDraw.ImageDraw,
    lines: Sequence[str],
    font: ImageFont.FreeTypeFont,
    *,
    cx: float = W / 2,
    top: float = 0,
    line_height: float | None = None,
    fill: Any = WHITE,
    stroke_width: int = 8,
    stroke_fill: Any = INK,
    shadow: tuple[int, int] | None = (5, 7),
    shadow_fill: Any = "#030614",
    align: str = "center",
) -> float:
    """Dibuja líneas de texto con contorno y sombra. Devuelve la coordenada Y final."""
    lh = float(line_height or font.size * 1.08)
    y = float(top)
    for line in lines:
        width = d.textlength(line, font=font)
        x = cx - width / 2 if align == "center" else (cx if align == "left" else cx - width)
        if shadow:
            d.text(
                (x + shadow[0], y + shadow[1]), line, font=font, fill=shadow_fill,
                stroke_width=stroke_width, stroke_fill=shadow_fill, anchor="la",
            )
        d.text((x, y), line, font=font, fill=fill, stroke_width=stroke_width, stroke_fill=stroke_fill, anchor="la")
        y += lh
    return y


def draw_pill(
    d: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    text: str,
    font: ImageFont.FreeTypeFont,
    *,
    fill: Any,
    fg: Any = INK,
    pad_x: float = 26,
    pad_y: float = 12,
    radius: float | None = None,
    outline: Any = None,
    outline_width: int = 0,
    shadow: bool = True,
) -> tuple[float, float, float, float]:
    """Dibuja una etiqueta redondeada centrada en (cx, cy). Devuelve su caja."""
    width = d.textlength(text, font=font)
    ascent, descent = font.getmetrics()
    text_h = ascent + descent
    w = width + pad_x * 2
    h = text_h + pad_y * 2
    box = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
    r = h / 2 if radius is None else radius
    if shadow:
        d.rounded_rectangle((box[0] + 4, box[1] + 6, box[2] + 4, box[3] + 6), radius=r, fill="#030614")
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=outline_width)
    d.text((cx, cy), text, font=font, fill=fg, anchor="mm")
    return box


# --------------------------------------------------------------------------- #
# Fondo pre-renderizado y estrellas animadas
# --------------------------------------------------------------------------- #
def make_background(theme: dict[str, str], seed: int = 0) -> Image.Image:
    """Crea un fondo degradado con nebulosas suaves y estrellas fijas (se reutiliza en cada fotograma)."""
    # Degradado vertical en tres tramos.
    top = np.array(rgb(theme["top"]), dtype=np.float64)
    mid = np.array(rgb(theme["mid"]), dtype=np.float64)
    bottom = np.array(rgb(theme["bottom"]), dtype=np.float64)
    ys = np.linspace(0.0, 1.0, H)[:, None, None]
    t1 = np.clip(ys / 0.55, 0, 1)
    t2 = np.clip((ys - 0.55) / 0.45, 0, 1)
    column = np.where(ys < 0.55, top + (mid - top) * t1, mid + (bottom - mid) * t2)
    img = np.repeat(column, W, axis=1)

    # Nebulosas: manchas gaussianas de color.
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    for cx, cy, sigma, color, strength in (
        (W * 0.22, H * 0.30, 330.0, theme["glow1"], 0.62),
        (W * 0.86, H * 0.58, 360.0, theme["glow2"], 0.50),
        (W * 0.45, H * 0.86, 300.0, theme["glow1"], 0.30),
    ):
        g = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (2.0 * sigma * sigma))).astype(np.float32) * strength
        img += g[..., None] * np.array(rgb(color), dtype=np.float32)
    # Viñeta suave.
    vignette = 1.0 - 0.30 * (((xx - W / 2) / (W * 0.72)) ** 2 + ((yy - H / 2) / (H * 0.72)) ** 2)
    img *= np.clip(vignette, 0.65, 1.0)[..., None]
    base = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB").convert("RGBA")

    rng = random.Random(seed * 7919 + 17)
    stars_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stars_layer)
    for _ in range(150):
        x = rng.uniform(10, W - 10)
        y = rng.uniform(10, H - 10)
        r = rng.choice([1.0, 1.2, 1.5, 1.8, 2.2, 2.8])
        alpha = rng.randint(55, 150)
        sd.ellipse((x - r, y - r, x + r, y + r), fill=(230, 238, 255, alpha))
    for _ in range(12):
        x = rng.uniform(50, W - 50)
        y = rng.uniform(60, H - 250)
        r = rng.uniform(7, 13)
        alpha = rng.randint(110, 190)
        sd.polygon(_star_points(x, y, r, r * 0.24), fill=(255, 255, 255, alpha))
    stars_layer = stars_layer.filter(ImageFilter.GaussianBlur(0.5))
    base.alpha_composite(stars_layer)
    return base.convert("RGB")


def _star_points(cx: float, cy: float, outer: float, inner: float) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for i in range(8):
        angle = -math.pi / 2 + i * math.pi / 4
        radius = outer if i % 2 == 0 else inner
        points.append((cx + math.cos(angle) * radius, cy + math.sin(angle) * radius))
    return points


def make_twinkle_stars(seed: int, count: int = 44) -> list[dict[str, float]]:
    rng = random.Random(seed * 104729 + 3)
    stars: list[dict[str, float]] = []
    for _ in range(count):
        stars.append(
            {
                "x": rng.uniform(30, W - 30),
                "y": rng.uniform(40, 1420),
                "r": rng.uniform(1.8, 4.2),
                "speed": rng.uniform(0.8, 2.4),
                "phase": rng.uniform(0, math.tau),
                "glint": 1.0 if rng.random() < 0.16 else 0.0,
            }
        )
    return stars


def draw_twinkle_stars(d: ImageDraw.ImageDraw, stars: Iterable[dict[str, float]], t: float, theme: dict[str, str]) -> None:
    for star in stars:
        tw = 0.5 + 0.5 * math.sin(t * star["speed"] + star["phase"])
        color = mix(theme["star_dim"], "#FFFFFF", 0.25 + 0.75 * tw)
        x, y, r = star["x"], star["y"], star["r"] * (0.75 + 0.45 * tw)
        if star["glint"] > 0.5 and tw > 0.45:
            rr = r * 3.0
            d.polygon(_star_points(x, y, rr, rr * 0.2), fill=color)
        d.ellipse((x - r, y - r, x + r, y + r), fill=color)


# --------------------------------------------------------------------------- #
# Planetas y objetos
# --------------------------------------------------------------------------- #
def draw_planet(
    d: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r: float,
    base: str,
    light: str,
    dark: str,
    *,
    ring: str | None = None,
    ring_light: str | None = None,
    ring_tilt: float = 0.34,
    bands: bool = False,
    earth: bool = False,
) -> None:
    """Dibuja un planeta con sombreado simple; si `ring` existe, añade anillos con perspectiva."""
    if ring:
        _draw_ring(d, cx, cy, r, ring, ring_light or light, ring_tilt, front=False)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=base)
    if earth:
        for dx, dy, rx, ry in ((-0.34, -0.26, 0.30, 0.21), (0.20, 0.08, 0.28, 0.31), (-0.14, 0.43, 0.21, 0.15)):
            d.ellipse(
                (cx + (dx - rx) * r, cy + (dy - ry) * r, cx + (dx + rx) * r, cy + (dy + ry) * r),
                fill=light,
            )
        # Un par de manchas oscuras para dar variedad.
        d.ellipse((cx + 0.12 * r, cy + 0.26 * r, cx + 0.30 * r, cy + 0.40 * r), fill=dark)
    elif bands:
        band_specs = ((-0.52, 0.13, light), (-0.14, 0.18, dark), (0.22, 0.12, light), (0.56, 0.2, dark))
        for frac, thickness, color in band_specs:
            chord = math.sqrt(max(0.0, 1.0 - frac * frac)) * r * 0.94
            y = cy + frac * r
            d.line((cx - chord, y, cx + chord, y), fill=color, width=max(4, int(r * thickness * 0.55)))
        d.ellipse((cx + 0.30 * r, cy + 0.05 * r, cx + 0.56 * r, cy + 0.25 * r), fill=light)
    # Sombra en el borde inferior derecho e brillo superior izquierdo.
    inset = max(3, int(r * 0.05))
    bbox = (cx - r + inset, cy - r + inset, cx + r - inset, cy + r - inset)
    d.arc(bbox, 12, 112, fill=dark, width=max(4, int(r * 0.12)))
    hl_bbox = (cx - r * 0.78, cy - r * 0.78, cx + r * 0.78, cy + r * 0.78)
    d.arc(hl_bbox, 198, 262, fill=light, width=max(4, int(r * 0.07)))
    if ring:
        _draw_ring(d, cx, cy, r, ring, ring_light or light, ring_tilt, front=True)


def _draw_ring(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, ring: str, light: str, tilt: float, *, front: bool) -> None:
    rx, ry = r * 1.78, r * tilt * 1.5
    box = (cx - rx, cy - ry, cx + rx, cy + ry)
    inner = (cx - rx * 0.80, cy - ry * 0.82, cx + rx * 0.80, cy + ry * 0.82)
    start, end = (0, 180) if front else (180, 360)
    d.arc(box, start, end, fill=ring, width=max(8, int(r * 0.11)))
    d.arc(inner, start, end, fill=light, width=max(3, int(r * 0.035)))


def draw_star_at(d: ImageDraw.ImageDraw, x: float, y: float, r: float, color: Any, core: Any = "#FFFFFF") -> None:
    d.polygon(_star_points(x, y, r, r * 0.24), fill=color)
    d.ellipse((x - r * 0.2, y - r * 0.2, x + r * 0.2, y + r * 0.2), fill=core)


def draw_ground_arc(
    d: ImageDraw.ImageDraw, center_x: float, center_y: float, radius: float, top_y: float,
    fill: str, rim: str, *, rim_width: int = 10, height: int = H + 200,
) -> None:
    """Dibuja un trozo de planeta como suelo curvo en la parte baja del cuadro."""
    # Cuerpo principal (círculo enorme que sale por abajo).
    d.pieslice((center_x - radius, center_y - radius, center_x + radius, center_y + radius), 180, 360, fill=fill)
    # Borde iluminado.
    d.arc((center_x - radius, center_y - radius, center_x + radius, center_y + radius), 180, 360, fill=rim, width=rim_width)
    # Cráteres suaves.
    rng = random.Random(int(center_x * 3 + radius))
    for _ in range(7):
        ang = rng.uniform(math.radians(200), math.radians(340))
        rr = radius * rng.uniform(0.18, 0.82)
        px = center_x + math.cos(ang) * radius * rng.uniform(0.2, 0.78)
        py = center_y + math.sin(ang) * radius * rng.uniform(0.2, 0.78)
        if py > top_y:
            cr = rng.uniform(22, 64)
            d.ellipse((px - cr, py - cr * 0.42, px + cr, py + cr * 0.42), fill=mix(fill, "#000000", 0.18))


# --------------------------------------------------------------------------- #
# Stickman animado
# --------------------------------------------------------------------------- #
def _ik(start: tuple[float, float], target: tuple[float, float], l1: float, l2: float, bend: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """Cinemática inversa de dos huesos: devuelve (codo/rodilla, extremo)."""
    sx, sy = start
    tx, ty = target
    dx, dy = tx - sx, ty - sy
    dist = math.hypot(dx, dy)
    max_reach = (l1 + l2) * 0.995
    if dist < 1e-3:
        ux, uy, dist = 0.0, 1.0, 1.0
        tx, ty = sx, sy + 1.0
        dx, dy = 0.0, 1.0
    if dist > max_reach:
        scale = max_reach / dist
        dx, dy = dx * scale, dy * scale
        dist = max_reach
        tx, ty = sx + dx, sy + dy
    ux, uy = dx / dist, dy / dist
    a = (l1 * l1 - l2 * l2 + dist * dist) / (2.0 * dist)
    h = math.sqrt(max(0.0, l1 * l1 - a * a))
    mx, my = sx + ux * a, sy + uy * a
    px, py = -uy, ux
    elbow = (mx + px * h * bend, my + py * h * bend)
    return elbow, (tx, ty)


def _stroke(d: ImageDraw.ImageDraw, p1: tuple[float, float], p2: tuple[float, float], width: float, color: str, ink: str = INK) -> None:
    d.line((p1[0], p1[1], p2[0], p2[1]), fill=ink, width=int(round(width + 8)))
    d.ellipse((p1[0] - (width + 8) / 2, p1[1] - (width + 8) / 2, p1[0] + (width + 8) / 2, p1[1] + (width + 8) / 2), fill=ink)
    d.ellipse((p2[0] - (width + 8) / 2, p2[1] - (width + 8) / 2, p2[0] + (width + 8) / 2, p2[1] + (width + 8) / 2), fill=ink)
    d.line((p1[0], p1[1], p2[0], p2[1]), fill=color, width=int(round(width)))
    d.ellipse((p1[0] - width / 2, p1[1] - width / 2, p1[0] + width / 2, p1[1] + width / 2), fill=color)
    d.ellipse((p2[0] - width / 2, p2[1] - width / 2, p2[0] + width / 2, p2[1] + width / 2), fill=color)


def draw_stickman(
    d: ImageDraw.ImageDraw,
    cx: float,
    feet_y: float,
    *,
    t: float = 0.0,
    pose: str = "idle",
    facing: int = 1,
    accent: str = "#FFD43B",
    scale: float = 1.0,
    body: str = "#F7FAFF",
) -> None:
    """Dibuja a Nico, el stickman del canal. Poses: idle, walk, point, jump, wave, cheer."""
    s = float(scale)
    f = 1 if facing >= 0 else -1
    phase = t * 9.0
    bounce = 0.0
    leap = 0.0
    jump_phase = 0.0

    # Objetivos por defecto (coordenadas relativas a hombro/cadera).
    arm_a = (-62.0, 100.0)   # brazo izquierdo del espectador
    arm_b = (62.0, 100.0)    # brazo derecho del espectador
    leg_a = (-32.0, 118.0)   # pie izquierdo del espectador
    leg_b = (32.0, 118.0)    # pie derecho del espectador
    bend_arm_a, bend_arm_b = 1.0, -1.0
    mouth = "smile"

    if pose == "walk":
        bounce = -abs(math.sin(phase)) * 7.0
        stride = math.sin(phase)
        lift_a = max(0.0, math.cos(phase)) * 30.0
        lift_b = max(0.0, -math.cos(phase)) * 30.0
        leg_a = (-22.0 + stride * 42.0 * f, 118.0 - lift_a)
        leg_b = (22.0 - stride * 42.0 * f, 118.0 - lift_b)
        arm_a = (-56.0 - stride * 26.0 * f, 98.0)
        arm_b = (56.0 - stride * 26.0 * f, 98.0)
        bend_arm_a, bend_arm_b = 1.0, -1.0
    elif pose == "point":
        bounce = -abs(math.sin(t * 5.2)) * 5.0
        leg_a = (-36.0, 118.0)
        leg_b = (38.0, 118.0)
        if f > 0:
            arm_b = (150.0, -48.0)
            bend_arm_b = 1.0
            arm_a = (-46.0, 20.0)
            bend_arm_a = 1.0
        else:
            arm_a = (-150.0, -48.0)
            bend_arm_a = -1.0
            arm_b = (46.0, 20.0)
            bend_arm_b = -1.0
    elif pose == "jump":
        jump_phase = t * 7.2
        leap = abs(math.sin(jump_phase)) * 82.0
        spread = math.sin(jump_phase * 2.0) * 10.0
        leg_a = (-36.0, 86.0)
        leg_b = (38.0, 78.0)
        arm_a = (-78.0 - spread, -108.0)
        arm_b = (78.0 + spread, -108.0)
        bend_arm_a, bend_arm_b = 1.0, -1.0
        mouth = "open"
    elif pose == "wave":
        bounce = -abs(math.sin(t * 5.0)) * 4.0
        wave = math.sin(t * 9.5) * 24.0
        arm_b = (72.0 + wave, -112.0)
        bend_arm_b = 1.0
        arm_a = (-58.0, 98.0)
        leg_a = (-30.0, 118.0)
        leg_b = (30.0, 118.0)
        mouth = "open"
    elif pose == "cheer":
        leap = abs(math.sin(t * 6.0)) * 24.0
        wave = math.sin(t * 9.0) * 14.0
        arm_a = (-74.0 - wave, -110.0)
        arm_b = (74.0 + wave, -110.0)
        bend_arm_a, bend_arm_b = 1.0, -1.0
        leg_a = (-32.0, 114.0)
        leg_b = (32.0, 114.0)
        mouth = "open"

    base_y = feet_y + bounce - leap
    hip = (cx, base_y - 118.0 * s)
    neck = (cx + f * 4.0 * s, base_y - 212.0 * s)
    shoulder = (neck[0] + f * 2.0 * s, neck[1] + 16.0 * s)
    head = (neck[0] + f * 6.0 * s, neck[1] - 52.0 * s)
    hr = 43.0 * s

    # Sombra en el suelo.
    shadow_w = 82.0 * s * (1.0 - min(0.45, leap / 300.0))
    d.ellipse((cx - shadow_w, feet_y + 4, cx + shadow_w, feet_y + 28 * s), fill=mix("#030614", "#000000", 0.2))

    l_leg = 64.0 * s
    l_arm1, l_arm2 = 50.0 * s, 52.0 * s
    arm_w = 14.0 * s
    leg_w = 15.0 * s
    body_w = 16.0 * s

    # Piernas.
    for offset, bend in ((leg_a, -f), (leg_b, -f)):
        target = (hip[0] + offset[0] * s, hip[1] + offset[1] * s)
        knee, foot = _ik(hip, target, l_leg, l_leg, bend)
        _stroke(d, hip, knee, leg_w, body)
        _stroke(d, knee, foot, leg_w, body)
        d.ellipse((foot[0] - 13 * s, foot[1] - 11 * s, foot[0] + 13 * s, foot[1] + 11 * s), fill=accent, outline=INK, width=max(3, int(4 * s)))
    # Tronco.
    _stroke(d, hip, neck, body_w, body)
    # Brazos.
    for offset, bend in ((arm_a, bend_arm_a), (arm_b, bend_arm_b)):
        target = (shoulder[0] + offset[0] * s, shoulder[1] + offset[1] * s)
        elbow, hand = _ik(shoulder, target, l_arm1, l_arm2, bend)
        _stroke(d, shoulder, elbow, arm_w, body)
        _stroke(d, elbow, hand, arm_w, body)
        d.ellipse((hand[0] - 12 * s, hand[1] - 12 * s, hand[0] + 12 * s, hand[1] + 12 * s), fill=accent, outline=INK, width=max(3, int(4 * s)))
    # Cabeza.
    d.ellipse((head[0] - hr, head[1] - hr, head[0] + hr, head[1] + hr), fill=CREAM, outline=INK, width=max(5, int(8 * s)))
    # Pelo/mechón superior.
    d.arc((head[0] - hr * 0.82, head[1] - hr * 0.96, head[0] + hr * 0.82, head[1] + hr * 0.5), 203, 286, fill=INK, width=max(4, int(8 * s)))
    # Ojos y boca (miran hacia donde camina).
    eye_dx = f * 9.0 * s
    eye_y = head[1] - 5.0 * s
    for side in (-1, 1):
        ex = head[0] + eye_dx + side * 14.0 * s
        d.ellipse((ex - 5.2 * s, eye_y - 7.5 * s, ex + 5.2 * s, eye_y + 7.5 * s), fill=INK)
        d.ellipse((ex - 2.2 * s + f * 1.5 * s, eye_y - 4.2 * s, ex + 0.6 * s + f * 1.5 * s, eye_y - 0.4 * s), fill="#FFFFFF")
    mouth_y = head[1] + 18.0 * s
    if mouth == "open":
        d.ellipse((head[0] + eye_dx - 13 * s, mouth_y - 9 * s, head[0] + eye_dx + 13 * s, mouth_y + 12 * s), fill="#7A1F36", outline=INK, width=max(3, int(4 * s)))
        d.ellipse((head[0] + eye_dx - 6 * s, mouth_y + 3 * s, head[0] + eye_dx + 6 * s, mouth_y + 10 * s), fill="#FF7A8A")
    else:
        d.arc(
            (head[0] + eye_dx - 16 * s, mouth_y - 13 * s, head[0] + eye_dx + 16 * s, mouth_y + 12 * s),
            22, 158, fill=INK, width=max(3, int(5 * s)),
        )


__all__ = [
    "W", "H", "INK", "WHITE", "CREAM", "THEMES", "IDEA_THEME_ORDER",
    "rgb", "mix", "clamp", "lerp", "ease_out_cubic", "ease_in_out", "pulse",
    "load_font", "wrap_text", "fit_lines", "draw_text_lines", "draw_pill",
    "make_background", "make_twinkle_stars", "draw_twinkle_stars", "draw_star_at", "_star_points",
    "draw_planet", "draw_ground_arc", "draw_stickman",
]
