"""Nico: el stickman 3D fijo de las historias. Mismo cuerpo negro brillante, misma cabeza blanca y mismos guantes naranjas.

Cada historia puede tener sus propias imágenes de Nico en `assets/stickman/<topic_id>/escena_01.png`,
`escena_02.png`, ... en el mismo orden que las escenas del guion (gancho, ideas, cierre).
Si una historia no tiene imágenes propias, se usa el set genérico de Nico 3D (`assets/stickman/generico/`):
`gancho.png`, `idea_01.png` a `idea_03.png` y `cierre.png`. Así todos los videos muestran a Nico.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

NARRATOR = "Nico"
ART_DIR = "stickman"
CHARACTER_SHEET = "nico_base.png"
SCENE_PREFIX = "escena_"
GENERIC_DIR = "generico"
GENERIC_GANCHO = "gancho.png"
GENERIC_CIERRE = "cierre.png"
GENERIC_IDEAS = ("idea_01.png", "idea_02.png", "idea_03.png")

# Descripción fija del personaje: se usa para generar todas las imágenes con el mismo aspecto.
APPEARANCE = (
    "Nico, stickman 3D: cuerpo delgado de palitos negro mate con brillo suave y extremidades cilíndricas "
    "redondeadas, cabeza grande y redonda de color blanco, ojos grandes y expresivos de dibujo animado con "
    "pupilas negras, cejas y boca pequeñas, guantes y zapatillas naranjas. Estilo de película animada 3D "
    "(iluminación tipo Pixar, sombras suaves), encuadre vertical 9:16."
)


def alex_root(settings: Any) -> Path:
    """Carpeta base del arte de Nico (stickman 3D): assets/stickman."""
    return Path(settings.root) / "assets" / ART_DIR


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


def generic_dir(settings: Any) -> Path:
    """Carpeta del set genérico de Alex (se usa cuando la historia no tiene arte propio)."""
    return alex_root(settings) / GENERIC_DIR


def generic_images(settings: Any, scenes: list[Any]) -> dict[int, Path]:
    """Asigna el set genérico de Alex a cada escena según su tipo (gancho, idea, cierre)."""
    folder = generic_dir(settings)
    images: dict[int, Path] = {}
    idea_number = 0
    for position, scene in enumerate(scenes):
        kind = scene.get("kind") if isinstance(scene, dict) else getattr(scene, "kind", "idea")
        if kind == "hook":
            path = folder / GENERIC_GANCHO
        elif kind == "outro":
            path = folder / GENERIC_CIERRE
        else:
            path = folder / GENERIC_IDEAS[idea_number % len(GENERIC_IDEAS)]
            idea_number += 1
        if not path.is_file():
            return {}
        images[position] = path
    return images


def images_for_scenes(settings: Any, topic_id: str, scenes: list[Any]) -> tuple[dict[int, Path], str]:
    """Imágenes de Nico 3D para todas las escenas: arte propio de la historia o set genérico.

    Devuelve (mapa índice -> ruta, modo), con modo 'historia', 'stickman-generico' o '2d' si no hay arte.
    """
    count = len(scenes)
    specific = scene_images(settings, topic_id, count)
    if specific:
        return specific, "historia"
    generic = generic_images(settings, scenes)
    if generic:
        return generic, "stickman-generico"
    return {}, "2d"


def has_character(settings: Any) -> bool:
    """True si está la hoja del personaje de Alex en assets/alex."""
    return character_sheet(settings).is_file()


__all__ = [
    "NARRATOR", "APPEARANCE", "CHARACTER_SHEET", "GENERIC_DIR", "alex_root", "character_sheet",
    "topic_dir", "scene_file", "scene_images", "generic_dir", "generic_images",
    "images_for_scenes", "has_character",
]
