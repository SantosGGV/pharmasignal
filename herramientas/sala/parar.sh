#!/usr/bin/env bash
# Para la sala de control (0.17). No borra nada: eventos, cola y clave se quedan.
set -euo pipefail
unidad="pharmasignal-sala"
servidor="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/servidor.py"
pidf="${PHARMASIGNAL_PRIVADO:-}/sala/servidor.pid"
if [ -n "${PHARMASIGNAL_PRIVADO:-}" ] && [ -s "$pidf" ] && [ "$(tr '\0' ' ' < "/proc/$(cat "$pidf")/cmdline" 2>/dev/null)" = "/usr/bin/python3 -I $servidor " ]; then
  kill "$(cat "$pidf")"
  rm -f "$pidf"
  echo "Sala parada (modo de respaldo)."
elif systemctl --user is-active --quiet "$unidad" 2>/dev/null; then
  systemctl --user stop "$unidad"
  echo "Sala parada."
else
  echo "La sala no estaba en marcha."
fi
