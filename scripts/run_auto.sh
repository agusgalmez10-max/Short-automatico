#!/usr/bin/env bash
# Ejecuta "python -m shorts make --auto --long" (video largo diario) sin interfaz, con bloqueo.
# Lo usan cron y systemd; también se puede lanzar a mano.
set -uo pipefail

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
    echo "=== $(date -Is) ya hay otra ejecución en curso; se omite esta ===" >> "$LOG"
    exit 0
  fi
fi

echo "=== $(date -Is) inicio make --auto --long (usuario $(id -un), $PY) ===" >> "$LOG"
"$PY" -m shorts make --auto --long >> "$LOG" 2>&1
code=$?
if [ "$code" -eq 0 ]; then
  echo "=== $(date -Is) fin OK ===" >> "$LOG"
else
  echo "=== $(date -Is) fin con ERROR (código $code) ===" >> "$LOG"
fi
exit "$code"
