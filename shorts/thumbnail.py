"""Miniatura 1280x720 para los videos largos: Nico en 3D, título grande y etiqueta de marca.

YouTube no permite miniatura personalizada en Shorts; en los videos largos sí, y una buena
miniatura con la cara de Nico y el título en grande hace que entren más clics.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import hashlib
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from . import alex
from .art import INK, WHITE, draw_pill, draw_text_lines, fit_lines, load_font

THUMB_W = 1280
THUMB_H = 720
THUMB_NAME = "thumbnail.jpg"
TITLE_MAX_BYTES = 2_000_000

LEFT_X = 54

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
    import hashlib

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


def _person(img: Image.Image, target_h: int) -> Image.Image:
    """Recorta a Nico desde la cabeza hasta la cintura y lo escala a target_h de alto."""
    w, h = img.size
    crop = img.crop((0, 0, w, max(1, int(round(h * 0.76)))))
    new_w = max(1, int(round(crop.width * target_h / crop.height)))
    return crop.resize((new_w, int(target_h)), Image.Resampling.LANCZOS)


def default_art_path(settings: Any) -> Path | None:
    """Imagen 3D de Nico para la miniatura: el gancho del set genérico o, si falta, el personaje base."""
    folder = alex.generic_dir(settings)
    for name in (alex.GENERIC_GANCHO, alex.GENERIC_CIERRE):
        candidate = folder / (name + alex.IMAGE_SUFFIX)
        if candidate.is_file():
            return candidate
    sheet = alex.character_sheet(settings)
    return sheet if sheet.is_file() else None


def _thumbnail_art_pool(settings: Any, topic_id: str | None = None) -> list[Path]:
    """Imágenes 3D candidatas para la miniatura (solo imágenes, nunca clips de video).

    Prioriza las imágenes propias de la historia; si no hay, usa el set genérico
    completo (gancho, ideas, cierre) y la hoja del personaje. Solo archivos .png.
    """
    pool: list[Path] = []
    if topic_id:
        folder = alex.topic_dir(settings, topic_id)
        if folder.is_dir():
            pool.extend(sorted(folder.glob("*.png")))
    if not pool:
        folder = alex.generic_dir(settings)
        if folder.is_dir():
            pool.extend(sorted(folder.glob("*.png")))
        sheet = alex.character_sheet(settings)
        if sheet.is_file() and sheet not in pool:
            pool.append(sheet)
    # Deduplicar conservando el orden.
    unique: list[Path] = []
    seen: set[str] = set()
    for path in pool:
        key = str(path.resolve()) if path.exists() else str(path)
        if key in seen:
            continue
        seen.add(key)
        unique.append(path)
    return unique


def _pick_thumbnail_art(settings: Any, seed: Any = None, topic_id: str | None = None) -> Path | None:
    """Elige una imagen 3D distinta por video a partir de la semilla (nunca un frame de clip)."""
    pool = _thumbnail_art_pool(settings, topic_id)
    if not pool:
        return None
    key = str(seed if seed is not None else (topic_id or ""))
    if not key.strip():
        key = "Mundo Stickman"
    idx = int(hashlib.md5(key.encode("utf-8")).hexdigest(), 16) % len(pool)
    candidate = pool[idx]
    return candidate if candidate.is_file() else None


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
    """Crea la miniatura 1280x720 (JPG) y la guarda en out_path. Devuelve la ruta."""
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

    if art_path is not None:
        source = Path(art_path)
    elif seed is not None or topic_id is not None:
        source = _pick_thumbnail_art(settings, seed=seed, topic_id=topic_id)
        if source is None or not source.is_file():
            source = default_art_path(settings)
    else:
        source = default_art_path(settings)
    if source is not None and not source.is_file():
        source = None

    if source is not None:
        with Image.open(source) as raw:
            art = raw.convert("RGB")
        bg = _cover(art, THUMB_W, THUMB_H).filter(ImageFilter.GaussianBlur(24))
        bg = ImageEnhance.Brightness(bg).enhance(0.52)
        bg = ImageEnhance.Color(bg).enhance(1.15)
        canvas = bg.convert("RGBA")
        person = _person(art, THUMB_H + 40).convert("RGBA")
        px = THUMB_W - person.width - 6
        py = -14
        # Sombra suave detrás de Nico para separarlo del fondo.
        shadow = Image.new("RGBA", (THUMB_W, THUMB_H), (0, 0, 0, 0))
        shadow.paste(Image.new("RGBA", person.size, (0, 0, 0, 190)), (max(0, px - 12), py + 10))
        canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(20)))
        canvas.alpha_composite(person, (max(0, px), py))
    else:
        canvas = Image.new("RGBA", (THUMB_W, THUMB_H), (10, 14, 40, 255))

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
