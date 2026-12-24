"""Miniatura 1280x720 con stickman 2D dibujado por código.

Cada miniatura es una escena completa distinta: el fondo, los colores, el tipo de
escena (luna, agujero negro, cohete, galaxia, sol, cometa, Saturno, satélite,
Tierra o planetas), la posición del título y la pose del stickman se eligen de
forma determinista según el tema. No usa fotos, imágenes 3D ni personas.
"""
from __future__ import annotations

import colorsys
import hashlib
import math
import random
import re
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .art import (
    INK, THEMES, WHITE, draw_ground_arc, draw_pill, draw_planet, draw_stickman,
    draw_text_lines, draw_twinkle_stars, fit_lines, load_font, make_background,
    make_twinkle_stars, mix,
)

THUMB_W = 1280
THUMB_H = 720
THUMB_NAME = "thumbnail.jpg"
TITLE_MAX_BYTES = 2_000_000

LEFT_X = 54
STICKMAN_ACCENT = "#FF8A1E"
POSES = ("wave", "point", "cheer", "jump")
THEME_KEYS = ("cosmos", "ocean", "violet", "ember")
# (base, luz, sombra) de cada planeta posible.
PLANET_SETS = (
    ("#FF8A3D", "#FFC27A", "#A8431E"),
    ("#3D7BFF", "#8FBDFF", "#16379E"),
    ("#36D98A", "#98F5C3", "#0E7A4C"),
    ("#FFD43B", "#FFF2A6", "#B07E0A"),
    ("#E86BFF", "#FFB8FF", "#7A1F9C"),
    ("#38C9DE", "#A2EFF8", "#136878"),
    ("#F2F5FF", "#FFFFFF", "#9AA6C8"),
    ("#FF5F6D", "#FFA3A9", "#8C1F2B"),
)
PLANET_KINDS = ("ringed", "earth", "bands", "plain", "moon", "sun", "comet", "blackhole")

SCENES = (
    "moon", "blackhole", "rocket", "galaxy", "sun",
    "comet", "saturn", "orbit", "earth", "planets",
)
GROUND_SCENES = {"moon", "galaxy", "sun", "saturn", "earth", "planets"}

# Palabras del tema que deciden la escena de la miniatura.
SCENE_KEYWORDS: tuple[tuple[str, set[str]], ...] = (
    ("blackhole", {"agujero", "agujeros", "negro", "negros", "materia", "oscura", "nebulosa", "nebulosas"}),
    ("moon", {"luna", "eclipse", "eclipses", "moon"}),
    ("sun", {"sol", "solar", "amarillo", "apagara", "apagar"}),
    ("comet", {"cometa", "cometas", "meteoro", "meteoros", "meteorito", "meteoritos", "lluvia", "lluvias", "cola"}),
    ("galaxy", {"galaxia", "galaxias", "lactea", "espiral", "universo", "estrella", "estrellas", "neutrones", "parpadean", "nacen"}),
    ("saturn", {"saturno", "anillos", "anillo", "pluton"}),
    ("orbit", {"astronauta", "astronautas", "flotan", "satelite", "satelites", "estacion", "cohete", "cohetes"}),
    ("earth", {"tierra", "gira", "azul", "cielo", "atardecer"}),
    ("planets", {"marte", "rojo", "mercurio", "venus", "jupiter", "neptuno", "mancha", "roja", "volcan", "volcanes", "planeta", "planetas", "miles", "extremo", "temperaturas", "caliente"}),
)

# Paletas de color para el texto y las etiquetas.
PALETTES = [
    ("#FFD43B", "#FFD43B", "#E63946", (230, 57, 70)),
    ("#00E5FF", "#FFFFFF", "#FF6B35", (0, 180, 220)),
    ("#7CFC00", "#FFFFFF", "#FF1493", (60, 200, 80)),
    ("#FF8C00", "#FFFFFF", "#1E90FF", (255, 140, 0)),
    ("#BA55D3", "#FFFFFF", "#00CED1", (140, 60, 200)),
    ("#FFD700", "#FFFFFF", "#DC143C", (220, 180, 0)),
    ("#FF6B8B", "#FFFFFF", "#7CFC00", (220, 60, 110)),
    ("#4CD4F0", "#FFE066", "#E63946", (40, 170, 210)),
]


def _palette_for(seed: str) -> tuple[str, str, str, tuple[int, int, int]]:
    """Elige una paleta de forma determinista a partir del texto."""
    if not seed:
        seed = "Mundo Stickman"
    idx = int(hashlib.md5(seed.encode("utf-8")).hexdigest(), 16) % len(PALETTES)
    return PALETTES[idx]


