#!/usr/bin/env bash
# Supervisor sin cabeza de PharmaSignal (0.16). Lo lanza Santos, nunca Claude:
#   scripts/autonomo.sh --instalar        una vez (y tras integrar cambios de maquinaria)
#   scripts/autonomo.sh [--una] [--tarea 1.0]
#   scripts/autonomo.sh --estado
#   scripts/autonomo.sh --seco           prueba de arranque, sin integrar nada
# Salvo --instalar, siempre corre la copia instalada de solo lectura de origin/main
# (~/.local/lib/pharmasignal), no la del árbol de trabajo. El detalle, en scripts/autonomo.py.
set -euo pipefail
copia="$HOME/.local/lib/pharmasignal/scripts/autonomo.py"
aqui="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ "${1:-}" = "--instalar" ]; then
  # La instalación copia origin/main: el script que la hace es el del repositorio principal.
  exec /usr/bin/python3 -I "$aqui/autonomo.py" --instalar --repo "$(cd "$aqui/.." && pwd)"
fi
[ -f "$copia" ] || { echo "autonomo.sh: sin instalar; lanza antes scripts/autonomo.sh --instalar" >&2; exit 2; }
exec /usr/bin/python3 -I "$copia" "$@"
