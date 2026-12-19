#!/usr/bin/env bash
# Ejecuta "python -m shorts make --auto" (Short) o "--auto --long" (video largo) sin interfaz,
# con bloqueo para evitar solapamientos. Lo usan cron y systemd; también se puede lanzar a mano.
# Uso: scripts/run_auto.sh [short|long]   (por defecto: long)
set -uo pipefail

MODE="${1:-long}"
case "$MODE" in
  short) ARGS="--auto"; WHAT="Short" ;;
  long)  ARGS="--auto --long"; WHAT="video largo" ;;
  *) echo "Uso: $0 [short|long]" >&2; exit 2 ;;
esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p output state logs

# Entorno mínimo y predecible para tareas no interactivas.
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export PYTHONUNBUFFERED=1
export LANG="${LANG:-C.UTF-8}"
export LC_ALL="${LC_ALL:-C.UTF-8}"

if [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"
else
  PY="${PYTHON:-python3}"
fi

LOG="$ROOT/logs/cron.log"
LOCK="$ROOT/logs/run_auto.lock"

# Si otra ejecución sigue en curso, salir sin error (no duplicar videos).
exec 9>"$LOCK"
if command -v flock >/dev/null 2>&1; then
  if ! flock -n 9; then
    echo "=== $(date -Is) ya hay otra ejecución en curso; se omite esta ($WHAT) ===" >> "$LOG"
    exit 0
  fi
fi

echo "=== $(date -Is) inicio make $ARGS ($WHAT) (usuario $(id -un), $PY) ===" >> "$LOG"
# shellcheck disable=SC2086  # ARGS se parte a propósito en dos o tres argumentos.
"$PY" -m shorts make $ARGS >> "$LOG" 2>&1
code=$?
if [ "$code" -eq 0 ]; then
  echo "=== $(date -Is) fin OK ($WHAT) ===" >> "$LOG"
else
  echo "=== $(date -Is) fin con ERROR (código $code, $WHAT) ===" >> "$LOG"
fi
exit "$code"