def _cover(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Escala y recorta la imagen para cubrir todo el rectángulo sin deformarla."""
    scale = max(target_w / img.width, target_h / img.height)
    new_w = max(target_w, int(round(img.width * scale)))
    new_h = max(target_h, int(round(img.height * scale)))
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left, top = (new_w - target_w) // 2, (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def default_art_path(settings: Any) -> Path | None:
    """Ya no se usa arte externo: el canal dibuja stickman 2D por código."""
    return None


def _seed_int(seed: Any) -> int:
    return int(hashlib.md5(str(seed or "Mundo Stickman").encode("utf-8")).hexdigest(), 16) % 100_000


def _hsv(h: float, s: float, v: float) -> str:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return "#%02X%02X%02X" % (int(r * 255), int(g * 255), int(b * 255))


def _theme_for(key: str) -> dict[str, str]:
    """Fondo espacial con color propio para cada video (no se repite el mismo degradado)."""
    h = int(hashlib.md5((key + "|bg").encode("utf-8")).hexdigest(), 16)
    hue = (h % 360) / 360.0
    sat = 0.60 + ((h >> 9) % 26) / 100.0
    return {
        "top": _hsv(hue, sat, 0.12),
        "mid": _hsv(hue + 0.06, sat, 0.28),
        "bottom": _hsv(hue + 0.14, sat * 0.95, 0.44),
        "accent": _hsv(hue + 0.5, 0.8, 0.95),
        "accent2": _hsv(hue + 0.33, 0.8, 0.95),
        "glow1": _hsv(hue + 0.5, 0.7, 0.5),
        "glow2": _hsv(hue + 0.3, 0.65, 0.48),
        "star_dim": _hsv(hue, 0.22, 0.82),
        "ground": _hsv(hue + 0.07, 0.55, 0.28),
        "ground_rim": _hsv(hue + 0.5, 0.7, 0.9),
    }


def _scene_name(key: str, rng: random.Random) -> str:
    """Elige la escena según las palabras del título/tema; si no hay pista, al azar."""
    tokens = {t for t in re.split(r"[^a-z0-9]+", key.lower()) if t}
    for name, words in SCENE_KEYWORDS:
        if tokens & words:
            return name
    return SCENES[rng.randrange(len(SCENES))]


def _scene_plan(key: str, layout: str = "wide") -> dict[str, Any]:
    """Elige de forma determinista una escena, composición y pose propias de la miniatura."""
    rng = random.Random(int(hashlib.md5(key.encode("utf-8")).hexdigest(), 16))
    short = str(layout).lower() == "short"
    text_side = "left" if rng.random() < 0.5 else "right"
    flip = (not short) and text_side == "right"
    scene = _scene_name(key, rng)
    # Zona del dibujo: centro para Shorts (debajo del título) y lado libre para largos.
    stage = (430.0, 400.0, 850.0, 690.0) if short else (660.0, 30.0, 1250.0, 720.0)
    sx0, sy0, sx1, sy1 = stage
    if short:
        stick_cx = 640.0 + rng.uniform(-75.0, 75.0)
    elif rng.random() < 0.5:
        stick_cx = rng.uniform(sx0 + 60.0, sx0 + (sx1 - sx0) * 0.42)
    else:
        stick_cx = rng.uniform(sx0 + (sx1 - sx0) * 0.62, sx1 - 96.0)
    radius = rng.uniform(100.0, 132.0) if short else rng.uniform(110.0, 175.0)
    # El objeto principal va del lado opuesto al stickman para que no se tapen.
    cx = (
        640.0 - (stick_cx - 640.0) * 0.85 + rng.uniform(-18.0, 18.0)
        if short else rng.uniform(sx0 + radius, sx1 - radius * 0.55)
    )
    cy = (sy0 + rng.uniform(40.0, 110.0)) if short else rng.uniform(sy0 + radius * 0.6 + 20.0, 310.0)
    moons = []
    for _ in range(rng.randint(0, 2)):
        moons.append((
            rng.uniform(sx0 + 20.0, sx1 - 20.0), rng.uniform(sy0 + 20.0, sy1 - 200.0),
            rng.uniform(14.0, 30.0), PLANET_SETS[rng.randrange(len(PLANET_SETS))],
        ))
    return {
        "scene": scene,
        "layout": "short" if short else "wide",
        "text_side": text_side,
        "flip": flip,
        "stage": stage,
        "theme_key": THEME_KEYS[rng.randrange(len(THEME_KEYS))],
        "kind": PLANET_KINDS[rng.randrange(len(PLANET_KINDS))],
        "planet": PLANET_SETS[rng.randrange(len(PLANET_SETS))],
        "cx": cx,
        "cy": cy,
        "radius": radius,
        "ring_tilt": rng.uniform(0.24, 0.48),
        "tilt": rng.uniform(0.0, math.tau),
        "pose": POSES[rng.randrange(len(POSES))],
        "facing": 1 if rng.random() < 0.5 else -1,
        "stickman_scale": rng.uniform(0.9, 1.1) if short else rng.uniform(1.65, 2.05),
        "stickman_cx": stick_cx,
        "stickman_feet_y": 702.0,
        "stickman_pose": "idle",
        "moons": moons,
        "ground": scene in GROUND_SCENES,
        "ground_cx": rng.uniform(500.0, 780.0),
        "ground_radius": rng.uniform(600.0, 860.0),
    }


def _rgba(color: Any, alpha: int) -> tuple[int, int, int, int]:
    from .art import rgb
    r, g, b = rgb(color)
    return (r, g, b, alpha)


def _sparkle(d: ImageDraw.ImageDraw, x: float, y: float, r: float, fill: Any) -> None:
    """Destello de 4 puntas."""
    k = r * 0.22
    d.polygon(
        (
            (x, y - r), (x + k, y - k), (x + r, y), (x + k, y + k),
            (x, y + r), (x - k, y + k), (x - r, y), (x - k, y - k),
        ),
        fill=fill,
    )


def _top_gradient(width: int, height: int, strength: float = 0.78) -> Image.Image:
    """Máscara alfa oscura arriba (para el título de los Shorts) y suave abajo."""
    ys = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    top = np.clip(1.0 - ys / 0.46, 0.0, 1.0) ** 1.4
    bottom = np.clip((ys - 0.72) / 0.28, 0.0, 1.0) ** 1.2
    alpha = np.clip(top * 0.92 + bottom * strength, 0.0, 1.0) * 232.0
    mask = np.repeat(alpha, width, axis=1)
    return Image.fromarray(mask.astype(np.uint8), "L")


def _side_gradient(width: int, height: int, side: str = "left") -> Image.Image:
    """Máscara alfa: opaca del lado del texto y transparente hacia el dibujo."""
    xs = np.linspace(0.0, 1.0, width, dtype=np.float32)
    if side == "right":
        xs = 1.0 - xs
    ramp = np.clip((xs - 0.42) / 0.24, 0.0, 1.0)
    alpha = (1.0 - ramp * ramp * (3.0 - 2.0 * ramp)) * 232.0
    mask = np.repeat(alpha[None, :], height, axis=0)
    return Image.fromarray(np.clip(mask, 0, 255).astype(np.uint8), "L")


def _left_gradient(width: int, height: int) -> Image.Image:
    return _side_gradient(width, height, "left")


def _stage(plan: dict[str, Any]) -> tuple[float, float, float, float, float, float, float]:
    x0, y0, x1, y1 = plan["stage"]
    sw, sh = x1 - x0, y1 - y0
    return x0, y0, x1, y1, sw, sh, min(sw, sh)


def _other_side(plan: dict[str, Any], x0: float, sw: float, left: float = 0.24, right: float = 0.76) -> float:
    """Devuelve una x del lado del escenario opuesto al stickman."""
    mid = x0 + sw * 0.5
    return x0 + sw * (left if plan["stickman_cx"] >= mid else right)


def _add_glow(canvas: Image.Image, cx: float, cy: float, r: float, color: Any, alpha: int = 140) -> None:
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_rgba(color, alpha))
    layer = layer.filter(ImageFilter.GaussianBlur(max(16.0, r * 0.35)))
    canvas.alpha_composite(layer)


def _add_sparkles(
    d: ImageDraw.ImageDraw, rng: random.Random,
    x0: float, x1: float, y0: float, y1: float, count: int, colors: tuple[str, ...],
) -> None:
    if x1 <= x0 or y1 <= y0:
        return
    for _ in range(count):
        _sparkle(
            d, rng.uniform(x0, x1), rng.uniform(y0, y1), rng.uniform(5.0, 13.0),
            _rgba(rng.choice(colors), rng.randint(170, 250)),
        )


def _draw_stickman(canvas: Image.Image, plan: dict[str, Any], *, feet_y: float, pose: str | None = None) -> None:
    """Anota dónde va el stickman; se dibuja al final para que el sombreado no lo tape."""
    plan["stickman_feet_y"] = feet_y
    if pose:
        plan["stickman_pose"] = pose


def _flag(d: ImageDraw.ImageDraw, x: float, base_y: float, h: float, color: str) -> None:
    top = base_y - h
    d.line((x, base_y, x, top), fill=INK, width=11)
    d.line((x, base_y, x, top), fill="#E8ECF8", width=5)
    d.polygon(
        ((x + 6, top + 4), (x + 6 + h * 0.62, top + h * 0.2), (x + 6, top + h * 0.38)),
        fill=color, outline=INK, width=4,
    )


def _rocket_layer(width: int, height: int, *, base: str, light: str, dark: str, window: str) -> Image.Image:
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = width / 2.0
    bw = width * 0.36
    # Llama del motor.
    d.polygon(((cx - bw * 0.34, height * 0.95), (cx, height * 1.04), (cx + bw * 0.34, height * 0.95)), fill="#FFD43B")
    d.polygon(((cx - bw * 0.20, height * 0.95), (cx, height * 1.0), (cx + bw * 0.20, height * 0.95)), fill="#FF8A1E")
    # Aletas.
    d.polygon(((cx - bw * 0.48, height * 0.88), (cx - bw * 1.0, height * 0.98), (cx - bw * 0.48, height * 0.66)), fill=dark, outline=INK)
    d.polygon(((cx + bw * 0.48, height * 0.88), (cx + bw * 1.0, height * 0.98), (cx + bw * 0.48, height * 0.66)), fill=dark, outline=INK)
    # Cuerpo, punta y ventana.
    d.rounded_rectangle((cx - bw * 0.5, height * 0.22, cx + bw * 0.5, height * 0.92), radius=bw * 0.4, fill=base, outline=INK, width=6)
    d.polygon(((cx - bw * 0.5, height * 0.32), (cx, height * 0.03), (cx + bw * 0.5, height * 0.32)), fill=light, outline=INK)
    d.rectangle((cx - bw * 0.5, height * 0.60, cx + bw * 0.5, height * 0.70), fill="#FFFFFF")
    d.ellipse((cx - bw * 0.30, height * 0.36, cx + bw * 0.30, height * 0.56), fill=window, outline=INK, width=6)
    d.arc((cx - bw * 0.24, height * 0.38, cx + bw * 0.24, height * 0.54), 200, 290, fill="#FFFFFF", width=5)
    return img


def _satellite_layer(size: int, *, panel: str = "#3D7BFF", panel_dark: str = "#16379E") -> Image.Image:
    width = height = size
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy = width / 2.0, height / 2.0
    pw, ph = width * 0.36, height * 0.5
    for side in (-1, 1):
        x0 = cx + width * 0.11 if side > 0 else cx - width * 0.11 - pw
        box = (x0, cy - ph / 2, x0 + pw, cy + ph / 2)
        d.rectangle(box, fill=panel, outline=INK, width=5)
        for k in range(1, 4):
            gx = box[0] + (box[2] - box[0]) * k / 4.0
            d.line((gx, box[1] + 4, gx, box[3] - 4), fill=panel_dark, width=3)
        gy = (box[1] + box[3]) / 2.0
        d.line((box[0] + 4, gy, box[2] - 4, gy), fill=panel_dark, width=3)
        arm_x = cx + side * width * 0.11
        d.line((cx, cy, arm_x, cy), fill=INK, width=9)
        d.line((cx, cy, arm_x, cy), fill="#D9DEEA", width=4)
    bw, bh = width * 0.22, height * 0.6
    d.rounded_rectangle((cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2), radius=10, fill="#D9DEEA", outline=INK, width=5)
    d.ellipse((cx - bw * 0.32, cy - bw * 0.32, cx + bw * 0.32, cy + bw * 0.32), fill="#8FE3FF", outline=INK, width=3)
    d.line((cx, cy - bh / 2, cx, cy - bh / 2 - height * 0.16), fill=INK, width=5)
    d.ellipse((cx - 7, cy - bh / 2 - height * 0.21, cx + 7, cy - bh / 2 - height * 0.14), fill="#FF5F6D", outline=INK, width=2)
    return img


# --------------------------------------------------------------------------- #
# Escenas: cada una arma una imagen completamente distinta.
# --------------------------------------------------------------------------- #
def _scene_moon(canvas: Image.Image, plan: dict[str, Any], theme: dict[str, str], rng: random.Random) -> None:
    x0, y0, x1, y1, sw, sh, r0 = _stage(plan)
    short = plan["layout"] == "short"
    ex, ey = _other_side(plan, x0, sw, 0.2, 0.8), y0 + sh * 0.24
    er = r0 * (0.26 if short else 0.2)
    _add_glow(canvas, ex, ey, er * 1.9, "#4C8DFF", 140)
    fx = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    draw_planet(fd, ex, ey, er, "#2E6BFF", "#4CD98A", "#12307A", earth=True)
    horizon = y1 - (4.0 if short else 132.0)
    rad = sw * 0.95
    draw_ground_arc(fd, x0 + sw * 0.5, horizon + rad, rad, horizon, "#C9CFE0", "#FFFFFF", rim_width=9)
    for _ in range(6):
        cr = rng.uniform(11.0, 28.0)
        px = rng.uniform(x0 + sw * 0.06, x1 - sw * 0.06)
        py = rng.uniform(horizon + 24.0, y1 - 6.0)
        fd.ellipse((px - cr, py - cr * 0.45, px + cr, py + cr * 0.45), fill="#9AA6C8")
        fd.arc((px - cr, py - cr * 0.45, px + cr, py + cr * 0.45), 200, 340, fill="#E8ECF8", width=4)
    flag_x = _other_side(plan, x0, sw, 0.12, 0.9)
    _flag(fd, flag_x, horizon + 12.0, 96.0 if not short else 64.0, "#FF5F6D")
    _add_sparkles(fd, rng, x0, x1, y0 - 100.0, y1 - 200.0, 12, ("#FFFFFF", "#FFE066", "#9BD8FF"))
    canvas.alpha_composite(fx)
    _draw_stickman(canvas, plan, feet_y=horizon + 16.0)


def _scene_blackhole(canvas: Image.Image, plan: dict[str, Any], theme: dict[str, str], rng: random.Random) -> None:
    x0, y0, x1, y1, sw, sh, r0 = _stage(plan)
    short = plan["layout"] == "short"
    cx = _other_side(plan, x0, sw, 0.34, 0.66)
    cy = y0 + sh * (0.26 if short else 0.3)
    r = r0 * (0.36 if short else 0.25)
    dark = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    dd = ImageDraw.Draw(dark)
    dd.ellipse((cx - r * 3.2, cy - r * 3.2, cx + r * 3.2, cy + r * 3.2), fill=(2, 2, 10, 175))
    dark = dark.filter(ImageFilter.GaussianBlur(52))
    canvas.alpha_composite(dark)
    _add_glow(canvas, cx, cy, r * 1.9, "#FF8A1E", 190)
    fx = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    # Disco de acreción que gira alrededor del agujero.
    for scale, color, width, alpha in ((1.85, "#FF6B35", 24, 170), (1.55, "#FFB347", 18, 220), (1.3, "#FFE066", 11, 255), (1.12, "#FFFFFF", 5, 255)):
        rx, ry = r * scale, r * scale * 0.42
        fd.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), outline=_rgba(color, alpha), width=width)
    # Chorros de energía arriba y abajo.
    for width, color, alpha in ((r * 0.34, "#4CD4F0", 110), (r * 0.16, "#CFF6FF", 190), (r * 0.06, "#FFFFFF", 240)):
        fd.polygon(((cx - r * 0.2, cy - r * 0.5), (cx, cy - r * 2.2), (cx + r * 0.2, cy - r * 0.5)), fill=_rgba(color, alpha))
        fd.polygon(((cx - r * 0.2, cy + r * 0.5), (cx, cy + r * 1.9), (cx + r * 0.2, cy + r * 0.5)), fill=_rgba(color, alpha))
    fd.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_rgba("#04040E", 255))
    fd.ellipse((cx - r * 0.88, cy - r * 0.88, cx + r * 0.88, cy + r * 0.88), outline=_rgba("#FFB347", 210), width=6)
    # Estrellas estiradas hacia el agujero.
    for _ in range(26):
        ang = rng.uniform(0.0, math.tau)
        d0 = r * rng.uniform(1.6, 4.0)
        ln = r * rng.uniform(0.15, 0.5)
        sx, sy = cx + math.cos(ang) * d0, cy + math.sin(ang) * d0 * 0.7
        ex, ey = cx + math.cos(ang) * (d0 - ln), cy + math.sin(ang) * (d0 - ln) * 0.7
        fd.line((sx, sy, ex, ey), fill=_rgba("#FFFFFF", rng.randint(90, 200)), width=3)
    _add_sparkles(fd, rng, x0, x1, y0 - 120.0, y1 - 150.0, 8, ("#FFFFFF", "#FFB347", "#CFF6FF"))
    canvas.alpha_composite(fx)
    _draw_stickman(canvas, plan, feet_y=y1 + (14.0 if short else 18.0))


def _scene_rocket(canvas: Image.Image, plan: dict[str, Any], theme: dict[str, str], rng: random.Random) -> None:
    x0, y0, x1, y1, sw, sh, r0 = _stage(plan)
    short = plan["layout"] == "short"
    pb, pl, pd = plan["planet"]
    px, py = _other_side(plan, x0, sw, 0.16, 0.84), y0 + sh * 0.2
    _add_glow(canvas, px, py, r0 * 0.4, pl, 120)
    fx = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    draw_planet(
        fd, px, py, r0 * (0.2 if short else 0.11), pb, pl, pd,
        ring=pl if plan["kind"] == "ringed" else None, ring_light="#FFFFFF" if plan["kind"] == "ringed" else None,
        ring_tilt=plan["ring_tilt"], bands=plan["kind"] == "bands", earth=plan["kind"] == "earth",
    )
    _add_sparkles(fd, rng, x0, x1, y0 - 100.0, y1 - 180.0, 12, ("#FFFFFF", "#FFE066", "#9BD8FF"))
    canvas.alpha_composite(fx)

    rw = int(sw * (0.56 if short else 0.5))
    rocket = _rocket_layer(rw, int(rw * 1.5), base="#E63946", light="#FF8A8A", dark="#8C1F2B", window="#8FE3FF")
    rocket = rocket.rotate(rng.uniform(-32.0, -22.0), expand=True, resample=Image.Resampling.BICUBIC)
    rx = int(x0 + sw * 0.5 - rocket.width / 2.0 + rng.uniform(-16.0, 16.0))
    ry = int(y0 + sh * 0.34 - rocket.height / 2.0 + 20.0)
    canvas.alpha_composite(rocket, (rx, ry))

    smoke = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(smoke)
    sx0, sy0 = rx + rocket.width * 0.16, ry + rocket.height * 0.9
    for _ in range(9):
        sr = rng.uniform(16.0, 38.0)
        sx, sy = sx0 + rng.uniform(-40.0, 110.0), sy0 + rng.uniform(0.0, 60.0)
        sd.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=_rgba("#E8ECF8", rng.randint(70, 150)))
    smoke = smoke.filter(ImageFilter.GaussianBlur(7))
    canvas.alpha_composite(smoke)
    _draw_stickman(canvas, plan, feet_y=y1 + (6.0 if short else 10.0))


def _scene_galaxy(canvas: Image.Image, plan: dict[str, Any], theme: dict[str, str], rng: random.Random) -> None:
    x0, y0, x1, y1, sw, sh, r0 = _stage(plan)
    short = plan["layout"] == "short"
    cx = _other_side(plan, x0, sw, 0.34, 0.66)
    cy = y0 + sh * (0.3 if short else 0.32)
    r = r0 * (0.62 if short else 0.38)
    _add_glow(canvas, cx, cy, r * 0.5, plan["planet"][1], 170)
    fx = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    colors = ["#FFFFFF", plan["planet"][1], plan["planet"][0], "#9BD8FF", "#FFD43B", "#FF8FAB"]
    for arm in range(3):
        off = arm * math.tau / 3.0
        for i in range(230):
            t = i / 230.0
            ang = off + t * 3.4 * math.pi + plan["tilt"] * 0.4
            rad = r * (0.05 + 0.95 * t)
            px = cx + math.cos(ang) * rad + rng.gauss(0.0, r * (0.02 + 0.05 * t))
            py = cy + math.sin(ang) * rad * 0.62 + rng.gauss(0.0, r * (0.02 + 0.05 * t))
            size = max(1.4, r * 0.055 * (1.0 - t * 0.55) * rng.uniform(0.4, 1.0))
            fd.ellipse((px - size, py - size, px + size, py + size), fill=_rgba(rng.choice(colors), rng.randint(120, 255)))
    fd.ellipse((cx - r * 0.15, cy - r * 0.13, cx + r * 0.15, cy + r * 0.13), fill=_rgba("#FFFFFF", 255))
    fd.ellipse((cx - r * 0.075, cy - r * 0.065, cx + r * 0.075, cy + r * 0.065), fill=_rgba("#FFF6C7", 255))
    horizon = y1 - (4.0 if short else 90.0)
    draw_ground_arc(fd, x0 + sw * 0.5, horizon + sw, sw, horizon, "#120B33", "#9B8CFF", rim_width=8)
    _add_sparkles(fd, rng, x0, x1, y0 - 100.0, y1 - 120.0, 10, ("#FFFFFF", "#FFE066", "#C9B8FF"))
    canvas.alpha_composite(fx)
    _draw_stickman(canvas, plan, feet_y=horizon + 16.0)


def _scene_sun(canvas: Image.Image, plan: dict[str, Any], theme: dict[str, str], rng: random.Random) -> None:
    x0, y0, x1, y1, sw, sh, r0 = _stage(plan)
    short = plan["layout"] == "short"
    cx = _other_side(plan, x0, sw, 0.36, 0.64)
    cy = y0 + sh * (0.3 if short else 0.34)
    r = r0 * (0.4 if short else 0.3)
    _add_glow(canvas, cx, cy, r * 1.9, "#FFB347", 170)
    fx = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    for i in range(40):
        ang = i * math.tau / 40.0 + plan["tilt"]
        spread = 0.06
        inner = r * 1.02
        outer = r * (1.5 if i % 2 == 0 else 1.26)
        p1 = (cx + math.cos(ang - spread) * inner, cy + math.sin(ang - spread) * inner)
        p2 = (cx + math.cos(ang + spread) * inner, cy + math.sin(ang + spread) * inner)
        tip = (cx + math.cos(ang) * outer, cy + math.sin(ang) * outer)
        fd.polygon((p1, tip, p2), fill="#FFD43B" if i % 2 == 0 else "#FF8A1E")
    fd.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#FFB300")
    fd.ellipse((cx - r * 0.82, cy - r * 0.82, cx + r * 0.82, cy + r * 0.82), fill="#FFD43B")
    fd.ellipse((cx - r * 0.52, cy - r * 0.52, cx + r * 0.52, cy + r * 0.52), fill="#FFF7C2")
    for k in range(3):
        ang = plan["tilt"] + k * 2.1
        dist = r * (1.8 + 0.3 * k)
        px, py = cx + math.cos(ang) * dist, cy + math.sin(ang) * dist * 0.55
        if x0 - 60.0 <= px <= x1 + 60.0 and y0 - 40.0 <= py <= y1 - 170.0:
            pb, pl, pd = PLANET_SETS[(k * 3 + int(plan["tilt"] * 10)) % len(PLANET_SETS)]
            draw_planet(fd, px, py, 16.0 + 5.0 * k, pb, pl, pd)
    horizon = y1 - (4.0 if short else 92.0)
    draw_ground_arc(fd, x0 + sw * 0.5, horizon + sw, sw, horizon, "#3A1440", "#FF8A1E", rim_width=9)
    _add_sparkles(fd, rng, x0, x1, y0 - 100.0, y1 - 160.0, 10, ("#FFFFFF", "#FFE066", "#FFB347"))
    canvas.alpha_composite(fx)
    _draw_stickman(canvas, plan, feet_y=horizon + 16.0)


def _scene_comet(canvas: Image.Image, plan: dict[str, Any], theme: dict[str, str], rng: random.Random) -> None:
    x0, y0, x1, y1, sw, sh, r0 = _stage(plan)
    short = plan["layout"] == "short"
    hx, hy = _other_side(plan, x0, sw, 0.2, 0.8), y0 + sh * (0.62 if short else 0.7)
    r = r0 * (0.22 if short else 0.17)
    tail = (x0 + sw * 0.05, y0 + sh * 0.04)
    _add_glow(canvas, hx, hy, r * 1.8, "#7FE7FF", 170)
    fx = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    dx, dy = tail[0] - hx, tail[1] - hy
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length, dx / length
    for width, color, alpha in ((r * 0.9, "#2E7BFF", 120), (r * 0.55, "#4CD4F0", 190), (r * 0.28, "#CFF6FF", 255), (r * 0.1, "#FFFFFF", 255)):
        fd.polygon(
            (
                (hx + nx * r * 0.4, hy + ny * r * 0.4), (tail[0] + nx * width, tail[1] + ny * width),
                (tail[0] - nx * width, tail[1] - ny * width), (hx - nx * r * 0.4, hy - ny * r * 0.4),
            ),
            fill=_rgba(color, alpha),
        )
    fd.ellipse((hx - r, hy - r, hx + r, hy + r), fill="#EAF8FF", outline=INK, width=5)
    fd.ellipse((hx - r * 0.55, hy - r * 0.55, hx + r * 0.55, hy + r * 0.55), fill="#7FE7FF")
    fd.ellipse((hx - r * 0.26, hy - r * 0.26, hx + r * 0.26, hy + r * 0.26), fill="#FFFFFF")
    for _ in range(rng.randint(4, 6)):
        sx, sy = rng.uniform(x0, x1 - 40.0), rng.uniform(y0 - 60.0, y1 - 220.0)
        ang = math.radians(rng.uniform(200.0, 235.0))
        ln = rng.uniform(50.0, 110.0)
        ex, ey = sx + math.cos(ang) * ln, sy + math.sin(ang) * ln
        color = rng.choice(("#FFFFFF", "#9BE8FF", "#FFE066"))
        for w, a in ((6, 50), (3, 130), (1, 240)):
            fd.line((sx, sy, ex, ey), fill=_rgba(color, a), width=w)
        _sparkle(fd, sx, sy, rng.uniform(6.0, 10.0), _rgba("#FFFFFF", 245))
    _add_sparkles(fd, rng, x0, x1, y0 - 100.0, y1 - 160.0, 10, ("#FFFFFF", "#9BE8FF"))
    canvas.alpha_composite(fx)
    _draw_stickman(canvas, plan, feet_y=y1 + (10.0 if short else 18.0))


def _scene_saturn(canvas: Image.Image, plan: dict[str, Any], theme: dict[str, str], rng: random.Random) -> None:
    x0, y0, x1, y1, sw, sh, r0 = _stage(plan)
    short = plan["layout"] == "short"
    cx = _other_side(plan, x0, sw, 0.34, 0.66)
    cy = y0 + sh * (0.3 if short else 0.32)
    r = r0 * (0.4 if short else 0.3)
    base, light, dark = plan["planet"]
    _add_glow(canvas, cx, cy, r * 1.8, light, 150)
    fx = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    draw_planet(
        fd, cx, cy, r, base, light, dark, ring=light, ring_light="#FFFFFF",
        ring_tilt=plan["ring_tilt"] * 1.2, bands=True,
    )
    for _ in range(rng.randint(2, 4)):
        ang = rng.uniform(0.0, math.tau)
        dist = r * rng.uniform(2.1, 2.6)
        mx = min(x1 - 16.0, max(x0 + 16.0, cx + math.cos(ang) * dist))
        my = min(y1 - 140.0, max(y0 + 16.0, cy + math.sin(ang) * dist * 0.5))
        mb, ml, md = PLANET_SETS[rng.randrange(len(PLANET_SETS))]
        draw_planet(fd, mx, my, rng.uniform(14.0, 26.0), mb, ml, md)
    horizon = y1 - (4.0 if short else 86.0)
    draw_ground_arc(fd, x0 + sw * 0.5, horizon + sw, sw, horizon, theme["ground"], theme["ground_rim"], rim_width=8)
    _add_sparkles(fd, rng, x0, x1, y0 - 100.0, y1 - 120.0, 10, ("#FFFFFF", "#FFE066", light))
    canvas.alpha_composite(fx)
    _draw_stickman(canvas, plan, feet_y=horizon + 16.0)


def _scene_orbit(canvas: Image.Image, plan: dict[str, Any], theme: dict[str, str], rng: random.Random) -> None:
    x0, y0, x1, y1, sw, sh, r0 = _stage(plan)
    short = plan["layout"] == "short"
    ex, ey = _other_side(plan, x0, sw, 0.14, 0.86), y0 + sh * 0.2
    er = r0 * (0.24 if short else 0.15)
    _add_glow(canvas, ex, ey, er * 1.9, "#4C8DFF", 130)
    fx = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    draw_planet(fd, ex, ey, er, "#2E6BFF", "#4CD98A", "#12307A", earth=True)
    draw_planet(fd, _other_side(plan, x0, sw, 0.12, 0.88), y0 + sh * 0.1, er * 0.34, "#F2F5FF", "#FFFFFF", "#9AA6C8")
    _add_sparkles(fd, rng, x0, x1, y0 - 140.0, y1 - 200.0, 16, ("#FFFFFF", "#9BD8FF", "#FFE066"))
    canvas.alpha_composite(fx)

    size = int(r0 * (0.86 if short else 0.56))
    sat = _satellite_layer(size)
    sat = sat.rotate(rng.uniform(-24.0, 18.0), expand=True, resample=Image.Resampling.BICUBIC)
    sx = int(_other_side(plan, x0, sw, 0.4, 0.6) - sat.width / 2.0)
    sy = int(y0 + sh * 0.3 - sat.height / 2.0)
    canvas.alpha_composite(sat, (sx, sy))
    _draw_stickman(canvas, plan, feet_y=y1 + (8.0 if short else 4.0))


def _scene_earth(canvas: Image.Image, plan: dict[str, Any], theme: dict[str, str], rng: random.Random) -> None:
    x0, y0, x1, y1, sw, sh, r0 = _stage(plan)
    short = plan["layout"] == "short"
    cx = _other_side(plan, x0, sw, 0.34, 0.66) + rng.uniform(-14.0, 14.0)
    cy = y0 + sh * (0.3 if short else 0.33)
    r = r0 * (0.42 if short else 0.31)
    _add_glow(canvas, cx, cy, r * 1.7, "#4C8DFF", 170)
    fx = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    draw_planet(fd, cx, cy, r, "#1E5BFF", "#3ED67F", "#0C2A7A", earth=True)
    fd.arc((cx - r * 1.12, cy - r * 1.12, cx + r * 1.12, cy + r * 1.12), 185, 300, fill=_rgba("#8FE3FF", 220), width=8)
    mx = cx + math.cos(plan["tilt"]) * r * 1.7
    my = cy + math.sin(plan["tilt"]) * r * 0.8
    draw_planet(fd, mx, my, r * 0.24, "#F2F5FF", "#FFFFFF", "#9AA6C8")
    horizon = y1 - (4.0 if short else 88.0)
    draw_ground_arc(fd, x0 + sw * 0.5, horizon + sw, sw, horizon, theme["ground"], theme["ground_rim"], rim_width=8)
    _add_sparkles(fd, rng, x0, x1, y0 - 100.0, y1 - 130.0, 10, ("#FFFFFF", "#FFE066", "#9BD8FF"))
    canvas.alpha_composite(fx)
    _draw_stickman(canvas, plan, feet_y=horizon + 16.0)


def _scene_planets(canvas: Image.Image, plan: dict[str, Any], theme: dict[str, str], rng: random.Random) -> None:
    x0, y0, x1, y1, sw, sh, r0 = _stage(plan)
    short = plan["layout"] == "short"
    fx = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    used: set[int] = set()
    for k in range(3 if short else 4):
        idx = rng.randrange(len(PLANET_SETS))
        while idx in used:
            idx = (idx + 1) % len(PLANET_SETS)
        used.add(idx)
        pb, pl, pd = PLANET_SETS[idx]
        pr = rng.uniform(16.0, 32.0) if k else rng.uniform(34.0, 52.0)
        if not short:
            pr *= 1.25
        px = rng.uniform(x0 + pr + 6.0, x1 - pr - 6.0)
        py = rng.uniform(y0 + pr + 4.0, y1 - 190.0)
        _add_glow(canvas, px, py, pr * 2.2, pl, 125)
        kind = ("ringed", "earth", "bands", "plain")[k % 4]
        draw_planet(
            fd, px, py, pr, pb, pl, pd,
            ring=pl if kind == "ringed" else None, ring_light="#FFFFFF" if kind == "ringed" else None,
            ring_tilt=plan["ring_tilt"], bands=kind == "bands", earth=kind == "earth",
        )
    horizon = y1 - (4.0 if short else 84.0)
    draw_ground_arc(fd, x0 + sw * 0.5, horizon + sw, sw, horizon, theme["ground"], theme["ground_rim"], rim_width=8)
    _add_sparkles(fd, rng, x0, x1, y0 - 100.0, y1 - 120.0, 12, ("#FFFFFF", "#FFE066", plan["planet"][1]))
    canvas.alpha_composite(fx)
    _draw_stickman(canvas, plan, feet_y=horizon + 16.0)


_SCENE_FUNCS = {
    "moon": _scene_moon,
    "blackhole": _scene_blackhole,
    "rocket": _scene_rocket,
    "galaxy": _scene_galaxy,
    "sun": _scene_sun,
    "comet": _scene_comet,
    "saturn": _scene_saturn,
    "orbit": _scene_orbit,
    "earth": _scene_earth,
    "planets": _scene_planets,
}


def make_thumbnail(
    settings: Any,
    *,
    title: str,
    subtitle: str = "",
    art_path: Path | str | None = None,
    out_path: Path | str | None = None,
    brand: str | None = None,
    variant: int | None = None,
    seed: Any = None,
    topic_id: str | None = None,
    layout: str = "wide",
) -> Path:
    """Crea la miniatura 1280x720 (JPG) con stickman 2D y la guarda en out_path."""
    out = Path(out_path) if out_path else Path(settings.output_dir) / THUMB_NAME
    out.parent.mkdir(parents=True, exist_ok=True)
    fonts_dir = Path(settings.fonts_dir)
    brand_text = str(brand or getattr(settings, "brand", "") or "Mundo Stickman").strip().upper()

    title_text = str(title or "").strip().upper() or "HISTORIAS INCREÍBLES"
    palette_seed = f"{seed if seed is not None else ''}|{topic_id or ''}|{title_text}"
    if variant is None:
        brand_fill, title_fill, subtitle_fill, tint = _palette_for(palette_seed)
    else:
        brand_fill, title_fill, subtitle_fill, tint = PALETTES[variant % len(PALETTES)]

    short_layout = str(layout).lower() == "short"
    key = palette_seed
    plan = _scene_plan(key, layout="short" if short_layout else "wide")
    theme = _theme_for(key)
    rng = _seed_int(key)
    canvas = _cover(make_background(theme, rng % 9973), THUMB_W, THUMB_H).convert("RGBA")
    draw_twinkle_stars(ImageDraw.Draw(canvas), make_twinkle_stars(rng % 9973, 46), 0.6, theme)

    # Escena única (objetos + fondo temático) dibujada en una capa aparte.
    layer = Image.new("RGBA", (THUMB_W, THUMB_H), (0, 0, 0, 0))
    scene_rng = random.Random(int(hashlib.md5((key + "|scene").encode("utf-8")).hexdigest(), 16))
    _SCENE_FUNCS[plan["scene"]](layer, plan, theme, scene_rng)
    flip = bool(plan.get("flip"))
    if flip:
        layer = layer.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    canvas.alpha_composite(layer)

    # Tinte suave de la paleta para unificar los colores del texto con la escena.
    canvas.alpha_composite(Image.new("RGBA", (THUMB_W, THUMB_H), (*tint, 24)))

    shade = Image.new("RGBA", (THUMB_W, THUMB_H), (4, 8, 24, 255))
    if short_layout:
        shade.putalpha(_top_gradient(THUMB_W, THUMB_H))
    else:
        shade.putalpha(_side_gradient(THUMB_W, THUMB_H, plan["text_side"]))
    canvas.alpha_composite(shade)

    # El stickman va encima del sombreado para que siempre se vea brillante.
    d = ImageDraw.Draw(canvas)
    stick_cx = (THUMB_W - plan["stickman_cx"]) if flip else plan["stickman_cx"]
    draw_stickman(
        d, cx=stick_cx, feet_y=plan["stickman_feet_y"], t=0.35, pose=plan["stickman_pose"],
        facing=(-plan["facing"] if flip else plan["facing"]), accent=STICKMAN_ACCENT,
        scale=plan["stickman_scale"],
    )

    d = ImageDraw.Draw(canvas)
    if short_layout:
        brand_font = load_font(str(fonts_dir / "Lato-Black.ttf"), 28)
        draw_pill(d, 640, 46, brand_text, brand_font, fill=brand_fill, fg=INK, pad_x=22, pad_y=10)
        title_font, lines = fit_lines(
            title_text, fonts_dir / "Bangers-Regular.ttf", max_width=380, max_lines=4,
            sizes=[86, 78, 70, 64, 58, 52, 46, 40], max_chars=52,
        )
        line_height = title_font.size * 0.98
        draw_text_lines(
            d, lines, title_font, cx=640, top=96, line_height=line_height, fill=title_fill,
            stroke_width=max(8, title_font.size // 10), shadow=(6, 8), align="center",
        )
    else:
        side = plan["text_side"]
        anchor_x = LEFT_X if side == "left" else THUMB_W - LEFT_X
        align = "left" if side == "left" else "right"
        brand_font = load_font(str(fonts_dir / "Lato-Black.ttf"), 34)
        brand_w = d.textlength(brand_text, font=brand_font) + 2 * 26
        brand_cx = anchor_x + brand_w / 2.0 if side == "left" else anchor_x - brand_w / 2.0
        draw_pill(d, brand_cx, 70, brand_text, brand_font, fill=brand_fill, fg=INK, pad_x=26, pad_y=12)

        # Máximo 3 renglones para que nunca se pise con la etiqueta de abajo.
        title_font, lines = fit_lines(
            title_text, fonts_dir / "Bangers-Regular.ttf", max_width=650, max_lines=3,
            sizes=[150, 136, 124, 112, 102, 92, 84, 76, 68, 60, 52], max_chars=52,
        )
        line_height = title_font.size * 1.0
        block_h = line_height * len(lines)
        top = 132 + max(0.0, (390 - block_h) / 2.0)
        end_y = draw_text_lines(
            d, lines, title_font, cx=anchor_x, top=top, line_height=line_height, fill=title_fill,
            stroke_width=max(8, title_font.size // 11), shadow=(6, 9), align=align,
        )

        sub_text = str(subtitle or "").strip().upper()
        if sub_text:
            sub_font = load_font(str(fonts_dir / "Lato-Black.ttf"), 40)
            max_sub_w = 650
            if d.textlength(sub_text, font=sub_font) > max_sub_w:
                sub_font = load_font(str(fonts_dir / "Lato-Black.ttf"), 32)
            sub_w = min(max_sub_w, d.textlength(sub_text, font=sub_font)) + 2 * 28
            cy = min(THUMB_H - 54, end_y + 40)
            sub_cx = anchor_x + sub_w / 2.0 if side == "left" else anchor_x - sub_w / 2.0
            draw_pill(
                d, sub_cx, cy, sub_text, sub_font, fill=subtitle_fill, fg=WHITE,
                pad_x=28, pad_y=15, outline=INK, outline_width=5,
            )

    rgb = canvas.convert("RGB")
    tmp = out.with_suffix(out.suffix + ".part")
    for quality in (92, 84, 76, 68):
        rgb.save(tmp, "JPEG", quality=quality, optimize=True, progressive=True)
        if tmp.stat().st_size <= TITLE_MAX_BYTES:
            break
    tmp.replace(out)
    return out


__all__ = ["THUMB_W", "THUMB_H", "THUMB_NAME", "SCENES", "default_art_path", "make_thumbnail"]
