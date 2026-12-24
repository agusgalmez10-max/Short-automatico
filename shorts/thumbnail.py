"""Miniatura 1280x720 para los videos largos: stickman 2D, título grande y etiqueta de marca.

El canal usa siempre stickman 2D dibujado por código: la miniatura no usa fotos,
imágenes 3D ni personas. YouTube no permite miniatura personalizada en Shorts;
en los videos largos sí, y una buena miniatura hace que entren más clics.
"""
from __future__ import annotations

import hashlib
import math
import random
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

# Paletas de color para que cada miniatura sea distinta y llamativa.
# (color de marca, color del título, color de la etiqueta inferior, tinte del fondo)
PALETTES = [
    ("#FFD43B", "#FFD43B", "#E63946", (230, 57, 70)),
    ("#00E5FF", "#FFFFFF", "#FF6B35", (0, 180, 220)),
    ("#7CFC00", "#FFFFFF", "#FF1493", (60, 200, 80)),
    ("#FF8C00", "#FFFFFF", "#1E90FF", (255, 140, 0)),
    ("#BA55D3", "#FFFFFF", "#00CED1", (140, 60, 200)),
    ("#FFD700", "#FFFFFF", "#DC143C", (220, 180, 0)),
]


def _palette_for(seed: str) -> tuple[str, str, str, tuple[int, int, int]]:
    """Elige una paleta de forma determinista a partir del texto (título)."""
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


def _scene_plan(key: str, layout: str = "wide") -> dict[str, Any]:
    """Elige de forma determinista una escena distinta para cada miniatura."""
    rng = random.Random(int(hashlib.md5(key.encode("utf-8")).hexdigest(), 16))
    kind = PLANET_KINDS[rng.randrange(len(PLANET_KINDS))]
    if layout == "short":
        # Shorts: todo centrado para que entre en el recorte vertical de 9:16.
        radius = rng.uniform(190.0, 280.0)
        cx = rng.uniform(480.0, 800.0)
        cy = rng.uniform(250.0, 400.0)
        moons = []
        for _ in range(rng.randint(0, 2)):
            ang = rng.uniform(0.0, math.tau)
            dist = radius * rng.uniform(1.1, 1.4)
            mx = min(THUMB_W - 110.0, max(110.0, cx + math.cos(ang) * dist))
            my = min(THUMB_H - 130.0, max(80.0, cy + math.sin(ang) * dist * 0.6))
            moons.append((mx, my, rng.uniform(20.0, 38.0), rng.choice(PLANET_SETS)))
        return {
            "theme_key": THEME_KEYS[rng.randrange(len(THEME_KEYS))],
            "kind": kind,
            "planet": PLANET_SETS[rng.randrange(len(PLANET_SETS))],
            "cx": cx,
            "cy": cy,
            "radius": radius,
            "ring_tilt": rng.uniform(0.22, 0.5),
            "tilt": rng.uniform(0.0, math.tau),
            "pose": POSES[rng.randrange(len(POSES))],
            "facing": 1 if rng.random() < 0.5 else -1,
            "stickman_scale": rng.uniform(1.2, 1.45),
            "stickman_cx": 640.0 + rng.uniform(-35.0, 35.0),
            "moons": moons,
            "ground": rng.random() < 0.55,
            "ground_cx": rng.uniform(520.0, 760.0),
            "ground_radius": rng.uniform(560.0, 760.0),
        }
    radius = rng.uniform(105.0, 190.0)
    # El planeta grande vive en la mitad derecha para no tapar el título.
    cx = rng.uniform(720.0 + radius, THUMB_W - radius * 0.35)
    cy = rng.uniform(110.0 + radius * 0.35, 350.0)
    moons = []
    for _ in range(rng.randint(0, 2)):
        ang = rng.uniform(-0.9, 0.9)
        dist = radius * rng.uniform(1.55, 2.25)
        mx = min(THUMB_W - 40.0, max(740.0, cx + math.cos(ang) * dist))
        my = min(THUMB_H - 120.0, max(50.0, cy - abs(math.sin(ang)) * dist * 0.6))
        moons.append((mx, my, rng.uniform(16.0, 34.0), rng.choice(PLANET_SETS)))
    return {
        "theme_key": THEME_KEYS[rng.randrange(len(THEME_KEYS))],
        "kind": kind,
        "planet": PLANET_SETS[rng.randrange(len(PLANET_SETS))],
        "cx": cx,
        "cy": cy,
        "radius": radius,
        "ring_tilt": rng.uniform(0.22, 0.5),
        "tilt": rng.uniform(0.0, math.tau),
        "pose": POSES[rng.randrange(len(POSES))],
        "facing": 1 if rng.random() < 0.35 else -1,
        "stickman_scale": rng.uniform(1.85, 2.2),
        "stickman_cx": rng.uniform(THUMB_W - 250.0, THUMB_W - 165.0),
        "moons": moons,
        "ground": rng.random() < 0.55,
        "ground_cx": rng.uniform(520.0, 780.0),
        "ground_radius": rng.uniform(640.0, 860.0),
    }


