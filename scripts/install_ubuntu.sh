#!/usr/bin/env bash
# Instalación completa en Ubuntu/Debian (x86_64 o aarch64), pensada para Ubuntu 22.04/24.04.
# Uso: sudo bash scripts/install_ubuntu.sh
# Hace: dependencias del sistema con apt, entorno virtual .venv, requirements, fuentes, voz Piper, .env y diagnóstico.
# No configura todavía cron/systemd: al final muestra el comando para hacerlo.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ARCH="$(uname -m)"
case "$ARCH" in
  x86_64|amd64|aarch64|arm64) ;;
  *) echo "[ERROR] Arquitectura no soportada: $ARCH (se esperaba x86_64 o aarch64)."; exit 1 ;;
esac

if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  echo "Sistema detectado: ${PRETTY_NAME:-desconocido} ($ARCH)"
fi
if ! command -v apt-get >/dev/null 2>&1; then
  echo "[ERROR] Este script necesita apt-get (Ubuntu/Debian). En otra distribución instala a mano (ver README)."
  exit 1
fi
if ! command -v systemctl >/dev/null 2>&1; then
  echo "[AVISO] systemd no parece disponible; podrás usar cron o ejecutar los scripts a mano."
fi

if [ "$(id -u)" -ne 0 ]; then
  SUDO="sudo"
else
  SUDO=""
fi
TARGET_USER="${SUDO_USER:-$(id -un)}"
if ! id "$TARGET_USER" >/dev/null 2>&1; then
  echo "[ERROR] Usuario destino inválido: $TARGET_USER"
  exit 1
fi
TARGET_GROUP="$(id -gn "$TARGET_USER")"

as_user() {
  if [ "$(id -u)" -eq 0 ]; then
    sudo -u "$TARGET_USER" -H "$@"
  else
    "$@"
  fi
}

echo "[..] Instalando dependencias del sistema (FFmpeg, Python 3, venv, pip, curl, xz)..."
$SUDO apt-get update -y
$SUDO DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  ffmpeg python3 python3-venv python3-pip curl ca-certificates tar xz-utils

echo "[..] Creando entorno virtual en $ROOT/.venv..."
if [ ! -x "$ROOT/.venv/bin/python" ]; then
  as_user python3 -m venv "$ROOT/.venv"
fi
as_user "$ROOT/.venv/bin/python" -m pip install --quiet -r "$ROOT/requirements.txt"

echo "[..] Descargando fuentes y voz Piper si faltan..."
as_user env PYTHON="$ROOT/.venv/bin/python" bash "$ROOT/scripts/setup.sh"

if [ ! -f "$ROOT/.env" ]; then
  cp "$ROOT/.env.example" "$ROOT/.env"
  echo "[OK] Creado .env a partir de .env.example"
fi
chmod +x "$ROOT/scripts/"*.sh 2>/dev/null || true

# Los archivos generados deben pertenecer al usuario que ejecutará los videos.
$SUDO chown -R "$TARGET_USER:$TARGET_GROUP" \
  "$ROOT/.venv" "$ROOT/.tools" "$ROOT/models" "$ROOT/assets/fonts" \
  "$ROOT/output" "$ROOT/state" "$ROOT/logs" "$ROOT/.env" 2>/dev/null || true

echo "[..] Ejecutando diagnóstico (doctor)..."
as_user "$ROOT/.venv/bin/python" -m shorts doctor

cat <<EOF

Instalación terminada.

Siguientes pasos:
  1) Revisa la configuración (marca y LLM gratuito opcional):  nano "$ROOT/.env"
  2) Genera un video largo de prueba (14-20 min):
       cd "$ROOT" && .venv/bin/python -m shorts make --auto --long
  3) Programa el video largo diario (hora local del servidor, formato 24 h; por defecto 17:00):
       sudo bash "$ROOT/scripts/install_systemd.sh" 17:00
     o usa cron: copia la línea de deploy/cron/shorts.cron.example en "crontab -e".
  4) Revisa los resultados en "$ROOT/output" y "$ROOT/state/history.json".
EOF
