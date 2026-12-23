"""Configuración central. Lee variables de entorno y el archivo .env (nunca lo sube al repo)."""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .utils import ToolMissingError, ensure_executable

PROJECT_ROOT = Path(__file__).resolve().parent.parent

FONT_FILES = {
    "display": "Bangers-Regular.ttf",
    "black": "Lato-Black.ttf",
    "bold": "Lato-Bold.ttf",
    "regular": "Lato-Regular.ttf",
}


def load_env_file(path: Path) -> None:
    """Carga un .env sencillo (CLAVE=valor) sin sobrescribir variables ya definidas."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.lower().startswith("export "):
            line = line[7:].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "si", "sí", "on")


def _resolve_file(candidates: list[str | Path | None]) -> str | None:
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        if path.is_file():
            return str(path.resolve())
    return None


def _find_binary(name: str, env_name: str, root: Path) -> str | None:
    env_value = _env(env_name)
    if env_value:
        return _resolve_file([env_value]) or shutil.which(env_value) or env_value
    found = _resolve_file([root / ".tools" / "bin" / name])
    if found:
        return found
    return shutil.which(name)


@dataclass
class Settings:
    """Ajustes del sistema. Los campos None se completan con valores por defecto."""

    root: Path = field(default_factory=lambda: PROJECT_ROOT)
    output_dir: Path | None = None
    state_dir: Path | None = None
    logs_dir: Path | None = None
    fonts_dir: Path | None = None
    topics_path: Path | None = None
    long_stories_path: Path | None = None
    long_state_path: Path | None = None
    templates_path: Path | None = None
    ffmpeg: str | None = None
    ffprobe: str | None = None
    piper_model: Path | None = None
    piper_voice: str = "es_MX-ald-medium"
    # Voz de narración: 'edge' = voz neural más humana (con respaldo Piper) o 'piper'.
    tts_engine: str = "edge"
    edge_voice: str = "es-AR-TomasNeural"
    tts_length_scale: float = 1.0
    # Clips animados 3D con IA (PixVerse): convierten cada imagen de Nico en un video corto con movimiento.
    # Sin clave, los videos usan las imágenes 3D de assets/nico (sin animación).
    pixverse_api_key: str = field(default="", repr=False)
    ai_video_model: str = "v4.5"
    ai_video_quality: str = "540p"
    ai_video_duration: int = 5
    brand: str = "Mundo Stickman"
    width: int = 1080
    height: int = 1920
    fps: int = 30
    min_duration: float = 20.0
    max_duration: float = 40.0
    target_duration: float = 29.5
    # Video largo diario (una historia completa de un solo tema): 14 a 20 minutos.
    long_min_duration: float = 840.0
    long_max_duration: float = 1500.0
    long_target_duration: float = 1000.0
    retries: int = 3
    retry_delay: float = 1.0
    music_volume: float = 0.16
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout: float = 45.0
    # --- Publicación en YouTube (FASE 2). Los secretos nunca se muestran en repr/logs. ---
    google_client_id: str = ""
    google_client_secret: str = field(default="", repr=False)
    youtube_refresh_token: str = field(default="", repr=False)
    yt_visibility: str = "public"
    yt_publish_at: str = ""
    yt_notify_subscribers: bool = True
    yt_verify_attempts: int = 3
    yt_verify_interval: float = 3.0
    yt_retries: int = 5
    yt_backoff_base: float = 2.0
    yt_backoff_max: float = 60.0
    yt_timeout: float = 120.0

    def __post_init__(self) -> None:
        self.root = Path(self.root).expanduser().resolve()
        self.output_dir = Path(self.output_dir).expanduser().resolve() if self.output_dir else self.root / "output"
        self.state_dir = Path(self.state_dir).expanduser().resolve() if self.state_dir else self.root / "state"
        self.logs_dir = Path(self.logs_dir).expanduser().resolve() if self.logs_dir else self.root / "logs"
        self.fonts_dir = Path(self.fonts_dir).expanduser().resolve() if self.fonts_dir else self.root / "assets" / "fonts"
        self.topics_path = Path(self.topics_path).expanduser().resolve() if self.topics_path else self.root / "shorts" / "data" / "topics.json"
        self.long_stories_path = (
            Path(self.long_stories_path).expanduser().resolve()
            if self.long_stories_path else self.root / "shorts" / "data" / "long_stories.json"
        )
        self.long_state_path = (
            Path(self.long_state_path).expanduser().resolve()
            if self.long_state_path else self.state_dir / "long_stories.json"
        )
        self.templates_path = (
            Path(self.templates_path).expanduser().resolve() if self.templates_path else self.root / "shorts" / "data" / "templates.json"
        )
        self.piper_model = (
            Path(self.piper_model).expanduser().resolve() if self.piper_model else self.root / "models" / "piper" / f"{self.piper_voice}.onnx"
        )
        if self.ffmpeg is None:
            self.ffmpeg = _find_binary("ffmpeg", "SHORTS_FFMPEG", self.root)
        if self.ffprobe is None:
            self.ffprobe = _find_binary("ffprobe", "SHORTS_FFPROBE", self.root)
        self.brand = self.brand.strip() or "Mundo Stickman"

    @classmethod
    def from_env(cls, root: Path | None = None, *, load_dotenv: bool = True) -> "Settings":
        base = Path(root).expanduser().resolve() if root else PROJECT_ROOT
        if load_dotenv:
            load_env_file(base / ".env")

        def rel(value: str, default: Path) -> Path:
            if not value:
                return default
            candidate = Path(value).expanduser()
            return candidate if candidate.is_absolute() else (base / candidate)

        model_value = _env("SHORTS_PIPER_MODEL")
        model_path = rel(model_value, base / "models" / "piper" / f"{_env('SHORTS_PIPER_VOICE', 'es_MX-ald-medium')}.onnx")
        return cls(
            root=base,
            output_dir=rel(_env("SHORTS_OUTPUT_DIR"), base / "output"),
            state_dir=rel(_env("SHORTS_STATE_DIR"), base / "state"),
            logs_dir=rel(_env("SHORTS_LOGS_DIR"), base / "logs"),
            fonts_dir=rel(_env("SHORTS_FONTS_DIR"), base / "assets" / "fonts"),
            piper_model=model_path,
            piper_voice=model_path.stem,
            tts_engine=(_env("SHORTS_TTS_ENGINE", "edge") or "edge").lower(),
            edge_voice=_env("SHORTS_EDGE_VOICE", "es-AR-TomasNeural") or "es-AR-TomasNeural",
            tts_length_scale=float(_env("SHORTS_TTS_LENGTH_SCALE", "1.0") or 1.0),
            pixverse_api_key=_env("PIXVERSE_API_KEY"),
            ai_video_model=_env("SHORTS_AI_VIDEO_MODEL", "v4.5") or "v4.5",
            ai_video_quality=_env("SHORTS_AI_VIDEO_QUALITY", "540p") or "540p",
            ai_video_duration=int(_env("SHORTS_AI_VIDEO_DURATION", "5") or 5),
            long_min_duration=float(_env("SHORTS_LONG_MIN_DURATION", "840") or 840.0),
            long_max_duration=float(_env("SHORTS_LONG_MAX_DURATION", "1200") or 1200.0),
            long_target_duration=float(_env("SHORTS_LONG_TARGET_DURATION", "1000") or 1000.0),
            brand=_env("SHORTS_BRAND", "Mundo Stickman") or "Mundo Stickman",
            music_volume=float(_env("SHORTS_MUSIC_VOLUME", "0.16") or 0.16),
            retries=int(_env("SHORTS_RETRIES", "3") or 3),
            retry_delay=float(_env("SHORTS_RETRY_DELAY", "1.0") or 1.0),
            llm_base_url=_env("SHORTS_LLM_BASE_URL"),
            llm_api_key=_env("SHORTS_LLM_API_KEY"),
            llm_model=_env("SHORTS_LLM_MODEL"),
            llm_timeout=float(_env("SHORTS_LLM_TIMEOUT", "45") or 45.0),
            google_client_id=_env("GOOGLE_CLIENT_ID"),
            google_client_secret=_env("GOOGLE_CLIENT_SECRET"),
            youtube_refresh_token=_env("YOUTUBE_REFRESH_TOKEN"),
            yt_visibility=(_env("SHORTS_YT_VISIBILITY", "public") or "public").lower(),
            yt_publish_at=_env("SHORTS_YT_PUBLISH_AT"),
            yt_notify_subscribers=_env_bool("SHORTS_YT_NOTIFY_SUBSCRIBERS", True),
            yt_verify_attempts=int(_env("SHORTS_YT_VERIFY_ATTEMPTS", "3") or 3),
            yt_verify_interval=float(_env("SHORTS_YT_VERIFY_INTERVAL", "3") or 3.0),
            yt_retries=int(_env("SHORTS_YT_RETRIES", "5") or 5),
            yt_backoff_base=float(_env("SHORTS_YT_BACKOFF_BASE", "2") or 2.0),
            yt_backoff_max=float(_env("SHORTS_YT_BACKOFF_MAX", "60") or 60.0),
            yt_timeout=float(_env("SHORTS_YT_TIMEOUT", "120") or 120.0),
        )

    # --- utilidades ---
    def ensure_dirs(self) -> None:
        for folder in (self.output_dir, self.state_dir, self.logs_dir, self.root / "logs"):
            Path(folder).mkdir(parents=True, exist_ok=True)

    def require_ffmpeg(self) -> str:
        return ensure_executable(self.ffmpeg, "FFmpeg")

    def require_ffprobe(self) -> str:
        return ensure_executable(self.ffprobe, "ffprobe")

    def font(self, kind: str) -> Path:
        return Path(self.fonts_dir) / FONT_FILES[kind]

    @property
    def history_path(self) -> Path:
        return Path(self.state_dir) / "history.json"

    @property
    def topic_state_path(self) -> Path:
        return Path(self.state_dir) / "topics.json"

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_base_url and self.llm_api_key and self.llm_model)

    def missing_youtube_credentials(self) -> list[str]:
        """Nombres de variables que faltan para publicar. Nunca devuelve valores."""
        missing: list[str] = []
        if not self.google_client_id:
            missing.append("GOOGLE_CLIENT_ID")
        if not self.google_client_secret:
            missing.append("GOOGLE_CLIENT_SECRET")
        if not self.youtube_refresh_token:
            missing.append("YOUTUBE_REFRESH_TOKEN")
        return missing

    @property
    def youtube_configured(self) -> bool:
        return not self.missing_youtube_credentials()


__all__ = ["Settings", "PROJECT_ROOT", "FONT_FILES", "load_env_file", "ToolMissingError"]
