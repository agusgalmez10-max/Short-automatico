"""Shorts avance (teasers) de los videos largos de Mundo Stickman.

Este módulo es un alias de compatibilidad: la implementación vive en
``shorts.longform``. Se expone aquí para que las pruebas o el código puedan
importar desde ``shorts.teasers`` o ``shorts.short_teasers``.
"""

from .longform import (
    TEASER_CTA,
    TEASER_ON_SCREEN_TEXT,
    TEASER_SCREEN_TEXT,
    TEASER_ENDING_TEXT,
    SHORT_TEASER_CTA,
    SHORT_CTA_TEXT,
    MUST_WATCH_TEXT,
    SHORTS_CTA_TEXT,
    ON_SCREEN_CTA_TEXT,
    build_teaser_script,
    build_teaser_scripts,
)

# Alias de módulo alternativo.
__all__ = [
    "TEASER_CTA",
    "TEASER_ON_SCREEN_TEXT",
    "TEASER_SCREEN_TEXT",
    "TEASER_ENDING_TEXT",
    "SHORT_TEASER_CTA",
    "SHORT_CTA_TEXT",
    "MUST_WATCH_TEXT",
    "SHORTS_CTA_TEXT",
    "ON_SCREEN_CTA_TEXT",
    "build_teaser_script",
    "build_teaser_scripts",
]

# Permitir import shorts.short_teasers también.
import sys as _sys

_sys.modules.setdefault("shorts.short_teasers", _sys.modules[__name__])