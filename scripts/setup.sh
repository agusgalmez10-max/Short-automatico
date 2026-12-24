#!/usr/bin/env bash
# Descarga los recursos que no vienen en el repositorio: FFmpeg estático (si falta), fuentes OFL y voz Piper.
# Uso: bash scripts/setup.sh
# No instala paquetes del sistema ni dependencias Python (eso lo hace scripts/install_ubuntu.sh o el README).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
ARCH="$(uname -m)"
echo "== Bit Curioso Shorts: preparando recursos (arquitectura $ARCH) =="
mkdir -p .tools/bin assets/fonts models/piper output state logs

fetch() { # fetch URL DESTINO
  local url="$1" dest="$2"
  if [ -s "$dest" ]; then
    echo "[OK] $(basename "$dest")"
    return 0
  fi
  echo "[..] Descargando $(basename "$dest")..."
  if curl -fL --retry 3 --connect-timeout 20 -o "$dest.part" "$url"; then
    mv "$dest.part" "$dest"
  else
    rm -f "$dest.part"
    echo "[ERROR] No se pudo descargar $url"
    return 1
  fi
}

# --------------------------------------------------------------------------- #
# 1) FFmpeg y ffprobe
# --------------------------------------------------------------------------- #
have_ffmpeg=0
if command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; then
  have_ffmpeg=1
  echo "[OK] FFmpeg del sistema: $(command -v ffmpeg)"
elif [ -x .tools/bin/ffmpeg ] && [ -x .tools/bin/ffprobe ]; then
  have_ffmpeg=1
  echo "[OK] FFmpeg local en .tools/bin"
fi

if [ "$have_ffmpeg" -eq 0 ]; then
  case "$ARCH" in
    x86_64|amd64)
      URL="https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz"
      ;;
    aarch64|arm64)
      # Compilación estática GPL para ARM64 de BtbN/FFmpeg-Builds (incluye ffmpeg y ffprobe).
      URL="https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linuxarm64-gpl.tar.xz"
      ;;
    *)
      echo "[ERROR] Arquitectura no soportada para descargar FFmpeg automáticamente: $ARCH"
      echo "        Instala ffmpeg y ffprobe con el gestor de paquetes de tu sistema y vuelve a ejecutar este script."
      exit 1
      ;;
  esac
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  echo "[..] Descargando FFmpeg estático para $ARCH..."
  curl -fL --retry 3 --connect-timeout 20 -o "$TMP/ffmpeg.tar.xz" "$URL"
  tar -xJf "$TMP/ffmpeg.tar.xz" -C "$TMP"
  FF_BIN="$(find "$TMP" -type f -name ffmpeg | head -n 1)"
  FP_BIN="$(find "$TMP" -type f -name ffprobe | head -n 1)"
  if [ -z "$FF_BIN" ] || [ -z "$FP_BIN" ]; then
    echo "[ERROR] El archivo descargado no contiene ffmpeg y ffprobe."
    exit 1
  fi
  cp "$FF_BIN" .tools/bin/ffmpeg
  cp "$FP_BIN" .tools/bin/ffprobe
  chmod +x .tools/bin/ffmpeg .tools/bin/ffprobe
  rm -rf "$TMP"
  trap - EXIT
  .tools/bin/ffmpeg -version | head -n 1
fi

# --------------------------------------------------------------------------- #
# 2) Fuentes OFL (Bangers para títulos, Lato para textos)
# --------------------------------------------------------------------------- #
FONT_BASE="https://raw.githubusercontent.com/google/fonts/main/ofl"
fetch "$FONT_BASE/lato/Lato-Black.ttf" assets/fonts/Lato-Black.ttf
fetch "$FONT_BASE/lato/Lato-Bold.ttf" assets/fonts/Lato-Bold.ttf
fetch "$FONT_BASE/lato/Lato-Regular.ttf" assets/fonts/Lato-Regular.ttf
fetch "$FONT_BASE/lato/OFL.txt" assets/fonts/OFL.txt
fetch "$FONT_BASE/bangers/Bangers-Regular.ttf" assets/fonts/Bangers-Regular.ttf

# --------------------------------------------------------------------------- #
# 3) Voz Piper en español latino (es_MX, dialecto espeak es-419)
# --------------------------------------------------------------------------- #
# Voz de respaldo fija: es_MX-ald-medium (voz masculina joven; dataset "Aldo", licencia Unlicense).
VOICE_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_MX/ald/medium"
fetch "$VOICE_BASE/es_MX-ald-medium.onnx" models/piper/es_MX-ald-medium.onnx
fetch "$VOICE_BASE/es_MX-ald-medium.onnx.json" models/piper/es_MX-ald-medium.onnx.json
fetch "$VOICE_BASE/MODEL_CARD" models/piper/ALD_MODEL_CARD
echo "[OK] Voz: es_MX-ald-medium (es-419, voz de respaldo)"

# --------------------------------------------------------------------------- #
# 4) Comprobación de dependencias Python
# --------------------------------------------------------------------------- #
PY="${PYTHON:-python3}"
if "$PY" -c "import PIL, numpy, piper" >/dev/null 2>&1; then
  echo "[OK] Dependencias Python disponibles en $PY"
else
  echo "[AVISO] Faltan dependencias Python (Pillow, NumPy o piper-tts)."
  echo "        Crea un entorno e instálalas:"
  echo "          python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt"
fi

echo
echo "Recursos listos. Siguiente paso: $PY -m shorts doctor"