def _rgba(color: Any, alpha: int) -> tuple[int, int, int, int]:
    from .art import rgb
    r, g, b = rgb(color)
    return (r, g, b, alpha)


def _sparkle(d: ImageDraw.ImageDraw, x: float, y: float, r: float, fill: Any) -> None:
    """Destello de 4 puntas para darle onda a la miniatura."""
    k = r * 0.22
    d.polygon(
        (
            (x, y - r), (x + k, y - k), (x + r, y), (x + k, y + k),
            (x, y + r), (x - k, y + k), (x - r, y), (x - k, y - k),
        ),
        fill=fill,
    )


def _draw_effects(canvas: Image.Image, plan: dict[str, Any], key: str) -> None:
    """Resplandor, rayos de accion, estrellas fugaces y destellos: le dan onda a cada miniatura."""
    cx, cy, r = plan["cx"], plan["cy"], plan["radius"]
    base, light, _dark = plan["planet"]
    fx = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)

    # Halo de luz detras del planeta.
    halo = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo)
    hd.ellipse((cx - r * 1.75, cy - r * 1.75, cx + r * 1.75, cy + r * 1.75), fill=_rgba(base, 150))
    halo = halo.filter(ImageFilter.GaussianBlur(max(24.0, r * 0.42)))
    canvas.alpha_composite(halo)

    # Rayos de accion (como estallido de historieta) alrededor del planeta.
    rays = 18
    phase = float(plan["tilt"])
    for i in range(rays):
        ang = phase + i * math.tau / rays
        wide = 0.055
        inner = r * 1.12
        outer = r * (1.95 if i % 2 == 0 else 1.55)
        p1 = (cx + math.cos(ang - wide) * inner, cy + math.sin(ang - wide) * inner)
        p2 = (cx + math.cos(ang + wide) * inner, cy + math.sin(ang + wide) * inner)
        tip = (cx + math.cos(ang) * outer, cy + math.sin(ang) * outer)
        fd.polygon((p1, tip, p2), fill=_rgba(light, 85))

    rng = random.Random(int(hashlib.md5((key + "|fx").encode("utf-8")).hexdigest(), 16))
    # Estrellas fugaces en diagonal.
    for _ in range(rng.randint(2, 4)):
        if plan.get("layout") == "short":
            sx, sy = rng.uniform(120.0, 1080.0), rng.uniform(60.0, 520.0)
        else:
            sx, sy = rng.uniform(720.0, 1220.0), rng.uniform(40.0, 560.0)
        angle = math.radians(rng.uniform(200.0, 235.0))
        length = rng.uniform(70.0, 150.0)
        ex, ey = sx + math.cos(angle) * length, sy + math.sin(angle) * length
        for width, alpha in ((7, 45), (4, 110), (2, 235)):
            fd.line((sx, sy, ex, ey), fill=_rgba("#FFFFFF", alpha), width=width)
        _sparkle(fd, sx, sy, rng.uniform(7.0, 12.0), _rgba("#FFFFFF", 245))

    # Destellos chicos repartidos por la escena.
    zones = [(740.0, THUMB_W - 30.0, 30.0, THUMB_H - 40.0)] if plan.get("layout") != "short" else [
        (90.0, THUMB_W - 90.0, 40.0, THUMB_H - 40.0),
    ]
    for x0, x1, y0, y1 in zones:
        for _ in range(rng.randint(9, 14)):
            _sparkle(
                fd, rng.uniform(x0, x1), rng.uniform(y0, y1), rng.uniform(5.0, 15.0),
                _rgba(rng.choice(("#FFFFFF", "#FFE066", light)), rng.randint(170, 250)),
            )
    canvas.alpha_composite(fx)


def _top_gradient(width: int, height: int, strength: float = 0.78) -> Image.Image:
    """Máscara alfa oscura arriba (para el título de los Shorts) y suave abajo."""
    ys = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    top = np.clip(1.0 - ys / 0.46, 0.0, 1.0) ** 1.4
    bottom = np.clip((ys - 0.72) / 0.28, 0.0, 1.0) ** 1.2
    alpha = np.clip(top * 0.92 + bottom * strength, 0.0, 1.0) * 232.0
    mask = np.repeat(alpha, width, axis=1)
    return Image.fromarray(mask.astype(np.uint8), "L")


