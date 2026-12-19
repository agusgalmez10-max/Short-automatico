"""Alex: el chico fijo de las historias. Misma cara, mismo pelo morocho con rulos, mismo cuerpo y misma voz.

Cada historia puede tener sus propias imágenes de Alex en `assets/alex/<topic_id>/escena_01.png`,
`escena_02.png`, ... en el mismo orden que las escenas del guion (gancho, ideas, cierre).
Si faltan, el render usa las ilustraciones 2D de siempre.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

NARRATOR = "Alex"
CHARACTER_SHEET = "alex_base.png"
SCENE_PREFIX = "escena_"

# Descripción fija del personaje: se usa para generar todas las imágenes con el mismo aspecto.
APPEARANCE = (
    "Alex, chico latino de 17 años, pelo morocho (marrón oscuro) con rulos cerrados arriba y los costados "
    "más cortos, ojos marrones grandes y expresivos, cejas gruesas, piel trigueña clara, remera blanca lisa, "
    "cuerpo delgado y juvenil. Estilo de película animada 3D (CGI tipo Pixar), encuadre vertical 9:16."
)


def alex_root(settings: Any) -> Path:
    """Carpeta base del arte de Alex: assets/alex."""
    return Path(settings.root) / "assets" / "alex"


def character_sheet(settings: Any) -> Path:
    """Imagen de referencia del personaje (misma cara y mismo cuerpo siempre)."""
    return alex_root(settings) / CHARACTER_SHEET


def topic_dir(settings: Any, topic_id: str) -> Path:
    """Carpeta de imágenes de Alex para una historia del banco."""
    return alex_root(settings) / str(topic_id).strip()


def scene_file(index: int) -> str:
    """Nombre de archivo de una escena (index empieza en 0)."""
    return f"{SCENE_PREFIX}{index + 1:02d}.png"


def scene_images(settings: Any, topic_id: str, count: int) -> dict[int, Path]:
    """Devuelve {índice de escena: ruta} si existe la imagen de Alex para todas las escenas; si no, {}."""
    if not topic_id or count <= 0:
        return {}
    folder = topic_dir(settings, topic_id)
    images: dict[int, Path] = {}
    for index in range(count):
        path = folder / scene_file(index)
        if not path.is_file():
            return {}
        images[index] = path
    return images


def has_character(settings: Any) -> bool:
    """True si está la hoja del personaje de Alex en assets/alex."""
    return character_sheet(settings).is_file()


__all__ = [
    "NARRATOR", "APPEARANCE", "CHARACTER_SHEET", "alex_root", "character_sheet",
    "topic_dir", "scene_file", "scene_images", "has_character",
]
