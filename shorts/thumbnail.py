"""Miniatura 1280x720 con stickman 2D dibujado por código (v4).

Cada video recibe una de 9 portadas de estructura totalmente distinta, no una
misma plantilla con otro color:

- face: primer plano gigante de la cara del stickman sorprendido + objeto espacial.
- hero: objeto espacial enorme con rayos de historieta y banner sólido de título.
- comic: viñetas de cómic con marco negro, trama de puntos y título calcomanía.
- pop: fondo plano muy brillante y título gigante de varios colores.
- spotlight: escena cinematográfica oscura, objeto iluminado y título fino sin contorno.
- zoom: lupa gigante con el objeto adentro, flecha roja y título resaltado con marcador.
- split: pantalla partida en dos mitades con un "VS" central y cinta de título.
- sticker: fondo papel claro, objeto como calcomanía troquelada y título en tiras.
- neon: líneas de neón con brillo sobre negro y título tipo tubo fluorescente.

Dentro de cada portada cambian el objeto espacial (según el tema), el lado, la
paleta (tono derivado del video), la pose y la inclinación. No usa fotos,
imágenes 3D ni personas: todo es stickman 2D dibujado por código.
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
    INK, WHITE, draw_ground_arc, draw_planet, draw_stickman,
    fit_lines, load_font, make_background,
)

THUMB_W = 1280
THUMB_H = 720
THUMB_NAME = "thumbnail.jpg"
TITLE_MAX_BYTES = 2_000_000
STICKMAN_ACCENT = "#FF8A1E"
SHORT_X0, SHORT_X1 = 438.0, 842.0  # zona visible del recorte vertical de Shorts

COVER_STYLES = ("face", "hero", "comic", "pop", "spotlight", "zoom", "split", "sticker", "neon", "caption", "blueprint")
SCENES = (
    "moon", "blackhole", "rocket", "galaxy", "sun", "comet", "saturn", "orbit",
    "earth", "planets", "eclipse", "aurora", "meteor", "constellation", "launch", "wormhole",
)
POSES = ("wave", "point", "cheer", "jump", "walk", "idle")
THEME_KEYS = ("cosmos", "ocean", "violet", "ember")
PLANET_KINDS = ("ringed", "earth", "bands", "plain", "moon", "sun", "comet", "blackhole")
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
# Sal: se ajusta para que las portadas de los videos ya publicados no repitan estilo.
STYLE_SALT = 3575

SCENE_KEYWORDS: tuple[tuple[str, set[str]], ...] = (
    ("wormhole", {"gusano", "gusanos", "wormhole", "portal", "portales", "dimension", "dimensiones", "teletransporte"}),
    ("eclipse", {"eclipse", "eclipses", "corona"}),
    ("aurora", {"aurora", "auroras", "polares", "polar", "luces"}),
    ("meteor", {"meteoro", "meteoros", "meteorito", "meteoritos", "lluvia", "lluvias", "fugaces", "fugaz"}),
    ("constellation", {"constelacion", "constelaciones", "signo", "signos", "zodiaco", "zodiacal"}),
    ("launch", {"despega", "despegue", "lanzamiento", "lanzar", "despegan"}),
    ("blackhole", {"agujero", "agujeros", "negro", "negros", "materia", "oscura", "nebulosa", "nebulosas"}),
    ("moon", {"luna", "eclipse", "eclipses", "moon"}),
    ("sun", {"sol", "solar", "amarillo", "apagara", "apagar"}),
    ("comet", {"cometa", "cometas", "cola"}),
    ("galaxy", {"galaxia", "galaxias", "lactea", "espiral", "universo", "estrella", "estrellas", "neutrones", "parpadean", "nacen"}),
    ("saturn", {"saturno", "anillos", "anillo", "pluton"}),
    ("orbit", {"astronauta", "astronautas", "flotan", "satelite", "satelites", "estacion", "cohete", "cohetes"}),
    ("earth", {"tierra", "gira", "azul", "cielo", "atardecer"}),
    ("planets", {"marte", "rojo", "mercurio", "venus", "jupiter", "neptuno", "mancha", "roja", "volcan", "volcanes", "planeta", "planetas", "miles", "extremo", "temperaturas", "caliente"}),
)


# --------------------------------------------------------------------------- #
# Utilidades
# --------------------------------------------------------------------------- #
def _hsv(h: float, s: float, v: float) -> str:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return "#%02X%02X%02X" % (int(r * 255), int(g * 255), int(b * 255))


def _rgba(color: Any, alpha: int) -> tuple[int, int, int, int]:
    if isinstance(color, tuple):
        return (color[0], color[1], color[2], alpha)
    value = color.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16), alpha)


def _hex(color: Any) -> str:
    if isinstance(color, str):
        return color
    return "#%02X%02X%02X" % (color[0], color[1], color[2])


def _mix(c1: Any, c2: Any, t: float) -> str:
    a, b = _rgba(c1, 255), _rgba(c2, 255)
    return "#%02X%02X%02X" % tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _seed_int(seed: Any) -> int:
    return int(hashlib.md5(str(seed or "Mundo Stickman").encode("utf-8")).hexdigest(), 16) % 100_000


def _cover(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    scale = max(target_w / img.width, target_h / img.height)
    new_w = max(target_w, int(round(img.width * scale)))
    new_h = max(target_h, int(round(img.height * scale)))
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left, top = (new_w - target_w) // 2, (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def _paste(canvas: Image.Image, img: Image.Image, x: float, y: float) -> None:
    """Pega una imagen RGBA centrada en (x, y), recortando lo que salga del cuadro."""
    px, py = int(round(x - img.width / 2.0)), int(round(y - img.height / 2.0))
    sx, sy = max(0, -px), max(0, -py)
    dx, dy = max(0, px), max(0, py)
    w = min(img.width - sx, canvas.width - dx)
    h = min(img.height - sy, canvas.height - dy)
    if w > 0 and h > 0:
        canvas.alpha_composite(img.crop((sx, sy, sx + w, sy + h)), (dx, dy))


def _put(canvas: Image.Image, patch: Image.Image, cx: float, cy: float, angle: float = 0.0) -> None:
    if abs(angle) > 0.01:
        patch = patch.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
    _paste(canvas, patch, cx, cy)


def default_art_path(settings: Any) -> Path | None:
    """Ya no se usa arte externo: el canal dibuja stickman 2D por código."""
    return None


def _scene_name(key: str, rng: random.Random) -> str:
    tokens = {t for t in re.split(r"[^a-z0-9]+", key.lower()) if t}
    for name, words in SCENE_KEYWORDS:
        if tokens & words:
            return name
    return SCENES[rng.randrange(len(SCENES))]


def _palette(hue: int) -> dict[str, str]:
    h = (hue % 360) / 360.0
    return {
        "accent": _hsv(h, 0.88, 1.0),
        "accent2": _hsv(h + 0.44, 0.85, 1.0),
        "accent3": _hsv(h + 0.58, 0.80, 1.0),
        "deep1": _hsv(h, 0.72, 0.16),
        "deep2": _hsv(h + 0.08, 0.80, 0.36),
        "deep3": _hsv(h + 0.5, 0.72, 0.30),
        "bright1": _hsv(h, 0.82, 0.98),
        "bright2": _hsv(h + 0.09, 0.88, 0.95),
        "pale": _hsv(h, 0.22, 0.97),
        "paper": _hsv(h + 0.08, 0.16, 0.96),
        "playful": "#FFE14D",
    }


def _dark_theme(hue: int) -> dict[str, str]:
    h = (hue % 360) / 360.0
    return {
        "top": _hsv(h, 0.74, 0.06),
        "mid": _hsv(h + 0.05, 0.78, 0.19),
        "bottom": _hsv(h + 0.12, 0.82, 0.35),
        "accent": _hsv(h, 0.86, 1.0),
        "accent2": _hsv(h + 0.44, 0.86, 1.0),
        "glow1": _hsv(h + 0.02, 0.80, 0.55),
        "glow2": _hsv(h + 0.35, 0.75, 0.50),
        "star_dim": _hsv(h, 0.22, 0.86),
        "ground": _hsv(h + 0.05, 0.6, 0.22),
        "ground_rim": _hsv(h + 0.5, 0.8, 0.95),
    }


def _scene_plan(key: str, layout: str = "wide") -> dict[str, Any]:
    """Elige de forma determinista portada, objeto, lado, tono y pose del video."""
    rng = random.Random(int(hashlib.md5(key.encode("utf-8")).hexdigest(), 16))
    short = str(layout).lower() == "short"
    style_idx = int(hashlib.md5((key + f"|cover{STYLE_SALT}").encode("utf-8")).hexdigest(), 16) % len(COVER_STYLES)
    scene = _scene_name(key, rng)
    pose = POSES[rng.randrange(len(POSES))]
    if pose == "walk":
        pose = rng.choice(("wave", "point", "cheer", "jump"))
    return {
        "style": COVER_STYLES[style_idx],
        "scene": scene,
        "layout": "short" if short else "wide",
        "hue": rng.randrange(360),
        "mirror": rng.random() < 0.5,
        "tilt": rng.uniform(-4.0, 4.0),
        "pose": pose,
        "facing": 1 if rng.random() < 0.5 else -1,
        "kind": PLANET_KINDS[rng.randrange(len(PLANET_KINDS))],
        "planet": PLANET_SETS[rng.randrange(len(PLANET_SETS))],
        "text_side": "left" if rng.random() < 0.5 else "right",
    }


# --------------------------------------------------------------------------- #
# Fondos y decoración
# --------------------------------------------------------------------------- #
def _dark_bg(canvas: Image.Image, plan: dict[str, Any], rng: random.Random) -> dict[str, str]:
    theme = _dark_theme(plan["hue"])
    bg = _cover(make_background(theme, _seed_int(plan["scene"]) + plan["hue"]), THUMB_W, THUMB_H).convert("RGBA")
    canvas.alpha_composite(bg)
    return theme


def _stars(canvas: Image.Image, rng: random.Random, count: int = 90, y0: float = 0.0, y1: float = 1.0) -> None:
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(count):
        x, y = rng.uniform(0, canvas.width), rng.uniform(y0 * canvas.height, y1 * canvas.height)
        r = rng.uniform(1.0, 3.2)
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, rng.randint(70, 235)))
    canvas.alpha_composite(layer)


def _gradient_bg(canvas: Image.Image, c1: str, c2: str, *, diagonal: bool = True) -> None:
    ys, xs = np.mgrid[0:canvas.height, 0:canvas.width].astype(np.float32)
    t = (xs / canvas.width + ys / canvas.height) / 2.0 if diagonal else ys / canvas.height
    a, b = np.array(_rgba(c1, 255)[:3], dtype=np.float32), np.array(_rgba(c2, 255)[:3], dtype=np.float32)
    arr = a[None, None, :] + (b - a)[None, None, :] * t[..., None]
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    canvas.alpha_composite(img)


def _halftone(layer: Image.Image, box: tuple[float, float, float, float], color: str, *, step: float = 26.0,
              rmax: float = 9.0, alpha: int = 60, corner: str = "tl") -> None:
    d = ImageDraw.Draw(layer)
    x0, y0, x1, y1 = box
    y = y0
    while y <= y1:
        x = x0
        while x <= x1:
            u = (x - x0) / max(1.0, x1 - x0)
            v = (y - y0) / max(1.0, y1 - y0)
            if corner == "tl":
                w = 1.0 - (u + v) / 2.0
            elif corner == "tr":
                w = 1.0 - ((1 - u) + v) / 2.0
            elif corner == "bl":
                w = 1.0 - (u + (1 - v)) / 2.0
            else:
                w = 1.0 - ((1 - u) + (1 - v)) / 2.0
            rad = rmax * max(0.0, w)
            if rad > 1.0:
                d.ellipse((x - rad, y - rad, x + rad, y + rad), fill=_rgba(color, alpha))
            x += step
        y += step


def _rays(layer: Image.Image, cx: float, cy: float, color: str, *, wedges: int = 20, alpha: int = 46, reach: float = 1600.0) -> None:
    d = ImageDraw.Draw(layer)
    for i in range(0, wedges, 2):
        a0 = i * math.tau / wedges
        a1 = (i + 1) * math.tau / wedges
        d.polygon(
            ((cx, cy), (cx + math.cos(a0) * reach, cy + math.sin(a0) * reach), (cx + math.cos(a1) * reach, cy + math.sin(a1) * reach)),
            fill=_rgba(color, alpha),
        )


def _sparkle(d: ImageDraw.ImageDraw, x: float, y: float, r: float, fill: Any) -> None:
    k = r * 0.22
    d.polygon(
        ((x, y - r), (x + k, y - k), (x + r, y), (x + k, y + k), (x, y + r), (x - k, y + k), (x - r, y), (x - k, y - k)),
        fill=fill,
    )


def _sparkles(layer: Image.Image, rng: random.Random, x0: float, x1: float, y0: float, y1: float, count: int, colors: tuple[str, ...]) -> None:
    d = ImageDraw.Draw(layer)
    for _ in range(count):
        _sparkle(d, rng.uniform(x0, x1), rng.uniform(y0, y1), rng.uniform(6, 15), _rgba(rng.choice(colors), rng.randint(170, 255)))


def _glow(layer: Image.Image, cx: float, cy: float, rx: float, ry: float, color: Any, alpha: int = 150, blur: float | None = None) -> None:
    tmp = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=_rgba(color, alpha))
    tmp = tmp.filter(ImageFilter.GaussianBlur(blur if blur is not None else max(rx, ry) * 0.45))
    layer.alpha_composite(tmp)


def _burst_patch(text: str, radius: float, fill: str, fg: str, font_path: Path, *, border: str = INK, border_w: int = 8, spike: int = 14) -> Image.Image:
    """Estrella de historieta con un texto o signo adentro."""
    size = int(radius * 2 + border_w * 2 + 16)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = cy = size / 2.0
    outer, inner = radius + border_w, radius * 0.74
    pts = []
    for i in range(spike * 2):
        ang = -math.pi / 2 + i * math.pi / spike
        rr = outer if i % 2 == 0 else inner
        pts.append((cx + math.cos(ang) * rr, cy + math.sin(ang) * rr))
    d.polygon(pts, fill=fill, outline=border, width=border_w)
    font = load_font(str(font_path), int(radius * 0.95))
    d.text((cx, cy), text, font=font, fill=fg, stroke_width=max(2, int(radius * 0.06)), stroke_fill=border, anchor="mm")
    return img


# --------------------------------------------------------------------------- #
# Objetos espaciales (se dibujan centrados en cx, cy con radio r)
# --------------------------------------------------------------------------- #
def _rocket_layer(width: int, height: int, *, base: str, light: str, dark: str, window: str) -> Image.Image:
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = width / 2.0
    bw = width * 0.36
    d.polygon(((cx - bw * 0.34, height * 0.95), (cx, height * 1.04), (cx + bw * 0.34, height * 0.95)), fill="#FFD43B")
    d.polygon(((cx - bw * 0.20, height * 0.95), (cx, height * 1.0), (cx + bw * 0.20, height * 0.95)), fill="#FF8A1E")
    d.polygon(((cx - bw * 0.48, height * 0.88), (cx - bw * 1.0, height * 0.98), (cx - bw * 0.48, height * 0.66)), fill=dark, outline=INK, width=5)
    d.polygon(((cx + bw * 0.48, height * 0.88), (cx + bw * 1.0, height * 0.98), (cx + bw * 0.48, height * 0.66)), fill=dark, outline=INK, width=5)
    d.rounded_rectangle((cx - bw * 0.5, height * 0.22, cx + bw * 0.5, height * 0.92), radius=bw * 0.4, fill=base, outline=INK, width=6)
    d.polygon(((cx - bw * 0.5, height * 0.32), (cx, height * 0.03), (cx + bw * 0.5, height * 0.32)), fill=light, outline=INK, width=6)
    d.rectangle((cx - bw * 0.5, height * 0.60, cx + bw * 0.5, height * 0.70), fill="#FFFFFF")
    d.ellipse((cx - bw * 0.30, height * 0.36, cx + bw * 0.30, height * 0.56), fill=window, outline=INK, width=6)
    d.arc((cx - bw * 0.24, height * 0.38, cx + bw * 0.24, height * 0.54), 200, 290, fill="#FFFFFF", width=5)
    return img


def _satellite_layer(size: int, *, panel: str = "#3D7BFF", panel_dark: str = "#16379E") -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = cy = size / 2.0
    pw, ph = size * 0.36, size * 0.5
    for side in (-1, 1):
        x0 = cx + size * 0.11 if side > 0 else cx - size * 0.11 - pw
        box = (x0, cy - ph / 2, x0 + pw, cy + ph / 2)
        d.rectangle(box, fill=panel, outline=INK, width=5)
        for k in range(1, 4):
            gx = box[0] + (box[2] - box[0]) * k / 4.0
            d.line((gx, box[1] + 4, gx, box[3] - 4), fill=panel_dark, width=3)
        gy = (box[1] + box[3]) / 2.0
        d.line((box[0] + 4, gy, box[2] - 4, gy), fill=panel_dark, width=3)
        arm_x = cx + side * size * 0.11
        d.line((cx, cy, arm_x, cy), fill=INK, width=9)
        d.line((cx, cy, arm_x, cy), fill="#D9DEEA", width=4)
    bw, bh = size * 0.22, size * 0.6
    d.rounded_rectangle((cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2), radius=10, fill="#D9DEEA", outline=INK, width=5)
    d.ellipse((cx - bw * 0.32, cy - bw * 0.32, cx + bw * 0.32, cy + bw * 0.32), fill="#8FE3FF", outline=INK, width=3)
    d.line((cx, cy - bh / 2, cx, cy - bh / 2 - size * 0.16), fill=INK, width=5)
    d.ellipse((cx - 7, cy - bh / 2 - size * 0.21, cx + 7, cy - bh / 2 - size * 0.14), fill="#FF5F6D", outline=INK, width=2)
    return img


def _draw_object(layer: Image.Image, kind: str, cx: float, cy: float, r: float, *, rng: random.Random,
                 colors: dict[str, str], mirror: bool = False) -> None:
    d = ImageDraw.Draw(layer)
    _g = (lambda *a, **k: None) if colors.get("no_glow") else (lambda *a, **k: _glow(layer, *a, **k))
    if kind == "moon":
        _g(cx, cy, r * 1.55, r * 1.55, "#BFD4FF", 130)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#F2F3E8", outline=INK, width=max(4, int(r * 0.05)))
        for _ in range(6):
            ang, dist = rng.uniform(0, math.tau), rng.uniform(0.15, 0.62) * r
            cr = rng.uniform(0.08, 0.2) * r
            px, py = cx + math.cos(ang) * dist, cy + math.sin(ang) * dist
            d.ellipse((px - cr, py - cr, px + cr, py + cr), fill="#C9CCDA")
            d.arc((px - cr, py - cr, px + cr, py + cr), 200, 320, fill="#FFFFFF", width=max(2, int(r * 0.02)))
        d.arc((cx - r * 0.92, cy - r * 0.92, cx + r * 0.92, cy + r * 0.92), 15, 115, fill="#AEB4C8", width=max(4, int(r * 0.09)))
    elif kind == "earth":
        _g(cx, cy, r * 1.6, r * 1.6, "#4C8DFF", 150)
        draw_planet(d, cx, cy, r, "#1E6BFF", "#3ED67F", "#0C2A7A", earth=True)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=INK, width=max(4, int(r * 0.05)))
        d.arc((cx - r * 1.1, cy - r * 1.1, cx + r * 1.1, cy + r * 1.1), 190, 290, fill=_rgba("#BFE6FF", 210), width=max(4, int(r * 0.05)))
    elif kind == "saturn":
        base, light, dark = colors["planet_set"]
        _g(cx, cy, r * 1.6, r * 1.6, light, 150)
        draw_planet(d, cx, cy, r * 0.86, base, light, dark, ring=light, ring_light="#FFFFFF", ring_tilt=0.36, bands=True)
        d.ellipse((cx - r * 0.86, cy - r * 0.86, cx + r * 0.86, cy + r * 0.86), outline=INK, width=max(4, int(r * 0.045)))
    elif kind == "sun":
        _g(cx, cy, r * 1.8, r * 1.8, "#FFB347", 165)
        for i in range(30):
            ang = i * math.tau / 30.0
            spread = 0.06
            inner, outer = r * 1.0, r * (1.14 if i % 2 == 0 else 1.3)
            p1 = (cx + math.cos(ang - spread) * inner, cy + math.sin(ang - spread) * inner)
            p2 = (cx + math.cos(ang + spread) * inner, cy + math.sin(ang + spread) * inner)
            tip = (cx + math.cos(ang) * outer, cy + math.sin(ang) * outer)
            d.polygon((p1, tip, p2), fill="#FFD43B" if i % 2 == 0 else "#FF8A1E")
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#FFB300", outline=INK, width=max(5, int(r * 0.06)))
        d.ellipse((cx - r * 0.82, cy - r * 0.82, cx + r * 0.82, cy + r * 0.82), fill="#FFD43B")
        d.ellipse((cx - r * 0.52, cy - r * 0.52, cx + r * 0.52, cy + r * 0.52), fill="#FFF7C2")
    elif kind == "blackhole":
        _g(cx, cy, r * 2.1, r * 2.1, "#FF8A1E", 170)
        for k, color, width, alpha in ((1.95, "#FF6B35", 20, 160), (1.62, "#FFB347", 15, 210), (1.32, "#FFE066", 10, 250), (1.12, "#FFFFFF", 5, 255)):
            d.ellipse((cx - r * k, cy - r * k * 0.44, cx + r * k, cy + r * k * 0.44), outline=_rgba(color, alpha), width=max(3, int(r * width / 200)))
        for w, color, alpha in ((r * 0.32, "#4CD4F0", 110), (r * 0.15, "#CFF6FF", 190), (r * 0.06, "#FFFFFF", 240)):
            d.polygon(((cx - r * 0.2, cy - r * 0.55), (cx, cy - r * 2.15), (cx + r * 0.2, cy - r * 0.55)), fill=_rgba(color, alpha))
            d.polygon(((cx - r * 0.2, cy + r * 0.55), (cx, cy + r * 1.95), (cx + r * 0.2, cy + r * 0.55)), fill=_rgba(color, alpha))
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#04040E")
        d.ellipse((cx - r * 0.88, cy - r * 0.88, cx + r * 0.88, cy + r * 0.88), outline=_rgba("#FFB347", 220), width=max(4, int(r * 0.05)))
    elif kind == "eclipse":
        _g(cx, cy, r * 2.4, r * 2.4, "#BFE0FF", 170)
        for i in range(44):
            ang = i * math.tau / 44.0
            spread = 0.045
            inner = r * 1.02
            outer = r * (1.75 if i % 2 == 0 else 1.35) * rng.uniform(0.9, 1.08)
            p1 = (cx + math.cos(ang - spread) * inner, cy + math.sin(ang - spread) * inner)
            p2 = (cx + math.cos(ang + spread) * inner, cy + math.sin(ang + spread) * inner)
            tip = (cx + math.cos(ang) * outer, cy + math.sin(ang) * outer)
            d.polygon((p1, tip, p2), fill=_rgba("#FFFFFF" if i % 2 == 0 else "#CFE8FF", 200))
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#06070F")
        d.ellipse((cx - r * 0.96, cy - r * 0.96, cx + r * 0.96, cy + r * 0.96), outline=_rgba("#FFE9A8", 230), width=max(5, int(r * 0.06)))
        ang = rng.uniform(0, math.tau)
        _sparkle(d, cx + math.cos(ang) * r * 1.04, cy + math.sin(ang) * r * 1.04, r * 0.34, _rgba("#FFFFFF", 255))
    elif kind == "galaxy":
        _g(cx, cy, r * 1.5, r * 1.5, colors["accent3"], 140)
        cols = ["#FFFFFF", colors["accent2"], colors["accent"], "#9BD8FF", "#FFD43B", "#FF8FAB"]
        for arm in range(3):
            off = arm * math.tau / 3.0
            for i in range(150):
                t = i / 150.0
                ang = off + t * 3.4 * math.pi
                rad = r * (0.06 + 0.94 * t)
                px = cx + math.cos(ang) * rad + rng.gauss(0.0, r * (0.02 + 0.05 * t))
                py = cy + math.sin(ang) * rad * 0.66 + rng.gauss(0.0, r * (0.02 + 0.05 * t))
                sz = max(1.5, r * 0.06 * (1.0 - t * 0.5) * rng.uniform(0.4, 1.0))
                d.ellipse((px - sz, py - sz, px + sz, py + sz), fill=_rgba(rng.choice(cols), rng.randint(130, 255)))
        d.ellipse((cx - r * 0.15, cy - r * 0.15, cx + r * 0.15, cy + r * 0.15), fill="#FFFFFF")
    elif kind == "comet":
        _g(cx, cy, r * 1.7, r * 1.7, "#7FE7FF", 160)
        tx, ty = cx + r * 4.0 * (1 if mirror else -1), cy - r * 3.2
        dx, dy = tx - cx, ty - cy
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln, dx / ln
        for width, color, alpha in ((r * 0.9, "#2E7BFF", 120), (r * 0.55, "#4CD4F0", 190), (r * 0.28, "#CFF6FF", 250), (r * 0.1, "#FFFFFF", 255)):
            d.polygon(((cx + nx * r * 0.35, cy + ny * r * 0.35), (tx + nx * width, ty + ny * width), (tx - nx * width, ty - ny * width), (cx - nx * r * 0.35, cy - ny * r * 0.35)), fill=_rgba(color, alpha))
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#EAF8FF", outline=INK, width=max(4, int(r * 0.06)))
        d.ellipse((cx - r * 0.55, cy - r * 0.55, cx + r * 0.55, cy + r * 0.55), fill="#7FE7FF")
        d.ellipse((cx - r * 0.26, cy - r * 0.26, cx + r * 0.26, cy + r * 0.26), fill="#FFFFFF")
    elif kind == "meteor":
        _g(cx, cy, r * 1.9, r * 1.9, "#FFB347", 175)
        ang = math.radians(rng.uniform(115, 150))
        tx, ty = cx + math.cos(ang) * r * 3.6, cy + math.sin(ang) * r * 3.6
        for w, color, a in ((r * 0.9, "#FF8A1E", 120), (r * 0.5, "#FFD43B", 190), (r * 0.2, "#FFFFFF", 255)):
            d.line((cx, cy, tx, ty), fill=_rgba(color, a), width=max(4, int(w)))
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#8A6A4A", outline=INK, width=max(4, int(r * 0.06)))
        d.ellipse((cx - r * 0.5, cy - r * 0.5, cx - r * 0.05, cy - r * 0.05), fill="#C9A06E")
        d.ellipse((cx + r * 0.1, cy + r * 0.15, cx + r * 0.55, cy + r * 0.5), fill="#5C4530")
    elif kind in ("rocket", "launch"):
        _g(cx, cy, r * 1.5, r * 1.5, colors["accent"], 120)
        rw = int(r * 1.15)
        rk = _rocket_layer(rw, int(rw * 1.55), base=("#F2F5FF" if kind == "launch" else "#E63946"),
                           light=("#FF5F6D" if kind == "launch" else "#FF8A8A"),
                           dark="#8C1F2B", window="#8FE3FF")
        angle = (0 if kind == "launch" else rng.uniform(-32, -22)) * (1 if not mirror else -1)
        rk = rk.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
        _paste(layer, rk, cx, cy)
    elif kind == "orbit":
        _g(cx, cy, r * 1.7, r * 1.7, "#4C8DFF", 140)
        draw_planet(d, cx - r * 0.25 * (1 if not mirror else -1), cy + r * 0.25, r * 0.52, "#2E6BFF", "#4CD98A", "#12307A", earth=True)
        size = int(r * 2.1)
        sat = _satellite_layer(size).rotate(rng.uniform(-28, 20), expand=True, resample=Image.Resampling.BICUBIC)
        _paste(layer, sat, cx + r * 0.35 * (1 if not mirror else -1), cy - r * 0.2)
    elif kind == "planets":
        _g(cx, cy, r * 1.8, r * 1.8, colors["accent2"], 120)
        for k, (ox, oy, frac) in enumerate(((-0.55, -0.2, 0.55), (0.5, 0.25, 0.7), (0.15, -0.6, 0.42))):
            pb, pl, pd = PLANET_SETS[(k * 3 + (plan_hue(colors) // 47)) % len(PLANET_SETS)]
            kind2 = ("ringed", "bands", "plain")[k % 3]
            draw_planet(d, cx + ox * r, cy + oy * r, r * frac, pb, pl, pd,
                        ring=pl if kind2 == "ringed" else None, ring_light="#FFFFFF" if kind2 == "ringed" else None,
                        ring_tilt=0.34, bands=kind2 == "bands")
    elif kind == "constellation":
        _g(cx, cy, r * 1.5, r * 1.5, "#8FD4FF", 110)
        nodes, px, py = [], cx - r * 0.8, cy - r * 0.5
        for _ in range(8):
            nodes.append((px, py))
            px = max(cx - r * 1.1, min(cx + r * 1.1, px + rng.uniform(-0.3, 0.55) * r))
            py = max(cy - r * 1.0, min(cy + r * 1.0, py + rng.uniform(-0.25, 0.45) * r))
        for a, b in zip(nodes, nodes[1:]):
            d.line((a[0], a[1], b[0], b[1]), fill=_rgba("#8FD4FF", 180), width=max(3, int(r * 0.035)))
        for nx, ny in nodes:
            _sparkle(d, nx, ny, r * rng.uniform(0.16, 0.26), _rgba("#FFFFFF", 255))
            d.ellipse((nx - r * 0.05, ny - r * 0.05, nx + r * 0.05, ny + r * 0.05), fill="#FFE066")
    elif kind == "aurora":
        _g(cx, cy, r * 1.6, r * 1.6, "#4CFFA8", 110)
        pal = ("#4CFFA8", "#48E0FF", "#B388FF", "#7CFF6B")
        for k in range(4):
            col = pal[k % len(pal)]
            x = cx - r * 0.9 + k * r * 0.6
            pts = []
            for i in range(16):
                t = i / 15.0
                y = cy - r * 1.0 + 2.0 * r * t
                pts.append((x + math.sin(t * 5.0 + k * 1.4) * r * 0.22 - r * 0.16, y))
            pts2 = [(px + r * 0.36, py) for px, py in pts][::-1]
            d.polygon(pts + pts2, fill=_rgba(col, 120))
        d.ellipse((cx - r * 0.95, cy + r * 0.55, cx + r * 0.1, cy + r * 0.95), fill="#0B1430", outline=INK, width=max(3, int(r * 0.04)))
    else:  # wormhole
        _g(cx, cy, r * 1.4, r * 1.4, "#B388FF", 160)
        ring_cols = ("#B388FF", "#7C6BFF", "#4CD4F0", "#CFF6FF", "#FFFFFF")
        for i in range(14):
            t = i / 13.0
            rx = r * (1.06 - 0.92 * t)
            col = ring_cols[min(len(ring_cols) - 1, i // 3)]
            d.ellipse((cx - rx, cy - rx * 0.85, cx + rx, cy + rx * 0.85), outline=_rgba(col, int(90 + 150 * t)), width=max(3, int(r * 0.07 * (1.0 - 0.3 * t))))
        for _ in range(34):
            ang, dist = rng.uniform(0, math.tau), rng.uniform(0.1, 0.95) * r
            px, py = cx + math.cos(ang) * dist, cy + math.sin(ang) * dist * 0.8
            pr = rng.uniform(0.02, 0.05) * r
            d.ellipse((px - pr, py - pr, px + pr, py + pr), fill=_rgba(rng.choice(("#FFFFFF", "#CFF6FF", "#FFB8FF")), rng.randint(140, 250)))
        d.ellipse((cx - r * 0.09, cy - r * 0.08, cx + r * 0.09, cy + r * 0.08), fill="#FFFFFF")


def plan_hue(colors: dict[str, str]) -> int:
    try:
        return int(colors["accent"][1:3], 16)
    except Exception:
        return 0


# --------------------------------------------------------------------------- #
# Texto: parches reutilizables
# --------------------------------------------------------------------------- #
def _font(fonts: Path, family: str, size: int):
    name = "Bangers-Regular.ttf" if family == "bangers" else "Lato-Black.ttf"
    return load_font(str(fonts / name), int(size))


def _clean_title(text: str, max_chars: int) -> str:
    """Saca emojis, recorta coletillas largas y acorta por palabras para que el título se lea entero."""
    t = str(text or "").replace("\ufe0f", "").strip()
    allowed = " áéíóúüñÁÉÍÓÚÜÑ¿?¡!.,;:-'\"()%+&/"
    t = "".join(ch for ch in t if ch.isalnum() or ch in allowed)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s*\((?:parte|part)\s*\d+\)\s*", " ", t, flags=re.IGNORECASE).strip()
    if ":" in t:
        head = t.split(":", 1)[0].strip()
        if len(head) >= 12:
            t = head
    if len(t) > max_chars:
        cut = t[: max_chars + 1]
        if " " in cut:
            cut = cut[: cut.rfind(" ")]
        t = cut.rstrip(" ,;:-") + "…"
    return t


def _fit(text: str, fonts: Path, family: str, max_w: float, max_lines: int, sizes: tuple[int, ...], max_chars: int):
    font_path = fonts / ("Bangers-Regular.ttf" if family == "bangers" else "Lato-Black.ttf")
    return fit_lines(text, font_path, max_width=max_w, max_lines=max_lines, sizes=list(sizes), max_chars=None)


def _text_patch(lines: list[str], font, *, fill: str = WHITE, stroke_width: int = 0, stroke_fill: str = INK,
                fill_lines: list[str] | None = None, highlight: str | None = None, highlight_lines: dict[int, str] | None = None,
                highlight_fg: str = INK, shadow: tuple[int, int] | None = None, shadow_fill: str = "#000000",
                vertical: bool = False) -> Image.Image:
    lh = font.size * (1.02 if vertical else 0.98)
    widths = [font.getlength(line) for line in lines]
    max_w = max(widths) if widths else 0.0
    pad = 16 + stroke_width + (max(abs(shadow[0]), abs(shadow[1])) if shadow else 0) + 18
    w = int(max_w + pad * 2)
    h = int(lh * max(1, len(lines)) + pad * 2 + font.size * 0.12)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        y = pad + i * lh
        tw = widths[i]
        x = pad + (max_w - tw) / 2.0
        hl = None
        if highlight_lines and i in highlight_lines:
            hl = highlight_lines[i]
        elif highlight:
            hl = highlight
        color = (fill_lines[i] if fill_lines and i < len(fill_lines) else fill)
        line_stroke = stroke_width
        if hl:
            if line:
                d.rounded_rectangle((x - 18, y + lh * 0.06, x + tw + 18, y + lh * 0.9), radius=int(lh * 0.18), fill=hl)
            color = highlight_fg
            line_stroke = 0
        if shadow and not hl:
            d.text((x + shadow[0], y + shadow[1]), line, font=font, fill=shadow_fill, stroke_width=line_stroke, stroke_fill=shadow_fill, anchor="la")
        d.text((x, y), line, font=font, fill=color, stroke_width=line_stroke, stroke_fill=stroke_fill, anchor="la")
    return img


def _box_patch(lines: list[str], font, *, box_fill: str, text_fill: str = INK, border: str = INK, border_w: int = 8,
               pad_x: int = 30, pad_y: int = 18, radius: int = 22, line_fills: list[str] | None = None,
               shadow: tuple[int, int] | None = None, vertical: bool = False) -> Image.Image:
    lh = font.size * (1.02 if vertical else 1.0)
    widths = [font.getlength(line) for line in lines]
    max_w = max(widths) if widths else 0.0
    w = int(max_w + pad_x * 2 + border_w * 2 + 12)
    h = int(lh * len(lines) + pad_y * 2 + border_w * 2 + 12)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bx0, by0 = border_w + 4, border_w + 4
    bx1, by1 = w - border_w - 4, h - border_w - 4
    if shadow:
        d.rounded_rectangle((bx0 + shadow[0], by0 + shadow[1], bx1 + shadow[0], by1 + shadow[1]), radius=radius, fill="#000000")
    d.rounded_rectangle((bx0, by0, bx1, by1), radius=radius, fill=box_fill, outline=border, width=border_w)
    for i, line in enumerate(lines):
        y = by0 + pad_y + i * lh + (lh - font.size) * 0.18
        color = line_fills[i] if line_fills and i < len(line_fills) else text_fill
        d.text(((bx0 + bx1) / 2.0, y + font.size * 0.46), line, font=font, fill=color, anchor="mm")
    return img


def _pill_patch(text: str, font, *, fill: str, fg: str = INK, pad_x: int = 22, pad_y: int = 9,
                outline: str | None = None, outline_w: int = 0) -> Image.Image:
    tw = font.getlength(text)
    asc, desc = font.getmetrics()
    w = int(tw + pad_x * 2 + outline_w * 2 + 6)
    h = int(asc + desc + pad_y * 2 + outline_w * 2)
    img = Image.new("RGBA", (w + 8, h + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4, 4, w + 4, h + 4), radius=(h + 8) / 2, fill=fill, outline=outline, width=outline_w)
    d.text((4 + w / 2.0, 4 + h / 2.0), text, font=font, fill=fg, anchor="mm")
    return img


def _neon_patch(lines: list[str], font, *, fill: str, stroke_fill: str, stroke_width: int, glow_color: str,
                fill_lines: list[str] | None = None, glow_radius: float = 12.0) -> Image.Image:
    base = _text_patch(lines, font, fill=fill, stroke_width=stroke_width, stroke_fill=stroke_fill, fill_lines=fill_lines)
    glow = Image.new("RGBA", base.size, (0, 0, 0, 0))
    alpha = base.getchannel("A")
    glow_col = Image.new("RGBA", base.size, _rgba(glow_color, 255))
    glow_col.putalpha(alpha)
    glow = glow_col.filter(ImageFilter.GaussianBlur(glow_radius))
    out = Image.new("RGBA", base.size, (0, 0, 0, 0))
    out.alpha_composite(glow)
    out.alpha_composite(glow)
    out.alpha_composite(base)
    return out


def _strip_lines_patch(lines: list[str], font, *, strips: list[str], text_fill: str = INK, border: str = INK,
                       border_w: int = 5, pad_x: int = 20, pad_y: int = 8, gap: int = 8) -> Image.Image:
    lh = font.size * 1.0 + pad_y * 2 + border_w * 2
    widths = [font.getlength(line) + pad_x * 2 + border_w * 2 for line in lines]
    max_w = max(widths) if widths else 1.0
    w = int(max_w + 16)
    h = int(lh * len(lines) + gap * (len(lines) - 1) + 16)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        y0 = 8 + i * (lh + gap)
        sw = widths[i]
        x0 = 8 + (max_w - sw) / 2.0
        fill = strips[i % len(strips)] if strips else "#FFFFFF"
        d.rounded_rectangle((x0 + 4, y0 + 5, x0 + sw + 4, y0 + lh + 5), radius=12, fill=_rgba(INK, 150))
        d.rounded_rectangle((x0, y0, x0 + sw, y0 + lh), radius=12, fill=fill, outline=border, width=border_w)
        d.text((x0 + sw / 2.0, y0 + lh / 2.0), line, font=font, fill=text_fill, anchor="mm")
    return img


def _tape(canvas: Image.Image, cx: float, cy: float, w: float, h: float, angle: float, color: str = "#FFE9A0") -> None:
    sw = int(max(w, h) * 1.6 + 20)
    patch = Image.new("RGBA", (sw, sw), (0, 0, 0, 0))
    d = ImageDraw.Draw(patch)
    box = (sw / 2 - w / 2, sw / 2 - h / 2, sw / 2 + w / 2, sw / 2 + h / 2)
    d.rectangle(box, fill=_rgba(color, 170))
    for k in range(5):
        x = box[0] + (k + 0.5) * w / 5.0
        d.line((x, box[1] + 4, x, box[3] - 4), fill=_rgba("#FFFFFF", 70), width=3)
    _put(canvas, patch, cx, cy, angle)


def _brand_at(canvas: Image.Image, patch: Image.Image, side: str, y: float = 48.0, margin: float = 24.0, angle: float = 0.0) -> None:
    x = margin + patch.width / 2.0 if side == "left" else THUMB_W - margin - patch.width / 2.0
    _put(canvas, patch, x, y, angle)


def _side_brand(canvas: Image.Image, brand: str, fonts: Path, size: int, *, side: str, y: float = 48.0,
                fill: Any = INK, fg: Any = WHITE, outline: Any = None, outline_w: int = 0,
                pad_x: int = 20, pad_y: int = 8, angle: float = 0.0) -> None:
    patch = _pill_patch(brand, _font(fonts, "lato", size), fill=fill, fg=fg, pad_x=pad_x, pad_y=pad_y, outline=outline, outline_w=outline_w)
    _brand_at(canvas, patch, side, y, angle=angle)


# --------------------------------------------------------------------------- #
# El stickman grande de primer plano (para la portada "face")
# --------------------------------------------------------------------------- #
def _draw_shock_bust(canvas: Image.Image, hx: float, hy: float, hr: float, facing: int) -> None:
    d = ImageDraw.Draw(canvas)
    f = 1 if facing >= 0 else -1
    # Torso y brazo levantado, con contorno de tinta.
    neck_y = hy + hr * 0.95
    for width, color in ((int(hr * 0.30), INK), (int(hr * 0.18), "#F7FAFF")):
        d.line((hx, neck_y - hr * 0.05, hx - f * hr * 0.10, THUMB_H + 60), fill=color, width=width)
    sh = (hx + f * hr * 0.16, neck_y + hr * 0.22)
    hand = (hx + f * hr * 1.30, hy + hr * 0.42)
    elb = (hx + f * hr * 0.78, hy + hr * 1.05)
    for width, color in ((int(hr * 0.24), INK), (int(hr * 0.14), "#F7FAFF")):
        d.line((sh[0], sh[1], elb[0], elb[1]), fill=color, width=width)
        d.line((elb[0], elb[1], hand[0], hand[1]), fill=color, width=width)
        for p in (elb, hand):
            d.ellipse((p[0] - width / 2, p[1] - width / 2, p[0] + width / 2, p[1] + width / 2), fill=color)
    d.ellipse((hand[0] - hr * 0.16, hand[1] - hr * 0.16, hand[0] + hr * 0.16, hand[1] + hr * 0.16), fill=STICKMAN_ACCENT, outline=INK, width=max(4, int(hr * 0.05)))
    hand2 = (hx - f * hr * 1.05, hy + hr * 0.55)
    elb2 = (hx - f * hr * 0.72, hy + hr * 1.1)
    sh2 = (hx - f * hr * 0.16, neck_y + hr * 0.22)
    for width, color in ((int(hr * 0.24), INK), (int(hr * 0.14), "#F7FAFF")):
        d.line((sh2[0], sh2[1], elb2[0], elb2[1]), fill=color, width=width)
        d.line((elb2[0], elb2[1], hand2[0], hand2[1]), fill=color, width=width)
        for p in (elb2, hand2):
            d.ellipse((p[0] - width / 2, p[1] - width / 2, p[0] + width / 2, p[1] + width / 2), fill=color)
    d.ellipse((hand2[0] - hr * 0.16, hand2[1] - hr * 0.16, hand2[0] + hr * 0.16, hand2[1] + hr * 0.16), fill=STICKMAN_ACCENT, outline=INK, width=max(4, int(hr * 0.05)))
    # Cabeza gigante.
    d.ellipse((hx - hr, hy - hr, hx + hr, hy + hr), fill="#FFE3BA", outline=INK, width=max(8, int(hr * 0.085)))
    d.arc((hx - hr * 0.82, hy - hr * 0.98, hx + hr * 0.82, hy + hr * 0.3), 203, 286, fill=INK, width=max(6, int(hr * 0.075)))
    # Ojos grandes mirando al objeto.
    for side in (-1, 1):
        ex = hx + f * hr * 0.12 + side * hr * 0.28
        ey = hy - hr * 0.10
        erx, ery = hr * 0.19, hr * 0.24
        d.ellipse((ex - erx, ey - ery, ex + erx, ey + ery), fill="#FFFFFF", outline=INK, width=max(4, int(hr * 0.05)))
        pr = hr * 0.09
        px = ex + f * hr * 0.07
        d.ellipse((px - pr, ey - pr * 1.15, px + pr, ey + pr * 1.15), fill=INK)
        d.ellipse((px - pr * 0.4, ey - pr * 0.75, px + pr * 0.05, ey - pr * 0.25), fill="#FFFFFF")
        # Ceja levantada.
        d.line((ex - side * hr * 0.2, ey - ery - hr * 0.11, ex + side * hr * 0.2, ey - ery - hr * 0.2 if side * f > 0 else ey - ery - hr * 0.08),
               fill=INK, width=max(5, int(hr * 0.055)))
    # Boca abierta de sorpresa.
    mx, my = hx + f * hr * 0.1, hy + hr * 0.42
    d.ellipse((mx - hr * 0.27, my - hr * 0.22, mx + hr * 0.27, my + hr * 0.28), fill="#7A1F36", outline=INK, width=max(4, int(hr * 0.055)))
    d.ellipse((mx - hr * 0.13, my + hr * 0.06, mx + hr * 0.13, my + hr * 0.25), fill="#FF7A8A")


# --------------------------------------------------------------------------- #
# Portadas: cada una tiene su propia composición
# --------------------------------------------------------------------------- #
def _title_short_or_wide(fonts: Path, title: str, short: bool, family: str, max_w: float, max_lines: int,
                         sizes: tuple[int, ...], max_chars: int):
    return _fit(title, fonts, family, max_w, max_lines, sizes, max_chars)


def _cover_face(canvas: Image.Image, plan: dict[str, Any], title: str, sub: str, brand: str,
                fonts: Path, colors: dict[str, str], rng: random.Random) -> None:
    short = plan["layout"] == "short"
    mirror = plan["mirror"]
    theme = _dark_bg(canvas, plan, rng)
    _stars(canvas, rng, 70)

    if short:
        obj_x, obj_y, obj_r = 640.0, 330.0, 118.0
        _glow(canvas, 640, 340, 260, 260, colors["accent"], 110)
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        _draw_object(layer, plan["scene"], obj_x, obj_y, obj_r, rng=rng, colors={**colors, "planet_set": plan["planet"]})
        canvas.alpha_composite(layer)
        _draw_shock_bust(canvas, 640.0, 598.0, 112.0, 1 if plan["facing"] >= 0 else -1)
        font, lines = _title_short_or_wide(fonts, title, True, "bangers", 345, 2, (82, 74, 66, 58, 52, 46, 40), 44)
        patch = _text_patch(lines, font, fill=colors["playful"], stroke_width=9, stroke_fill=INK, shadow=(5, 7))
        _put(canvas, patch, 640, 123, plan["tilt"])
        size = 40
        _put(canvas, _burst_patch("?", size, colors["accent2"], INK, fonts / "Bangers-Regular.ttf"), 782, 452, 10)
        _put(canvas, _pill_patch(brand, _font(fonts, "lato", 20), fill=colors["accent"], fg=INK, pad_x=15, pad_y=6, outline=INK, outline_w=3), 640, 26, 0)
        return

    bx = 1010.0 if mirror else 270.0
    ox = 390.0 if mirror else 890.0
    facing = -1 if mirror else 1
    _glow(canvas, ox, 260, 330, 300, colors["accent"], 120)
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _draw_object(layer, plan["scene"], ox, 255.0, 170.0, rng=rng, colors={**colors, "planet_set": plan["planet"]}, mirror=mirror)
    canvas.alpha_composite(layer)
    _draw_shock_bust(canvas, bx, 300.0, 168.0, facing)
    font, lines = _title_short_or_wide(fonts, title, False, "bangers", 560, 3, (120, 108, 96, 86, 76, 66, 58, 50), 58)
    patch = _text_patch(lines, font, fill=colors["playful"], stroke_width=11, stroke_fill=INK, shadow=(7, 9),
                        fill_lines=[colors["playful"], WHITE, colors["playful"]][: len(lines)])
    tx = ox + 8
    _put(canvas, patch, tx, 512, plan["tilt"])
    _put(canvas, _burst_patch("?", 62, colors["accent2"], INK, fonts / "Bangers-Regular.ttf"), ox + (150 if not mirror else -150), 120, 12)
    _side_brand(canvas, brand, fonts, 30, side=("left" if mirror else "right"), y=62, fill=colors["accent"], fg=INK, outline=INK, outline_w=4, pad_x=24, pad_y=10)


def _cover_hero(canvas: Image.Image, plan: dict[str, Any], title: str, sub: str, brand: str,
                fonts: Path, colors: dict[str, str], rng: random.Random) -> None:
    short = plan["layout"] == "short"
    mirror = plan["mirror"]
    _gradient_bg(canvas, colors["deep1"], colors["deep2"])
    _stars(canvas, rng, 50)
    if short:
        obj_x, obj_y, obj_r = 640.0, 395.0, 122.0
    else:
        obj_x, obj_y, obj_r = (390.0 if mirror else 890.0), 300.0, 208.0
    rays = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _rays(rays, obj_x, obj_y, colors["accent"], wedges=18, alpha=42)
    canvas.alpha_composite(rays)
    _glow(canvas, obj_x, obj_y, obj_r * 2.0, obj_r * 2.0, colors["accent2"], 110)
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _draw_object(layer, plan["scene"], obj_x, obj_y, obj_r, rng=rng, colors={**colors, "planet_set": plan["planet"]}, mirror=mirror)
    canvas.alpha_composite(layer)

    if short:
        # Suelo curvo y stickman chico apuntando al objeto.
        d = ImageDraw.Draw(canvas)
        draw_ground_arc(d, 640, 668 + 900, 900, 668, colors["deep1"], colors["accent"], rim_width=7)
        draw_stickman(d, cx=540, feet_y=706, t=0.35, pose="point", facing=1, accent=STICKMAN_ACCENT, scale=0.72)
        box = (452, 46, 828, 226)
        d.rounded_rectangle(box, radius=26, fill=_rgba(INK, 238), outline=colors["accent"], width=5)
        font, lines = _title_short_or_wide(fonts, title, True, "lato", 330, 2, (54, 48, 43, 38, 34, 30), 42)
        fills = [WHITE, colors["accent"]]
        patch = _text_patch(lines, font, fill=WHITE, fill_lines=fills[: len(lines)], vertical=True)
        _put(canvas, patch, 640, 112, 0)
        _put(canvas, _pill_patch(brand, _font(fonts, "lato", 20), fill=colors["accent"], fg=INK, pad_x=15, pad_y=6, outline=INK, outline_w=3), 640, 30, 0)
        return

    d = ImageDraw.Draw(canvas)
    draw_ground_arc(d, 640, 660 + 1150, 1150, 660, colors["deep1"], colors["accent"], rim_width=8)
    stick_x = 1130.0 if mirror else 150.0
    facing = -1 if mirror else 1
    draw_stickman(d, cx=stick_x, feet_y=702, t=0.35, pose="point", facing=facing, accent=STICKMAN_ACCENT, scale=0.92)
    # Banner sólido del lado opuesto al stickman.
    if mirror:
        bx0, bx1, tx, align = 0, 1000, 60, "left"
    else:
        bx0, bx1, tx, align = 350, 1280, 396, "left"
    d.rounded_rectangle((bx0 - 20, 566, bx1 + 20, 740), radius=0, fill=_rgba(INK, 240))
    d.rectangle((bx0, 566, bx1, 574), fill=colors["accent"])
    font, lines = _fit(title, fonts, "lato", 760, 2, (68, 60, 54, 48, 42, 36, 30), 62)
    patch = _text_patch(lines, font, fill=WHITE, fill_lines=[WHITE, colors["accent"]][: len(lines)], vertical=True)
    if align == "left":
        _paste(canvas, patch, tx + patch.width / 2.0 - 26, 642)
    else:
        _paste(canvas, patch, tx - patch.width / 2.0 + 26, 642)
    bside = "left" if mirror else "right"
    _side_brand(canvas, brand, fonts, 28, side=bside, y=50, fill=colors["accent"], fg=INK, outline=INK, outline_w=4, pad_x=22, pad_y=9)
    if sub:
        sub_patch = _pill_patch(sub.upper(), _font(fonts, "lato", 26), fill=WHITE, fg=INK, pad_x=18, pad_y=7, outline=INK, outline_w=3)
        _brand_at(canvas, sub_patch, "right" if bside == "left" else "left", 50)


def _cover_comic(canvas: Image.Image, plan: dict[str, Any], title: str, sub: str, brand: str,
                 fonts: Path, colors: dict[str, str], rng: random.Random) -> None:
    short = plan["layout"] == "short"
    canvas.alpha_composite(Image.new("RGBA", canvas.size, _rgba(INK, 255)))
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if short:
        top = (452, 22, 828, 310)
        bot = (452, 338, 828, 698)
    else:
        top = (26, 26, 628, 694)
        bot = (652, 26, 1254, 694)
    # Panel brillante con el objeto principal.
    d.rounded_rectangle(top, radius=16, fill=colors["bright1"], outline=INK, width=8)
    # Panel oscuro con el signo de pregunta y el stickman.
    d.rounded_rectangle(bot, radius=16, fill=colors["deep1"], outline=INK, width=8)
    ht = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _halftone(ht, (top[0] + 8, top[1] + 8, top[2] - 8, top[3] - 8), INK, step=24, rmax=8, alpha=42, corner="tl")
    _halftone(ht, (bot[0] + 8, bot[1] + 8, bot[2] - 8, bot[3] - 8), colors["accent"], step=26, rmax=7, alpha=34, corner="br")
    canvas.alpha_composite(layer)
    canvas.alpha_composite(ht)

    if short:
        obj_c = (640.0, 168.0, 76.0)
        q_c = (768.0, 470.0, 36.0)
        st = (585.0, 690.0, 0.78)
        title_pos, max_w, max_lines, sizes, chars = (640, 322), 330, 2, (62, 56, 50, 44, 38, 34), 40
    else:
        obj_c = (327.0, 385.0, 150.0)
        q_c = (1000.0, 250.0, 86.0)
        st = (900.0, 668.0, 0.92)
        title_pos, max_w, max_lines, sizes, chars = (640, 118), 520, 2, (108, 96, 86, 76, 66, 58, 50, 44), 52
    ol = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _draw_object(ol, plan["scene"], obj_c[0], obj_c[1], obj_c[2], rng=rng, colors={**colors, "planet_set": plan["planet"]})
    _sparkles(ol, rng, top[0] + 20, top[2] - 20, top[1] + 20, top[3] - 20, 8, (WHITE, "#FFE066"))
    canvas.alpha_composite(ol)
    _put(canvas, _burst_patch("?", q_c[2], colors["playful"], INK, fonts / "Bangers-Regular.ttf", border_w=6, spike=12), q_c[0], q_c[1], -8)
    sd = ImageDraw.Draw(canvas)
    draw_stickman(sd, cx=st[0], feet_y=st[1], t=0.35, pose=("cheer" if plan["pose"] in ("cheer", "jump", "wave") else "point"),
                  facing=-1, accent=STICKMAN_ACCENT, scale=st[2])
    font, lines = _title_short_or_wide(fonts, title, short, "bangers", max_w, max_lines, sizes, chars)
    patch = _box_patch(lines, font, box_fill=colors["playful"], text_fill=INK, border=INK, border_w=7 if short else 9,
                       pad_x=20 if short else 30, pad_y=10 if short else 16, radius=18 if short else 24, shadow=(5, 7))
    _put(canvas, patch, title_pos[0], title_pos[1], plan["tilt"] * 1.4)
    if short:
        _put(canvas, _pill_patch(brand, _font(fonts, "lato", 20), fill=WHITE, fg=INK, pad_x=14, pad_y=6, outline=INK, outline_w=3), 540, 44, 0)
    else:
        _side_brand(canvas, brand, fonts, 28, side="left", y=660, fill=WHITE, fg=INK, outline=INK, outline_w=4, pad_x=22, pad_y=9)


def _cover_pop(canvas: Image.Image, plan: dict[str, Any], title: str, sub: str, brand: str,
               fonts: Path, colors: dict[str, str], rng: random.Random) -> None:
    short = plan["layout"] == "short"
    mirror = plan["mirror"]
    _gradient_bg(canvas, colors["bright1"], colors["accent3"])
    deco = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _halftone(deco, (0, 0, 520, 380), INK, step=26, rmax=12, alpha=46, corner="tl")
    _halftone(deco, (760, 340, 1280, 720), INK, step=26, rmax=12, alpha=46, corner="br")
    canvas.alpha_composite(deco)
    # Franja diagonal que cruza detrás del título.
    band = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    y = 250 if not short else 330
    bd.polygon(((-40, y), (THUMB_W + 40, y - 150), (THUMB_W + 40, y - 60), (-40, y + 90)), fill=_rgba(WHITE, 55))
    canvas.alpha_composite(band)

    if short:
        _glow(canvas, 745, 560, 130, 130, WHITE, 80)
        ol = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        _draw_object(ol, plan["scene"], 748.0, 560.0, 82.0, rng=rng, colors={**colors, "planet_set": plan["planet"]})
        canvas.alpha_composite(ol)
        d = ImageDraw.Draw(canvas)
        draw_stickman(d, cx=540, feet_y=706, t=0.35, pose=plan["pose"], facing=1, accent=STICKMAN_ACCENT, scale=0.80)
        font, lines = _title_short_or_wide(fonts, title, True, "bangers", 350, 3, (96, 86, 76, 66, 58, 50, 44), 44)
        hl = {1: colors["playful"]}
        patch = _text_patch(lines, font, fill=WHITE, stroke_width=10, stroke_fill=INK, fill_lines=[WHITE] * len(lines),
                            highlight_lines=hl, highlight_fg=INK, shadow=(5, 7))
        _put(canvas, patch, 640, 214, plan["tilt"])
        _put(canvas, _pill_patch(brand, _font(fonts, "lato", 20), fill=INK, fg=WHITE, pad_x=15, pad_y=6), 640, 34, 0)
        return

    stick_x = 1130.0 if mirror else 150.0
    obj_x = 300.0 if mirror else 1040.0
    d = ImageDraw.Draw(canvas)
    draw_stickman(d, cx=stick_x, feet_y=708, t=0.35, pose=plan["pose"], facing=-1 if mirror else 1, accent=STICKMAN_ACCENT, scale=0.95)
    ol = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _draw_object(ol, plan["scene"], obj_x, 540.0, 92.0, rng=rng, colors={**colors, "planet_set": plan["planet"]}, mirror=mirror)
    canvas.alpha_composite(ol)
    font, lines = _fit(title, fonts, "bangers", 730, 3, (162, 144, 126, 110, 96, 82, 68, 56), 64)
    fills = [WHITE, INK, WHITE, INK]
    hl = {i: colors["playful"] for i in range(1, len(lines), 2)}
    patch = _text_patch(lines, font, fill=WHITE, stroke_width=13, stroke_fill=INK, fill_lines=fills[: len(lines)],
                        highlight_lines=hl, highlight_fg=INK, shadow=(7, 9))
    _put(canvas, patch, 620 if not mirror else 660, 252, plan["tilt"])
    _side_brand(canvas, brand, fonts, 28, side=("right" if mirror else "left"), y=48, fill=INK, fg=WHITE, pad_x=22, pad_y=9, angle=-2)


def _cover_spotlight(canvas: Image.Image, plan: dict[str, Any], title: str, sub: str, brand: str,
                     fonts: Path, colors: dict[str, str], rng: random.Random) -> None:
    short = plan["layout"] == "short"
    mirror = plan["mirror"]
    canvas.alpha_composite(Image.new("RGBA", canvas.size, (2, 3, 10, 255)))
    _stars(canvas, rng, 60)
    if short:
        obj_x, obj_y, obj_r = 640.0, 356.0, 118.0
    else:
        obj_x, obj_y, obj_r = (400.0 if mirror else 880.0), 330.0, 238.0
    _glow(canvas, obj_x, obj_y, obj_r * 2.2, obj_r * 2.2, colors["accent"], 90)
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _draw_object(layer, plan["scene"], obj_x, obj_y, obj_r, rng=rng, colors={**colors, "planet_set": plan["planet"]}, mirror=mirror)
    canvas.alpha_composite(layer)

    d = ImageDraw.Draw(canvas)
    horizon = 668.0 if short else 655.0
    pts = [(-20.0, THUMB_H + 40.0), (-20.0, horizon + 20.0)]
    for i in range(41):
        x = -20.0 + (THUMB_W + 40.0) * i / 40.0
        y = horizon + 18.0 * math.sin(i * 0.42 + plan["tilt"]) + 10.0 * math.sin(i * 0.9 + 1.3)
        pts.append((x, y))
    pts.append((THUMB_W + 20.0, THUMB_H + 40.0))
    d.polygon(pts, fill="#04050D")
    d.line(pts[1:-1], fill=_rgba(colors["accent"], 200), width=4)

    if short:
        draw_stickman(d, cx=640, feet_y=704, t=0.35, pose="point" if plan["pose"] != "wave" else "wave", facing=1 if not mirror else -1, accent=STICKMAN_ACCENT, scale=0.78)
        font, lines = _fit(title, fonts, "lato", 338, 3, (62, 56, 50, 44, 38, 34), 44)
        patch = _text_patch(lines, font, fill=colors["accent"], fill_lines=[WHITE, WHITE, colors["accent"]][: len(lines)], shadow=(3, 4), vertical=True)
        _paste(canvas, patch, 640, 40 + patch.height / 2.0)
        _put(canvas, _pill_patch(brand, _font(fonts, "lato", 16), fill=_rgba(INK, 190), fg=colors["accent"], pad_x=11, pad_y=5), 640, 21, 0)
        return

    stick_x = 1080.0 if mirror else 200.0
    draw_stickman(d, cx=stick_x, feet_y=700, t=0.35, pose="point", facing=-1 if mirror else 1, accent=STICKMAN_ACCENT, scale=1.08)
    font, lines = _fit(title, fonts, "lato", 470, 3, (86, 78, 70, 62, 54, 46, 40), 58)
    patch = _text_patch(lines, font, fill=WHITE, fill_lines=[WHITE, WHITE, colors["accent"]][: len(lines)], shadow=(4, 5), vertical=True)
    if mirror:
        _paste(canvas, patch, 1216 - patch.width / 2.0, 188 + patch.height / 2.0)
        d.rectangle((1216 - 92, 150, 1216, 158), fill=colors["accent"])
    else:
        _paste(canvas, patch, 64 + patch.width / 2.0, 188 + patch.height / 2.0)
        d.rectangle((64, 150, 156, 158), fill=colors["accent"])
    bside = "left" if mirror else "right"
    _side_brand(canvas, brand, fonts, 26, side=bside, y=54, fill=_rgba(INK, 200), fg=colors["accent"], pad_x=16, pad_y=7)
    if sub:
        sub_patch = _pill_patch(sub.upper(), _font(fonts, "lato", 25), fill=_rgba(INK, 190), fg=WHITE, pad_x=16, pad_y=7, outline=colors["accent"], outline_w=2)
        _brand_at(canvas, sub_patch, "right" if bside == "left" else "left", 54)


def _cover_zoom(canvas: Image.Image, plan: dict[str, Any], title: str, sub: str, brand: str,
                fonts: Path, colors: dict[str, str], rng: random.Random) -> None:
    short = plan["layout"] == "short"
    mirror = plan["mirror"]
    _gradient_bg(canvas, colors["bright2"], colors["deep3"])
    rays = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    mcx, mcy, mr = (640.0, 336.0, 128.0) if short else ((410.0 if mirror else 870.0), 352.0, 188.0)
    _rays(rays, mcx, mcy, WHITE, wedges=20, alpha=34, reach=1500)
    canvas.alpha_composite(rays)
    half = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _halftone(half, (0, 420, 520, 720), INK, step=26, rmax=10, alpha=44, corner="bl")
    _halftone(half, (800, 0, 1280, 330), INK, step=26, rmax=10, alpha=44, corner="tr")
    canvas.alpha_composite(half)

    d = ImageDraw.Draw(canvas)
    # Mango de la lupa.
    hx, hy = math.cos(math.radians(45)), math.sin(math.radians(45))
    p0 = (mcx + hx * (mr + 6), mcy + hy * (mr + 6))
    p1 = (mcx + hx * (mr + 120), mcy + hy * (mr + 120))
    for width, color in ((int(mr * 0.26), INK), (int(mr * 0.15), "#F2F5FF")):
        d.line((p0[0], p0[1], p1[0], p1[1]), fill=color, width=width)
        d.ellipse((p1[0] - width / 2, p1[1] - width / 2, p1[0] + width / 2, p1[1] + width / 2), fill=color)
    # Interior circular de la lupa.
    patch = Image.new("RGBA", (int(mr * 2), int(mr * 2)), (0, 0, 0, 0))
    pd = ImageDraw.Draw(patch)
    pd.ellipse((0, 0, mr * 2, mr * 2), fill=_rgba(colors["deep1"], 255))
    for _ in range(40):
        ang, dist = rng.uniform(0, math.tau), rng.uniform(0.1, 0.92) * mr
        sx, sy = mr + math.cos(ang) * dist, mr + math.sin(ang) * dist
        sr = rng.uniform(1.0, 2.6)
        pd.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=(255, 255, 255, rng.randint(120, 230)))
    obj_layer = Image.new("RGBA", (int(mr * 2), int(mr * 2)), (0, 0, 0, 0))
    _draw_object(obj_layer, plan["scene"], mr, mr, mr * 0.62, rng=rng, colors={**colors, "planet_set": plan["planet"]}, mirror=mirror)
    mask = Image.new("L", (int(mr * 2), int(mr * 2)), 0)
    ImageDraw.Draw(mask).ellipse((2, 2, mr * 2 - 2, mr * 2 - 2), fill=255)
    patch.alpha_composite(Image.composite(obj_layer, Image.new("RGBA", obj_layer.size, (0, 0, 0, 0)), mask))
    _paste(canvas, patch, mcx, mcy)
    d = ImageDraw.Draw(canvas)
    d.ellipse((mcx - mr, mcy - mr, mcx + mr, mcy + mr), outline=INK, width=int(mr * 0.20))
    d.ellipse((mcx - mr, mcy - mr, mcx + mr, mcy + mr), outline=WHITE, width=int(mr * 0.11))
    d.ellipse((mcx - mr - int(mr * 0.1), mcy - mr - int(mr * 0.1), mcx + mr + int(mr * 0.1), mcy + mr + int(mr * 0.1)), outline=INK, width=int(mr * 0.06))
    # Flecha roja que señala la lupa.
    if short:
        a_start = (475.0, 600.0)
        a_tip = (mcx - mr * 0.98, mcy + mr * 0.55)
    else:
        side = 1 if not mirror else -1
        a_start = (mcx - side * (mr + 300), mcy + mr * 0.55)
        a_tip = (mcx - side * (mr + 12), mcy + mr * 0.15)
    ax, ay = a_tip[0] - a_start[0], a_tip[1] - a_start[1]
    al = math.hypot(ax, ay) or 1.0
    ux, uy = ax / al, ay / al
    px_, py_ = -uy, ux
    head_len = 62.0 if not short else 46.0
    head_w = 44.0 if not short else 34.0
    shaft_w = 20.0 if not short else 15.0
    base = (a_tip[0] - ux * head_len, a_tip[1] - uy * head_len)
    arrow = [
        (a_start[0] + px_ * shaft_w, a_start[1] + py_ * shaft_w),
        (base[0] + px_ * shaft_w, base[1] + py_ * shaft_w),
        (base[0] + px_ * head_w, base[1] + py_ * head_w),
        a_tip,
        (base[0] - px_ * head_w, base[1] - py_ * head_w),
        (base[0] - px_ * shaft_w, base[1] - py_ * shaft_w),
        (a_start[0] - px_ * shaft_w, a_start[1] - py_ * shaft_w),
    ]
    d.polygon(arrow, fill="#FF3B30", outline=INK, width=7)

    if short:
        draw_stickman(d, cx=575, feet_y=706, t=0.35, pose="point", facing=1, accent=STICKMAN_ACCENT, scale=0.72)
        font, lines = _fit(title, fonts, "lato", 340, 2, (62, 56, 50, 44, 38, 34), 42)
        patch = _text_patch(lines, font, fill=INK, highlight=colors["playful"], highlight_fg=INK, shadow=(3, 4), vertical=True)
        _put(canvas, patch, 640, 112, plan["tilt"] * 0.6)
        _put(canvas, _pill_patch(brand, _font(fonts, "lato", 19), fill=INK, fg=WHITE, pad_x=14, pad_y=6), 640, 24, 0)
        return

    stick_x = 1060.0 if mirror else 210.0
    draw_stickman(d, cx=stick_x, feet_y=702, t=0.35, pose="point", facing=-1 if mirror else 1, accent=STICKMAN_ACCENT, scale=1.02)
    font, lines = _fit(title, fonts, "lato", 520, 3, (102, 92, 82, 72, 62, 54, 46, 40), 58)
    patch = _text_patch(lines, font, fill=INK, highlight=colors["playful"], highlight_fg=INK, shadow=(4, 5), vertical=True)
    _put(canvas, patch, 950 if mirror else 330, 270, plan["tilt"] * 0.6)
    _side_brand(canvas, brand, fonts, 27, side=("right" if mirror else "left"), y=48, fill=INK, fg=WHITE, pad_x=20, pad_y=9)


def _cover_split(canvas: Image.Image, plan: dict[str, Any], title: str, sub: str, brand: str,
                 fonts: Path, colors: dict[str, str], rng: random.Random) -> None:
    short = plan["layout"] == "short"
    mirror = plan["mirror"]
    split = 340.0 if short else 640.0
    if short:
        canvas.alpha_composite(Image.new("RGBA", (THUMB_W, int(split)), _rgba(colors["bright1"], 255)))
        canvas.alpha_composite(Image.new("RGBA", (THUMB_W, THUMB_H - int(split)), _rgba(colors["deep1"], 255)), (0, int(split)))
        bright_box = (0, 0, THUMB_W, split)
        dark_box = (0, split, THUMB_W, THUMB_H)
    else:
        left_w = int(split)
        canvas.alpha_composite(Image.new("RGBA", (left_w, THUMB_H), _rgba(colors["bright1"], 255)))
        canvas.alpha_composite(Image.new("RGBA", (THUMB_W - left_w, THUMB_H), _rgba(colors["deep1"], 255)), (left_w, 0))
        bright_box = (0, 0, split, THUMB_H)
        dark_box = (split, 0, THUMB_W, THUMB_H)
    deco = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _halftone(deco, bright_box, INK, step=26, rmax=11, alpha=42, corner="tl")
    _stars(deco, rng, 40, y0=(split / THUMB_H if short else 0.0), y1=1.0)
    canvas.alpha_composite(deco)

    if short:
        obj = (640.0, 232.0, 82.0)
        stick = (555.0, 704.0, 0.78, 1)
        burst = (640.0, split, 42.0)
        title_pos, max_w, max_lines, sizes, chars = (640, 122), 330, 2, (54, 48, 43, 39, 35, 32), 42
        st_other = (770.0, 470.0, 34.0)
    else:
        obj = (315.0, 320.0, 150.0)
        stick = (190.0, 702.0, 0.9, 1)
        burst = (split, 372.0, 88.0)
        title_pos, max_w, max_lines, sizes, chars = (640, 128), 860, 2, (74, 66, 58, 52, 46, 40, 36), 56
        st_other = (1010.0, 660.0, 0.0)

    ol = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _glow(ol, obj[0], obj[1], obj[2] * 1.25, obj[2] * 1.25, _rgba(INK, 150), 130)
    _draw_object(ol, plan["scene"], obj[0], obj[1], obj[2], rng=rng, colors={**colors, "planet_set": plan["planet"]})
    canvas.alpha_composite(ol)
    d = ImageDraw.Draw(canvas)
    draw_stickman(d, cx=stick[0], feet_y=stick[1], t=0.35, pose="point" if plan["pose"] != "cheer" else "cheer", facing=stick[3], accent=STICKMAN_ACCENT, scale=stick[2])
    if short:
        draw_stickman(d, cx=770, feet_y=706, t=0.35, pose="wave", facing=-1, accent=STICKMAN_ACCENT, scale=0.62)
    else:
        draw_stickman(d, cx=1010, feet_y=700, t=0.35, pose="cheer" if plan["pose"] != "wave" else "wave", facing=-1, accent=STICKMAN_ACCENT, scale=1.0)
    # Línea divisoria y estrella "VS".
    d = ImageDraw.Draw(canvas)
    if short:
        d.rectangle((0, split - 5, THUMB_W, split + 5), fill=INK)
    else:
        d.rectangle((split - 5, 0, split + 5, THUMB_H), fill=INK)
    _put(canvas, _burst_patch("VS", burst[2], colors["playful"], INK, fonts / "Bangers-Regular.ttf", border_w=6 if short else 8), burst[0], burst[1], -8)
    font, lines = _fit(title, fonts, "bangers", max_w, max_lines, sizes, chars)
    patch = _box_patch(lines, font, box_fill=colors["playful"], text_fill=INK, border=INK, border_w=6 if short else 9,
                       pad_x=20 if short else 34, pad_y=10 if short else 18, radius=16 if short else 22, shadow=(5, 7))
    _put(canvas, patch, title_pos[0], title_pos[1], -2.0 + plan["tilt"] * 0.4)
    brand_patch = _pill_patch(brand, _font(fonts, "lato", 17 if short else 27), fill=INK, fg=WHITE, pad_x=12 if short else 20, pad_y=5 if short else 9)
    if short:
        _put(canvas, brand_patch, 640, 21, 0)
    else:
        _brand_at(canvas, brand_patch, "left", 46)


def _object_sticker_patch(kind: str, r: float, *, rng: random.Random, colors: dict[str, str], planet: tuple[str, str, str],
                          grow: float = 15.0, edge_w: float = 8.0) -> Image.Image:
    size = int(r * 3.4)
    base = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    _draw_object(base, kind, size / 2.0, size / 2.0, r, rng=rng, colors={**colors, "planet_set": planet, "no_glow": True})
    margin = int(grow + edge_w + 16)
    big = Image.new("RGBA", (size + margin * 2, size + margin * 2), (0, 0, 0, 0))
    big.alpha_composite(base, (margin, margin))
    alpha = big.getchannel("A")

    def _grow(a: Image.Image, px: float) -> Image.Image:
        m = a
        for _ in range(max(0, int((px + 3) // 4))):
            m = m.filter(ImageFilter.MaxFilter(9))
        return m.filter(ImageFilter.GaussianBlur(1.2))

    edge_mask = _grow(alpha, grow + edge_w)
    white_mask = _grow(alpha, grow)
    out = Image.new("RGBA", big.size, (0, 0, 0, 0))
    edge = Image.new("RGBA", big.size, _rgba(INK, 255))
    edge.putalpha(edge_mask)
    out.alpha_composite(edge)
    white = Image.new("RGBA", big.size, _rgba("#FFFFFF", 255))
    white.putalpha(white_mask)
    out.alpha_composite(white)
    out.alpha_composite(big)
    return out


def _stickman_sticker_patch(scale: float, pose: str, facing: int, *, grow: float = 11.0, edge_w: float = 6.0) -> Image.Image:
    w, h = int(520 * max(0.9, scale)), int(560 * max(0.9, scale))
    base = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(base)
    draw_stickman(d, cx=w / 2.0, feet_y=h - 30.0, t=0.35, pose=pose, facing=facing, accent=STICKMAN_ACCENT, scale=scale)
    alpha = base.getchannel("A")

    def _grow(a: Image.Image, px: float) -> Image.Image:
        m = a
        for _ in range(max(0, int((px + 3) // 4))):
            m = m.filter(ImageFilter.MaxFilter(9))
        return m.filter(ImageFilter.GaussianBlur(1.0))

    out = Image.new("RGBA", base.size, (0, 0, 0, 0))
    edge = Image.new("RGBA", base.size, _rgba(INK, 255))
    edge.putalpha(_grow(alpha, grow + edge_w))
    out.alpha_composite(edge)
    white = Image.new("RGBA", base.size, _rgba("#FFFFFF", 255))
    white.putalpha(_grow(alpha, grow))
    out.alpha_composite(white)
    out.alpha_composite(base)
    return out


def _cover_sticker(canvas: Image.Image, plan: dict[str, Any], title: str, sub: str, brand: str,
                   fonts: Path, colors: dict[str, str], rng: random.Random) -> None:
    short = plan["layout"] == "short"
    mirror = plan["mirror"]
    _gradient_bg(canvas, "#FFFBF0", colors["pale"], diagonal=False)
    deco = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    dd = ImageDraw.Draw(deco)
    for y in range(14, THUMB_H, 30):
        for x in range(14, THUMB_W, 30):
            dd.ellipse((x - 2, y - 2, x + 2, y + 2), fill=_rgba(INK, 34))
    for _ in range(9):
        _sparkle(dd, rng.uniform(40, THUMB_W - 40), rng.uniform(40, THUMB_H - 40), rng.uniform(8, 18), _rgba(colors["accent"], 150))
    canvas.alpha_composite(deco)

    scene = plan["scene"]
    if scene in ("galaxy", "constellation", "aurora", "wormhole", "meteor"):
        scene = rng.choice(("planets", "saturn", "moon"))
    if short:
        obj_c, obj_r = (620.0, 360.0), 96.0
        st_pos, st_scale = (690.0, 690.0), 0.66
        title_pos, max_w, max_lines, sizes = (640, 102), 346, 2, (50, 44, 39, 34, 30, 27)
        chars = 30
    else:
        obj_c, obj_r = ((400.0 if mirror else 880.0), 330.0), 150.0
        st_pos, st_scale = ((1040.0 if mirror else 230.0), 650.0), 0.92
        title_pos, max_w, max_lines, sizes, chars = ((950 if mirror else 330), 260), 535, 3, (92, 84, 74, 64, 56, 48, 42), 50

    _tape(canvas, obj_c[0] - 70, obj_c[1] - obj_r - 26, 130, 34, -18 + plan["tilt"], colors["playful"])
    obj_patch = _object_sticker_patch(scene, obj_r, rng=rng, colors=colors, planet=plan["planet"])
    _put(canvas, obj_patch, obj_c[0], obj_c[1], 7.0 + plan["tilt"])
    _tape(canvas, obj_c[0] + 74, obj_c[1] - obj_r - 12, 120, 30, 14 - plan["tilt"], "#BFE6FF")

    st_patch = _stickman_sticker_patch(st_scale, plan["pose"] if plan["pose"] in ("wave", "cheer", "point", "jump") else "wave",
                                       -1 if mirror else 1)
    feet_target = 706.0 if short else 704.0
    st_center_y = feet_target - (st_patch.height / 2.0 - 30.0)
    _put(canvas, st_patch, st_pos[0], st_center_y, -5.0 - plan["tilt"])

    if short:
        title = _clean_title(title.rstrip("… "), chars)
    font, lines = _fit(title, fonts, "lato", max_w, max_lines, sizes, chars)
    strips = [colors["playful"], WHITE, colors["playful"]]
    patch = _strip_lines_patch(lines, font, strips=strips, text_fill=INK, border=INK, border_w=4 if short else 5,
                               pad_x=14 if short else 22, pad_y=6 if short else 9, gap=6 if short else 8)
    _put(canvas, patch, title_pos[0], title_pos[1], -2.0 + plan["tilt"] * 0.5)

    brand_patch = _pill_patch(brand, _font(fonts, "lato", 17 if short else 26), fill=INK, fg=WHITE, pad_x=12 if short else 20, pad_y=5 if short else 8)
    if short:
        _put(canvas, brand_patch, 640, 21, 0)
        return
    _brand_at(canvas, brand_patch, "left" if mirror else "right", 44)
    if sub:
        sf = _font(fonts, "lato", 28)
        sub_patch = _pill_patch(sub.upper(), sf, fill=WHITE, fg=INK, pad_x=18, pad_y=8, outline=INK, outline_w=3)
        _brand_at(canvas, sub_patch, "left" if mirror else "right", 96)


def _cover_caption(canvas: Image.Image, plan: dict[str, Any], title: str, sub: str, brand: str,
                   fonts: Path, colors: dict[str, str], rng: random.Random) -> None:
    """Barras de texto arriba y abajo, como un cartel: escena en la franja central."""
    short = plan["layout"] == "short"
    mirror = plan["mirror"]
    _dark_bg(canvas, plan, rng)
    _stars(canvas, rng, 60)
    if short:
        top_y, bot_y = 148.0, 590.0
        obj_x, obj_y, obj_r = 640.0, 285.0, 96.0
        st_x, st_y, st_scale = 545.0, 582.0, 0.62
    else:
        top_y, bot_y = 180.0, 562.0
        obj_x, obj_y, obj_r = (430.0 if mirror else 880.0), 366.0, 142.0
        st_x, st_y, st_scale = (1080.0 if mirror else 210.0), 552.0, 0.82

    ol = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _draw_object(ol, plan["scene"], obj_x, obj_y, obj_r, rng=rng, colors={**colors, "planet_set": plan["planet"]}, mirror=mirror)
    _sparkles(ol, rng, 40, THUMB_W - 40, top_y + 20, bot_y - 20, 10, (WHITE, colors["accent"], "#FFE066"))
    canvas.alpha_composite(ol)
    d = ImageDraw.Draw(canvas)
    draw_stickman(d, cx=st_x, feet_y=st_y, t=0.35, pose=plan["pose"], facing=-1 if mirror else 1, accent=STICKMAN_ACCENT, scale=st_scale)

    d = ImageDraw.Draw(canvas)
    d.rectangle((0, 0, THUMB_W, top_y), fill="#FFFDF5")
    d.rectangle((0, top_y - 6, THUMB_W, top_y), fill=INK)
    d.rectangle((0, bot_y, THUMB_W, THUMB_H), fill=colors["accent"])
    d.rectangle((0, bot_y, THUMB_W, bot_y + 6), fill=INK)

    if short:
        font, lines = _fit(title, fonts, "lato", 352, 2, (46, 41, 37, 33, 30, 27), 46)
        patch = _text_patch(lines, font, fill=INK, vertical=True)
        _put(canvas, patch, 640, (top_y - 6) / 2.0, 0)
        if sub:
            sf = _font(fonts, "lato", 28)
            sp = _pill_patch(sub.upper(), sf, fill=INK, fg=WHITE, pad_x=16, pad_y=7)
            _paste(canvas, sp, 640, (bot_y + THUMB_H) / 2.0)
        else:
            bp = _pill_patch(brand, _font(fonts, "lato", 28), fill=INK, fg=WHITE, pad_x=18, pad_y=8)
            _paste(canvas, bp, 640, (bot_y + THUMB_H) / 2.0)
        return

    font, lines = _fit(title, fonts, "lato", 1140, 2, (66, 58, 52, 46, 40, 35, 30), 62)
    patch = _text_patch(lines, font, fill=INK, shadow=(3, 4), shadow_fill=colors["accent"], vertical=True)
    if len(lines) == 1:
        _put(canvas, patch, 640, (top_y - 6) / 2.0, plan["tilt"] * 0.4)
    else:
        _put(canvas, patch, 640, (top_y - 6) / 2.0, 0)
    btxt = sub.upper() if sub else brand
    sf = _font(fonts, "lato", 40)
    bpatch = _text_patch([btxt], sf, fill=WHITE if sub else INK, shadow=(3, 4), shadow_fill=INK)
    bx = 70 + bpatch.width / 2.0
    if sub:
        _paste(canvas, bpatch, bx, (bot_y + THUMB_H) / 2.0)
        _side_brand(canvas, brand, fonts, 32, side="right", y=(bot_y + THUMB_H) / 2.0, fill=INK, fg=WHITE, pad_x=22, pad_y=9)
    else:
        _paste(canvas, bpatch, 640, (bot_y + THUMB_H) / 2.0)


def _cover_blueprint(canvas: Image.Image, plan: dict[str, Any], title: str, sub: str, brand: str,
                     fonts: Path, colors: dict[str, str], rng: random.Random) -> None:
    """Plano técnico: fondo azul con rejilla, círculos de medición y título blanco fino."""
    short = plan["layout"] == "short"
    mirror = plan["mirror"]
    _gradient_bg(canvas, "#0C2F73", "#051637", diagonal=False)
    grid = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for x in range(0, THUMB_W, 40):
        gd.line((x, 0, x, THUMB_H), fill=_rgba("#8FD4FF", 42), width=1)
    for y in range(0, THUMB_H, 40):
        gd.line((0, y, THUMB_W, y), fill=_rgba("#8FD4FF", 42), width=1)
    canvas.alpha_composite(grid)

    if short:
        obj_x, obj_y, obj_r = 640.0, 366.0, 106.0
        st_x, st_y, st_scale = 640.0, 704.0, 0.76
        tx, ty, max_w, max_lines, sizes = 640.0, 112.0, 344, 2, (58, 52, 46, 41, 36, 32)
    else:
        obj_x = 400.0 if mirror else 880.0
        obj_y, obj_r = 340.0, 190.0
        st_x = 1080.0 if mirror else 205.0
        st_y, st_scale = 702.0, 1.0
        tx = 950.0 if mirror else 330.0
        ty, max_w, max_lines, sizes = 290.0, 520, 3, (80, 72, 64, 56, 48, 42, 36)

    marks = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    md = ImageDraw.Draw(marks)
    for k, rr in ((1.36, obj_r * 1.36), (1.72, obj_r * 1.72)):
        bbox = (obj_x - rr, obj_y - rr, obj_x + rr, obj_y + rr)
        steps = 36
        for s in range(0, steps, 2):
            md.arc(bbox, s * 360 / steps, (s + 1) * 360 / steps, fill=_rgba("#BFE6FF", 190), width=4)
    md.line((obj_x - obj_r * 2.0, obj_y, obj_x + obj_r * 2.0, obj_y), fill=_rgba("#BFE6FF", 120), width=2)
    md.line((obj_x, obj_y - obj_r * 1.95, obj_x, obj_y + obj_r * 1.95), fill=_rgba("#BFE6FF", 120), width=2)
    canvas.alpha_composite(marks)

    ol = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _draw_object(ol, plan["scene"], obj_x, obj_y, obj_r, rng=rng, colors={**colors, "planet_set": plan["planet"]}, mirror=mirror)
    canvas.alpha_composite(ol)

    d = ImageDraw.Draw(canvas)
    draw_stickman(d, cx=st_x, feet_y=st_y, t=0.35, pose=plan["pose"], facing=-1 if mirror else 1, accent=STICKMAN_ACCENT, scale=st_scale)
    d = ImageDraw.Draw(canvas)

    tag_font = _font(fonts, "lato", 22)
    label = "FIG. 01"
    _put(canvas, _pill_patch(label, tag_font, fill="#8FD4FF", fg=INK, pad_x=12, pad_y=5, outline=INK, outline_w=2),
         obj_x - obj_r * 1.25, obj_y - obj_r * 1.5, 0)
    _side_brand(canvas, brand, fonts, 24, side=("left" if mirror else "right"), y=44, fill="#8FD4FF", fg=INK, pad_x=16, pad_y=7)

    font, lines = _fit(title, fonts, "lato", max_w, max_lines, sizes, 46 if short else 62)
    patch = _text_patch(lines, font, fill=WHITE, shadow=(3, 4), shadow_fill="#041233", vertical=True)
    _put(canvas, patch, tx, ty, plan["tilt"] * 0.3)
    if sub and not short:
        sp = _pill_patch(sub.upper(), _font(fonts, "lato", 26), fill=WHITE, fg=INK, pad_x=16, pad_y=7)
        _put(canvas, sp, tx, ty + patch.height / 2.0 + 46, 0)


def _cover_neon(canvas: Image.Image, plan: dict[str, Any], title: str, sub: str, brand: str,
                fonts: Path, colors: dict[str, str], rng: random.Random) -> None:
    short = plan["layout"] == "short"
    mirror = plan["mirror"]
    canvas.alpha_composite(Image.new("RGBA", canvas.size, (3, 4, 16, 255)))
    _glow(canvas, 240, 620, 380, 260, colors["accent"], 70)
    _glow(canvas, 1040, 120, 380, 260, colors["accent2"], 70)
    _stars(canvas, rng, 40)
    # Rejilla de neón tenue al pie.
    grid = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    hz = 520.0 if not short else 500.0
    for i in range(-9, 10):
        gd.line((640 + i * 40, hz, 640 + i * 320, THUMB_H + 60), fill=_rgba(colors["accent2"], 40), width=2)
    for k in range(5):
        yy = hz + 22 * (1.7 ** k)
        if yy < THUMB_H:
            gd.line((0, yy, THUMB_W, yy), fill=_rgba(colors["accent2"], 40), width=2)
    canvas.alpha_composite(grid)

    if short:
        obj_x, obj_y, obj_r = 640.0, 342.0, 112.0
    else:
        obj_x, obj_y, obj_r = ((400.0 if mirror else 880.0), 340.0, 205.0)
    _glow(canvas, obj_x, obj_y, obj_r * 1.9, obj_r * 1.9, colors["accent"], 105)
    rings = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    rd = ImageDraw.Draw(rings)
    for k, rr in ((1.32, obj_r * 1.32), (1.58, obj_r * 1.58)):
        rd.ellipse((obj_x - rr, obj_y - rr, obj_x + rr, obj_y + rr), outline=_rgba(colors["accent2"] if k == 1.32 else colors["accent"], 210), width=max(4, int(obj_r * 0.035)))
        rd.ellipse((obj_x - rr * 0.2, obj_y - rr, obj_x + rr, obj_y + rr * 0.2), outline=_rgba(colors["accent"], 120), width=3)
    rings = rings.filter(ImageFilter.GaussianBlur(2.0))
    canvas.alpha_composite(rings)
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    _draw_object(layer, plan["scene"], obj_x, obj_y, obj_r, rng=rng, colors={**colors, "planet_set": plan["planet"]}, mirror=mirror)
    glow = layer.filter(ImageFilter.GaussianBlur(16))
    canvas.alpha_composite(glow)
    canvas.alpha_composite(layer)

    d = ImageDraw.Draw(canvas)
    if short:
        _glow(canvas, 640, 610, 150, 120, colors["accent"], 95)
        draw_stickman(d, cx=640, feet_y=704, t=0.35, pose=plan["pose"], facing=1, accent=STICKMAN_ACCENT, scale=0.78)
        font, lines = _fit(title, fonts, "lato", 340, 2, (64, 58, 52, 46, 40, 36), 42)
        patch = _neon_patch(lines, font, fill=WHITE, stroke_fill=colors["accent"], stroke_width=5,
                            fill_lines=[WHITE, colors["accent2"]][: len(lines)], glow_color=colors["accent"], glow_radius=9)
        _put(canvas, patch, 640, 104, plan["tilt"] * 0.7)
        _put(canvas, _pill_patch(brand, _font(fonts, "lato", 18), fill=_rgba(INK, 200), fg=colors["accent"], pad_x=12, pad_y=5), 640, 22, 0)
        return

    stick_x = 1060.0 if mirror else 220.0
    _glow(canvas, stick_x, 560, 190, 170, colors["accent"], 95)
    draw_stickman(d, cx=stick_x, feet_y=702, t=0.35, pose=plan["pose"], facing=-1 if mirror else 1, accent=STICKMAN_ACCENT, scale=1.05)
    font, lines = _fit(title, fonts, "lato", 520, 3, (104, 94, 84, 74, 64, 56, 48, 42), 58)
    patch = _neon_patch(lines, font, fill=WHITE, stroke_fill=colors["accent"], stroke_width=6,
                        fill_lines=[WHITE, colors["accent2"], WHITE][: len(lines)], glow_color=colors["accent"], glow_radius=13)
    _put(canvas, patch, 950 if mirror else 330, 262, plan["tilt"] * 0.7)
    brand_p = _neon_patch([brand], _font(fonts, "lato", 27), fill=WHITE, stroke_fill=colors["accent2"], stroke_width=2, glow_color=colors["accent2"], glow_radius=8)
    _brand_at(canvas, brand_p, "right" if mirror else "left", 48)


_COVER_FUNCS = {
    "face": _cover_face,
    "hero": _cover_hero,
    "comic": _cover_comic,
    "pop": _cover_pop,
    "spotlight": _cover_spotlight,
    "zoom": _cover_zoom,
    "split": _cover_split,
    "sticker": _cover_sticker,
    "neon": _cover_neon,
    "caption": _cover_caption,
    "blueprint": _cover_blueprint,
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

    title_raw = str(title or "").strip().upper() or "HISTORIAS INCREÍBLES"
    title_text = _clean_title(title_raw, 46 if str(layout).lower() == "short" else 62)
    key = f"{seed if seed is not None else ''}|{topic_id or ''}|{title_text}"
    plan = _scene_plan(key, layout="short" if str(layout).lower() == "short" else "wide")
    if variant is not None:
        plan["style"] = COVER_STYLES[int(variant) % len(COVER_STYLES)]
    colors = _palette(plan["hue"])
    rng = random.Random(int(hashlib.md5((key + "|cover").encode("utf-8")).hexdigest(), 16))

    canvas = Image.new("RGBA", (THUMB_W, THUMB_H), _rgba(INK, 255))
    sub_text = str(subtitle or "").strip()
    _COVER_FUNCS[plan["style"]](canvas, plan, title_text, sub_text, brand_text, fonts_dir, colors, rng)

    rgb = canvas.convert("RGB")
    tmp = out.with_suffix(out.suffix + ".part")
    for quality in (92, 84, 76, 68):
        rgb.save(tmp, "JPEG", quality=quality, optimize=True, progressive=True)
        if tmp.stat().st_size <= TITLE_MAX_BYTES:
            break
    tmp.replace(out)
    return out


__all__ = [
    "THUMB_W", "THUMB_H", "THUMB_NAME", "COVER_STYLES", "SCENES", "POSES", "PLANET_KINDS",
    "THEME_KEYS", "default_art_path", "make_thumbnail",
]
