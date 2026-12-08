#!/usr/bin/env bash
# Capturas de la sala para la bitácora (0.17, ADR 0071): móvil oscuro, PC y modo claro.
# Sirve la web con un servidor temporal sobre la carpeta ficticia tests/sala/ejemplo
# (copiada a una carpeta temporal, con una clave de un solo uso) y pinta la demo
# (?demo=1, datos ficticios de web/demo.json) con Edge sin cabeza de Windows.
# Nunca usa los datos reales de la sala.
#
# Uso: herramientas/sala/capturar.sh [carpeta de salida]   (por defecto docs/img)
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
raiz="$(cd "$dir/../.." && pwd)"
salida="${1:-$raiz/docs/img}"
edge="/mnt/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
[ -x "$edge" ] || { echo "No encuentro Edge en Windows." >&2; exit 2; }
fecha="$(date +%F)"
temporal="$(mktemp -d)"
ventanas_linux="$(mktemp -d -p /mnt/c/Windows/Temp 2>/dev/null || mktemp -d)"
ventanas="$(wslpath -w "$ventanas_linux")"
trap 'kill "${pid:-0}" 2>/dev/null || true; rm -rf "$temporal" "$ventanas_linux"' EXIT

cp -r "$raiz/tests/sala/ejemplo" "$temporal/privado"
/usr/bin/python3 -I - "$temporal/privado" "$temporal/puerto" "$dir" <<'PY' &
import secrets, sys, threading
privado, fichero_puerto, carpeta = sys.argv[1:4]
sys.path.insert(0, carpeta)
import servidor
srv = servidor.crear(privado, secrets.token_hex(32).encode(), puerto=0)
open(fichero_puerto, "w").write(str(srv.server_address[1]))
srv.serve_forever()
PY
pid=$!
for _ in $(seq 50); do [ -s "$temporal/puerto" ] && break; sleep 0.2; done
puerto="$(cat "$temporal/puerto")"
base="http://127.0.0.1:$puerto/index.html?demo=1"

capturar() {  # nombre ancho alto parámetros
  "$edge" --headless=new --disable-gpu --hide-scrollbars --no-first-run --user-data-dir="$ventanas\\perfil" \
    --force-device-scale-factor=1 --window-size="$2,$3" --virtual-time-budget=4000 \
    --screenshot="$ventanas\\$1.png" "$base$4" >/dev/null 2>&1 || true
  cp "$(wslpath -u "$ventanas")/$1.png" "$salida/${fecha}_sala-$1.png"
  echo "$salida/${fecha}_sala-$1.png"
}
mkdir -p "$salida"
capturar movil 500 1000 ""  # Edge sin cabeza no baja de unos 500 px de ancho
capturar pc 1440 900 ""
capturar claro 1440 900 "&tema=claro"