def _draw_scene(d: ImageDraw.ImageDraw, plan: dict[str, Any], theme: dict[str, str]) -> None:
    """Dibuja el planeta protagonista, lunas y el horizonte: cada miniatura queda distinta."""
    cx, cy, r = plan["cx"], plan["cy"], plan["radius"]
    base, light, dark = plan["planet"]
    kind = plan["kind"]

    if plan["ground"]:
        draw_ground_arc(
            d, plan["ground_cx"], THUMB_H + 420.0, plan["ground_radius"], THUMB_H - 150.0,
            theme["ground"], theme["ground_rim"], rim_width=9, height=THUMB_H + 400,
        )

    if kind == "blackhole":
        for scale, color, width in ((1.62, "#FFB347", 18), (1.34, "#FF6B35", 12), (1.12, "#FFD43B", 7)):
            rx, ry = r * scale, r * scale * 0.55
            d.arc((cx - rx, cy - ry, cx + rx, cy + ry), 0, 360, fill=color, width=width)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#04040E")
        d.ellipse((cx - r * 0.88, cy - r * 0.88, cx + r * 0.88, cy + r * 0.88), outline="#3A1A6B", width=10)
    elif kind == "sun":
        for i in range(20):
            ang = i * math.tau / 20 + plan["tilt"]
            spread = 0.09
            far = r * (1.42 if i % 2 == 0 else 1.24)
            p1 = (cx + math.cos(ang - spread) * r, cy + math.sin(ang - spread) * r)
            p2 = (cx + math.cos(ang + spread) * r, cy + math.sin(ang + spread) * r)
            tip = (cx + math.cos(ang) * far, cy + math.sin(ang) * far)
            d.polygon((p1, tip, p2), fill=light)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=base)
        d.ellipse((cx - r * 0.72, cy - r * 0.72, cx + r * 0.72, cy + r * 0.72), fill=light)
        d.ellipse((cx - r * 0.42, cy - r * 0.42, cx + r * 0.42, cy + r * 0.42), fill="#FFFFFF")
    elif kind == "comet":
        # Núcleo brillante abajo a la derecha y cola larga hacia arriba.
        head = (cx, cy)
        tail_end = (min(THUMB_W - 20.0, cx + r * 2.1), max(20.0, cy - r * 3.0))
        dx, dy = tail_end[0] - head[0], tail_end[1] - head[1]
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length, dx / length
        for width, color in ((r * 0.55, mix(base, "#FFFFFF", 0.25)), (r * 0.28, light), (r * 0.12, "#FFFFFF")):
            d.polygon(
                (
                    (head[0] + nx * r * 0.5, head[1] + ny * r * 0.5),
                    (tail_end[0] + nx * width, tail_end[1] + ny * width),
                    (tail_end[0] - nx * width, tail_end[1] - ny * width),
                    (head[0] - nx * r * 0.5, head[1] - ny * r * 0.5),
                ),
                fill=color,
            )
        d.ellipse((cx - r * 0.62, cy - r * 0.62, cx + r * 0.62, cy + r * 0.62), fill=base)
        d.ellipse((cx - r * 0.34, cy - r * 0.34, cx + r * 0.34, cy + r * 0.34), fill=light)
    else:
        draw_planet(
            d, cx, cy, r, base, light, dark,
            ring=light if kind == "ringed" else None,
            ring_light="#FFFFFF" if kind == "ringed" else None,
            ring_tilt=plan["ring_tilt"],
            bands=kind == "bands",
            earth=kind == "earth",
        )
        if kind == "moon":
            crng = random.Random(int(plan["tilt"] * 1000))
            for _ in range(6):
                ang = crng.uniform(0.0, math.tau)
                dist = r * crng.uniform(0.15, 0.72)
                cr = r * crng.uniform(0.08, 0.19)
                px, py = cx + math.cos(ang) * dist, cy + math.sin(ang) * dist
                d.ellipse((px - cr, py - cr * 0.8, px + cr, py + cr * 0.8), fill=mix(base, dark, 0.35))

    for mx, my, mr, (mb, ml, md) in plan["moons"]:
        d.ellipse((mx - mr, my - mr, mx + mr, my + mr), fill=mb)
        d.arc((mx - mr * 0.95, my - mr * 0.95, mx + mr * 0.95, my + mr * 0.95), 15, 130, fill=md, width=max(3, int(mr * 0.18)))
        d.arc((mx - mr * 0.72, my - mr * 0.72, mx + mr * 0.72, my + mr * 0.72), 200, 260, fill=ml, width=max(2, int(mr * 0.1)))


