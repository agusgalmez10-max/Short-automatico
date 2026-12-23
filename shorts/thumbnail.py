"""Miniatura 1280x720 para los videos largos: stickman 2D, título grande y etiqueta de marca.

El canal usa siempre stickman 2D dibujado por código: la miniatura no usa fotos,
imágenes 3D ni personas. YouTube no permite miniatura personalizada en Shorts;
en los videos largos sí, y una buena miniatura hace que entren más clics.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from .art import (
    INK, THEMES, WHITE, draw_pill, draw_stickman, draw_text_lines, draw_twinkle_stars,
    fit_lines, load_font, make_background, make_twinkle_stars,
)

THUMB_W = 1280
THUMB_H = 720
THUMB_NAME = "thumbnail.jpg"
TITLE_MAX_BYTES = 2_000_000

LEFT_X = 54
STICKMAN_ACCENT = "#FF8A1E"
POSES = ("wave", "point", "cheer", "jump")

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
    key = f"{seed if seed is not None else ''}|{topic_id or ''}|{title_text}"
    rng = _seed_int(key)
    theme = THEMES["cosmos"]
    canvas = _cover(make_background(theme, rng % 9973), THUMB_W, THUMB_H).convert("RGBA")
    d = ImageDraw.Draw(canvas)
    draw_twinkle_stars(d, make_twinkle_stars(rng % 9973, 46), 0.6, theme)
    pose = POSES[rng % len(POSES)]
    draw_stickman(
        d, cx=THUMB_W - 210, feet_y=THUMB_H + 26, t=0.35, pose=pose, facing=-1,
        accent=STICKMAN_ACCENT, scale=2.05,
    )

    # Tinte de color por paleta: hace cada miniatura más distinta y atractiva.
    tint_layer = Image.new("RGBA", (THUMB_W, THUMB_H), (*tint, 58))
    canvas.alpha_composite(tint_layer)

    # Oscurece la mitad izquierda para que el texto se lea sí o sí.
    shade = Image.new("RGBA", (THUMB_W, THUMB_H), (4, 8, 24, 255))
    shade.putalpha(_left_gradient(THUMB_W, THUMB_H))
    canvas.alpha_composite(shade)

    d = ImageDraw.Draw(canvas)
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
