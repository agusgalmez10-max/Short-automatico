#!/usr/bin/env bash
# Instala systemd (servicio oneshot + un timer diario) para generar el video largo diario.
# Uso: sudo bash scripts/install_systemd.sh [HORA]   (por defecto 17:00, hora local del servidor)
# Ejemplo: sudo bash scripts/install_systemd.sh 17:00
set -euo pipefail

TIME="${1:-17:00}"

valid_time() {
  [[ "$1" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]]
}
if ! valid_time "$TIME"; then
  echo "[ERROR] Hora inválida: '$TIME'. Usa formato HH:MM de 24 horas (ejemplo: 17:00)."
  exit 1
fi
if [ "$(id -u)" -ne 0 ]; then
  echo "[ERROR] Ejecuta con sudo: sudo bash scripts/install_systemd.sh $TIME"
  exit 1
fi
if ! command -v systemctl >/dev/null 2>&1; then
  echo "[ERROR] systemctl no está disponible en este sistema. Usa cron (deploy/cron/shorts.cron.example)."
  exit 1
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET_USER="${SUDO_USER:-$(id -un)}"
if ! id "$TARGET_USER" >/dev/null 2>&1; then
  echo "[ERROR] Usuario destino inválido: $TARGET_USER"
  exit 1
fi
TARGET_GROUP="$(id -gn "$TARGET_USER")"
TEMPLATES="$ROOT/deploy/systemd"
UNIT_DIR="/etc/systemd/system"

if [ ! -x "$ROOT/scripts/run_auto.sh" ]; then
  chmod +x "$ROOT/scripts/run_auto.sh"
fi
if [ ! -x "$ROOT/.venv/bin/python" ]; then
  echo "[AVISO] No existe $ROOT/.venv/bin/python; run_auto.sh usará python3 del sistema."
fi

render() { # render HORA PLANTILLA
  sed \
    -e "s|__USER__|$TARGET_USER|g" \
    -e "s|__GROUP__|$TARGET_GROUP|g" \
    -e "s|__APP_DIR__|$ROOT|g" \
    -e "s|__TIME__|$1|g" \
    "$2"
}

render "$TIME" "$TEMPLATES/shorts-make.service.template" > "$UNIT_DIR/shorts-make.service"
render "$TIME" "$TEMPLATES/shorts-make.timer.template" > "$UNIT_DIR/shorts-daily.timer"
chmod 644 "$UNIT_DIR/shorts-make.service" "$UNIT_DIR/shorts-daily.timer"
# Limpia timers de instalaciones anteriores (dos videos al día).
for old in shorts-morning.timer shorts-night.timer; do
  if [ -f "$UNIT_DIR/$old" ]; then
    systemctl disable --now "$old" >/dev/null 2>&1 || true
    rm -f "$UNIT_DIR/$old"
  fi
done

systemctl daemon-reload
systemctl enable --now shorts-daily.timer

echo "[OK] Instalado para el usuario $TARGET_USER en $ROOT"
echo "     shorts-make.service lo ejecuta $ROOT/scripts/run_auto.sh (python -m shorts make --auto --long)."
echo "     Timer: shorts-daily.timer -> $TIME (hora local del servidor)."
echo "     Comprueba con: systemctl list-timers 'shorts-*' --all --no-pager"
echo "     Prueba manual: sudo systemctl start shorts-make.service && tail -f $ROOT/logs/cron.log"
