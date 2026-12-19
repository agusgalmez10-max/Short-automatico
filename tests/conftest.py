"""Configuración común de pytest."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shorts.config import Settings  # noqa: E402


@pytest.fixture
def root() -> Path:
    return ROOT


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Ajustes aislados: estado, salida y logs van a tmp_path; el resto, al proyecto."""
    return Settings(
        root=ROOT,
        output_dir=tmp_path / "output",
        state_dir=tmp_path / "state",
        logs_dir=tmp_path / "logs",
        fonts_dir=ROOT / "assets" / "fonts",
        topics_path=ROOT / "shorts" / "data" / "topics.json",
        templates_path=ROOT / "shorts" / "data" / "templates.json",
        retry_delay=0.0,
    )
