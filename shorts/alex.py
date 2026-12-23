"""Nico: el protagonista 3D de las historias, estilo película animada (como «La Historia de Él»).

Nico es un joven 3D con cara, pelo y ropa (no es un stickman). Cada historia puede tener su propio
arte en `assets/nico/<topic_id>/`:
  - `escena_01.mp4` ... `escena_05.mp4`: clips animados 3D (video IA, PixVerse) con movimiento real.
  - `escena_01.png` ... `escena_05.png`: imagen 3D de partida de cada escena (de ahí sale el clip).
Si a una historia le falta algo, se completa con el set genérico de Nico (`assets/nico/generico/`):
`gancho`, `idea_01`, `idea_02`, `idea_03` y `cierre` (mismo nombre en .mp4 y .png).

Prioridad por escena: clip propio > clip genérico > imagen propia > imagen genérica.
Los clips animados siempre ganan a las imágenes fijas.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

NARRATOR = "Stickman"
ART_DIR = "stickman"
CHARACTER_SHEET = "nico_base.png"
SCENE_PREFIX = "escena_"
GENERIC_DIR = "generico"
GENERIC_GANCHO = "gancho"
GENERIC_CIERRE = "cierre"
GENERIC_IDEAS = ("idea_01", "idea_02", "idea_03", "idea_04", "idea_05", "idea_06")
CLIP_SUFFIX = ".mp4"
IMAGE_SUFFIX = ".png"

MODE_VIDEO_TOPIC = "video-historia"
MODE_VIDEO_GENERIC = "video-generico"
MODE_IMAGE_TOPIC = "imagenes-historia"
MODE_IMAGE_GENERIC = "imagenes-generico"
MODE_NONE = "2d"

# Descripción fija del personaje: se usa para generar todas las imágenes con el mismo aspecto.
APPEARANCE = (
    "Nico, stickman 3D en estilo de película animada: figura humana simplificada con cabeza redonda, "
    "ojos grandes y expresivos, cuerpo alargado y extremidades delgadas, sudadera amarilla, jeans oscuros. "
    "Personaje 3D con volumen, iluminación y sombras suaves, encuadre vertical 9:16."
)


def alex_root(settings: Any) -> Path:
    """Carpeta base del arte de Nico (personaje 3D): assets/nico."""
    return Path(settings.root) / "assets" / ART_DIR


def character_sheet(settings: Any) -> Path:
    """Imagen de referencia del personaje (misma cara y misma ropa siempre)."""
    return alex_root(settings) / CHARACTER_SHEET


def topic_dir(settings: Any, topic_id: str) -> Path:
    """Carpeta de arte de una historia del banco."""
    return alex_root(settings) / str(topic_id).strip()


def scene_stem(index: int) -> str:
    """Nombre base de una escena (index empieza en 0)."""
    return f"{SCENE_PREFIX}{index + 1:02d}"


def scene_file(index: int) -> str:
    """Nombre de archivo de la imagen de una escena."""
    return scene_stem(index) + IMAGE_SUFFIX


def scene_clip(index: int) -> str:
    """Nombre de archivo del clip animado de una escena."""
    return scene_stem(index) + CLIP_SUFFIX


def _existing(folder: Path, names: list[str]) -> dict[int, Path]:
    """Devuelve {índice: ruta} con los archivos que existan (puede faltar alguno)."""
    result: dict[int, Path] = {}
    for index, name in enumerate(names):
        path = folder / name
        if path.is_file():
            result[index] = path
    return result


def scene_images(settings: Any, topic_id: str, count: int) -> dict[int, Path]:
    """Imágenes propias de la historia que existan (las escenas faltantes se completan con el set genérico)."""
    if not topic_id or count <= 0:
        return {}
    return _existing(topic_dir(settings, topic_id), [scene_file(i) for i in range(count)])


def scene_clips(settings: Any, topic_id: str, count: int) -> dict[int, Path]:
    """Clips animados propios de la historia que existan (los faltantes se completan con el set genérico)."""
    if not topic_id or count <= 0:
        return {}
    return _existing(topic_dir(settings, topic_id), [scene_clip(i) for i in range(count)])


def generic_dir(settings: Any) -> Path:
    """Carpeta del set genérico de Nico (se usa cuando a la historia le falta arte)."""
    return alex_root(settings) / GENERIC_DIR


def _available_ideas(settings: Any) -> list[str]:
    """Idea genéricas que realmente tienen imagen PNG en assets/nico/generico."""
    folder = generic_dir(settings)
    return [name for name in GENERIC_IDEAS if (folder / (name + IMAGE_SUFFIX)).is_file()]


def _generic_names(scenes: list[Any], seed: Any = None, available_ideas: list[str] | None = None) -> list[str]:
    """Nombres genéricos para cada escena. Si se pasa seed, rota las ideas para
    que distintas historias no usen la misma secuencia de imágenes.

    Solo usa ideas cuya imagen exista; si faltan algunas, rota entre las disponibles."""
    ideas = available_ideas if available_ideas is not None else list(GENERIC_IDEAS)
    if not ideas:
        ideas = list(GENERIC_IDEAS)
    import hashlib
    offset = 0
    if seed is not None and ideas:
        offset = int(hashlib.md5(str(seed).encode("utf-8")).hexdigest(), 16) % len(ideas)
    names: list[str] = []
    idea_number = 0
    for scene in scenes:
        kind = scene.get("kind") if isinstance(scene, dict) else getattr(scene, "kind", "idea")
        if kind == "hook":
            names.append(GENERIC_GANCHO)
        elif kind == "outro":
            names.append(GENERIC_CIERRE)
        else:
            names.append(ideas[(idea_number + offset) % len(ideas)])
            idea_number += 1
    return names


def generic_images(settings: Any, scenes: list[Any], seed: Any = None) -> dict[int, Path]:
    """Set genérico de imágenes 3D de Nico para cada escena (gancho, idea, cierre).

    Si se pasa seed, rota las ideas para que distintas historias no repitan la
    misma secuencia de imágenes. Solo usa ideas cuya imagen exista."""
    folder = generic_dir(settings)
    available = _available_ideas(settings)
    images: dict[int, Path] = {}
    for position, name in enumerate(_generic_names(scenes, seed=seed, available_ideas=available)):
        path = folder / (name + IMAGE_SUFFIX)
        if not path.is_file():
            return {}
        images[position] = path
    return images


def generic_clips(settings: Any, scenes: list[Any], seed: Any = None) -> dict[int, Path]:
    """Set genérico de clips animados 3D de Nico para cada escena."""
    folder = generic_dir(settings)
    available = _available_ideas(settings)
    clips: dict[int, Path] = {}
    for position, name in enumerate(_generic_names(scenes, seed=seed, available_ideas=available)):
        path = folder / (name + CLIP_SUFFIX)
        if not path.is_file():
            return {}
        clips[position] = path
    return clips


def _pick(specific: dict[int, Path], generic: dict[int, Path], count: int) -> dict[int, Path] | None:
    """Completa las escenas faltantes con el set genérico. Devuelve None si queda alguna sin arte."""
    chosen: dict[int, Path] = {}
    for index in range(count):
        path = specific.get(index) or generic.get(index)
        if path is None:
            return None
        chosen[index] = path
    return chosen


def art_for_scenes(settings: Any, topic_id: str, scenes: list[Any]) -> tuple[dict[int, Path], str]:
    """Arte de Nico para todas las escenas de una historia.

    Devuelve (mapa índice -> ruta, modo). El modo indica la mejor calidad disponible:
    'video-historia', 'video-generico', 'imagenes-historia', 'imagenes-generico' o '2d'.
    """
    count = len(scenes)
    own_clips = scene_clips(settings, topic_id, count)
    gen_clips = generic_clips(settings, scenes)
    clips = _pick(own_clips, gen_clips, count)
    if clips:
        return clips, MODE_VIDEO_TOPIC if own_clips else MODE_VIDEO_GENERIC
    own_images = scene_images(settings, topic_id, count)
    gen_images = generic_images(settings, scenes, seed=topic_id)
    # Si hay clips pero falta alguno, la imagen propia de esa escena tiene prioridad sobre la genérica.
    images = _pick(own_images, gen_images, count)
    if images:
        return images, MODE_IMAGE_TOPIC if own_images else MODE_IMAGE_GENERIC
    return {}, MODE_NONE


def images_for_scenes(settings: Any, topic_id: str, scenes: list[Any]) -> tuple[dict[int, Path], str]:
    """Compatibilidad: igual que art_for_scenes (incluye clips animados si existen)."""
    return art_for_scenes(settings, topic_id, scenes)


def has_character(settings: Any) -> bool:
    """True si está la hoja del personaje de Nico en assets/nico."""
    return character_sheet(settings).is_file()


__all__ = [
    "NARRATOR", "APPEARANCE", "CHARACTER_SHEET", "GENERIC_DIR", "CLIP_SUFFIX", "IMAGE_SUFFIX",
    "MODE_VIDEO_TOPIC", "MODE_VIDEO_GENERIC", "MODE_IMAGE_TOPIC", "MODE_IMAGE_GENERIC", "MODE_NONE",
    "alex_root", "character_sheet", "topic_dir", "scene_stem", "scene_file", "scene_clip",
    "scene_images", "scene_clips", "generic_dir", "generic_images", "generic_clips",
    "art_for_scenes", "images_for_scenes", "has_character",
]