def _left_gradient(width: int, height: int) -> Image.Image:
    """Máscara alfa: opaca a la izquierda (detrás del texto) y transparente hacia la derecha."""
    xs = np.linspace(0.0, 1.0, width, dtype=np.float32)
    ramp = np.clip((xs - 0.42) / 0.24, 0.0, 1.0)
    alpha = (1.0 - ramp * ramp * (3.0 - 2.0 * ramp)) * 232.0
    mask = np.repeat(alpha[None, :], height, axis=0)
    return Image.fromarray(np.clip(mask, 0, 255).astype(np.uint8), "L")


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
    if variant is None:
        palette_seed = f"{seed if seed is not None else ''}|{topic_id or ''}|{title_text}"
        brand_fill, title_fill, subtitle_fill, tint = _palette_for(palette_seed)
    else:
        brand_fill, title_fill, subtitle_fill, tint = PALETTES[variant % len(PALETTES)]

    # Fondo espacial y stickman 2D dibujados por código (sin imágenes ni personas).
    # Cada miniatura usa tema, planeta, pose y horizonte propios para ser original.
    short_layout = str(layout).lower() == "short"
    key = f"{seed if seed is not None else ''}|{topic_id or ''}|{title_text}"
    rng = _seed_int(key)
    plan = _scene_plan(key, layout="short" if short_layout else "wide")
    plan["layout"] = "short" if short_layout else "wide"
    theme = THEMES[plan["theme_key"]]
    canvas = _cover(make_background(theme, rng % 9973), THUMB_W, THUMB_H).convert("RGBA")
    d = ImageDraw.Draw(canvas)
    draw_twinkle_stars(d, make_twinkle_stars(rng % 9973, 46), 0.6, theme)

    # Tinte de color por paleta: hace cada miniatura más distinta y atractiva.
    tint_layer = Image.new("RGBA", (THUMB_W, THUMB_H), (*tint, 58))
    canvas.alpha_composite(tint_layer)

    # Efectos con onda (halo, rayos, estrellas fugaces y destellos).
    _draw_effects(canvas, plan, key)

    # Escena única (planeta, lunas, horizonte) detrás del stickman.
    _draw_scene(ImageDraw.Draw(canvas), plan, theme)

    if short_layout:
        shade = Image.new("RGBA", (THUMB_W, THUMB_H), (4, 8, 24, 255))
        shade.putalpha(_top_gradient(THUMB_W, THUMB_H))
        canvas.alpha_composite(shade)
        feet_y = THUMB_H + 70
    else:
        # Oscurece la mitad izquierda para que el texto se lea sí o sí.
        shade = Image.new("RGBA", (THUMB_W, THUMB_H), (4, 8, 24, 255))
        shade.putalpha(_left_gradient(THUMB_W, THUMB_H))
        canvas.alpha_composite(shade)
        feet_y = THUMB_H + 26

    d = ImageDraw.Draw(canvas)
    draw_stickman(
        d, cx=plan["stickman_cx"], feet_y=feet_y, t=0.35, pose=plan["pose"],
        facing=plan["facing"], accent=STICKMAN_ACCENT, scale=plan["stickman_scale"],
    )

    d = ImageDraw.Draw(canvas)
    if short_layout:
        brand_font = load_font(str(fonts_dir / "Lato-Black.ttf"), 28)
        brand_w = d.textlength(brand_text, font=brand_font) + 2 * 22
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
        brand_font = load_font(str(fonts_dir / "Lato-Black.ttf"), 34)
        brand_w = d.textlength(brand_text, font=brand_font) + 2 * 26
        draw_pill(d, LEFT_X + brand_w / 2, 70, brand_text, brand_font, fill=brand_fill, fg=INK, pad_x=26, pad_y=12)

        # Máximo 3 renglones para que nunca se pise con la etiqueta roja de abajo.
        title_font, lines = fit_lines(
            title_text, fonts_dir / "Bangers-Regular.ttf", max_width=650, max_lines=3,
            sizes=[150, 136, 124, 112, 102, 92, 84, 76, 68, 60, 52], max_chars=52,
        )
        line_height = title_font.size * 1.0
        block_h = line_height * len(lines)
        top = 132 + max(0.0, (390 - block_h) / 2.0)
        end_y = draw_text_lines(
            d, lines, title_font, cx=LEFT_X, top=top, line_height=line_height, fill=title_fill,
            stroke_width=max(8, title_font.size // 11), shadow=(6, 9), align="left",
        )

        sub_text = str(subtitle or "").strip().upper()
        if sub_text:
            sub_font = load_font(str(fonts_dir / "Lato-Black.ttf"), 40)
            max_sub_w = 650
            if d.textlength(sub_text, font=sub_font) > max_sub_w:
                sub_font = load_font(str(fonts_dir / "Lato-Black.ttf"), 32)
            sub_w = min(max_sub_w, d.textlength(sub_text, font=sub_font)) + 2 * 28
            cy = min(THUMB_H - 54, end_y + 40)
            draw_pill(
                d, LEFT_X + sub_w / 2, cy, sub_text, sub_font, fill=subtitle_fill, fg=WHITE,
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


__all__ = ["THUMB_W", "THUMB_H", "THUMB_NAME", "default_art_path", "make_thumbnail"]
