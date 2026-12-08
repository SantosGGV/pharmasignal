#!/usr/bin/env bash
# Arranca la sala de control (0.17) como servicio de usuario de systemd, con límites:
# MemoryMax de [sala] memoria_max_mb, CPU e IO en «idle» y Nice 19. Solo escucha
# en 127.0.0.1; Tailscale la publica dentro de la tailnet (herramientas/sala/LEEME.md).
#
# Uso: herramientas/sala/arrancar.sh [--clave-nueva]
# - Crea $PHARMASIGNAL_PRIVADO/sala (0700) y la clave (0600) si faltan. Nunca la imprime.
#   --clave-nueva la rota: todas las sesiones abiertas dejan de valer.
# - Regenera las huellas de la lista privada si la lista es más nueva o faltan.
# Códigos: 0 en marcha, 1 no arrancó, 2 falta PHARMASIGNAL_PRIVADO.
set -euo pipefail
umask 077
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
raiz="$(cd "$dir/../.." && pwd)"
unidad="pharmasignal-sala"
servidor="$dir/servidor.py"
privado="${PHARMASIGNAL_PRIVADO:-}"
if [ -z "$privado" ] || [ ! -d "$privado" ] || [ "${privado#/}" = "$privado" ]; then
  echo "Falta PHARMASIGNAL_PRIVADO (ruta absoluta a la carpeta privada)." >&2
  exit 2
fi
# Sin systemd de usuario (pasa en WSL cuando no hay sesión de logind), modo de
# respaldo: nice 19, ionice idle y el vigilante de memoria del propio servidor.
con_systemd=1
systemctl --user show-environment >/dev/null 2>&1 || con_systemd=0
sala="$privado/sala"
mkdir -p "$sala"
chmod 700 "$sala"

clave_nueva=0
if [ "${1:-}" = "--clave-nueva" ] || [ ! -s "$sala/clave" ]; then
  /usr/bin/python3 -I -c '
import os, secrets, sys
ruta = sys.argv[1]
temporal = ruta + ".nueva"
fd = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.write(fd, secrets.token_hex(32).encode())
os.close(fd)
os.replace(temporal, ruta)
' "$sala/clave"
  clave_nueva=1
  echo "Clave de la sala creada en \$PHARMASIGNAL_PRIVADO/sala/clave (no se imprime)."
fi
chmod 600 "$sala/clave"

lista="$privado/terminos_prohibidos.txt"
if [ ! -s "$sala/terminos.sha256" ] || [ "$lista" -nt "$sala/terminos.sha256" ]; then
  PHARMASIGNAL_PRIVADO="$privado" /usr/bin/python3 -I "$dir/preparar_terminos.py" \
    || echo "Aviso: sin huellas de la lista privada; la sala ocultará los textos privados." >&2
fi

if [ "$con_systemd" = 0 ]; then
  pidf="$sala/servidor.pid"
  if [ -s "$pidf" ] && [ "$(tr '\0' ' ' < "/proc/$(cat "$pidf")/cmdline" 2>/dev/null)" = "/usr/bin/python3 -I $servidor " ]; then
    if [ "$clave_nueva" = 1 ]; then
      kill "$(cat "$pidf")"; sleep 1
    else
      echo "La sala ya está en marcha (pid $(cat "$pidf"))."
      exit 0
    fi
  fi
  PHARMASIGNAL_PRIVADO="$privado" setsid nice -n 19 ionice -c3 /usr/bin/python3 -I "$dir/servidor.py" \
    >>"$sala/servidor.log" 2>&1 < /dev/null &
  echo $! > "$pidf"
  chmod 600 "$pidf" "$sala/servidor.log"
  sleep 1
  if ! kill -0 "$(cat "$pidf")" 2>/dev/null; then
    echo "La sala no arrancó: mira \$PHARMASIGNAL_PRIVADO/sala/servidor.log" >&2
    exit 1
  fi
  echo "Aviso: sin systemd de usuario; sala en modo de respaldo (nice 19, ionice idle, vigilante de memoria), pid $(cat "$pidf")." >&2
  exit 0
fi

if systemctl --user is-active --quiet "$unidad"; then
  if [ "$clave_nueva" = 1 ]; then
    systemctl --user stop "$unidad"
  else
    echo "La sala ya está en marcha (systemctl --user status $unidad)."
    exit 0
  fi
fi
systemctl --user reset-failed "$unidad" >/dev/null 2>&1 || true

memoria_mb="$(/usr/bin/python3 -I -c '
import sys, tomllib
with open(sys.argv[1], "rb") as f:
    print(int(tomllib.load(f)["sala"]["memoria_max_mb"]))
' "$raiz/config.toml")"

systemd-run --user --unit="$unidad" --collect --quiet \
  -p MemoryMax="${memoria_mb}M" -p MemorySwapMax=0 -p CPUWeight=idle -p Nice=19 \
  -p IOSchedulingClass=idle -p NoNewPrivileges=yes \
  --setenv=PHARMASIGNAL_PRIVADO="$privado" \
  /usr/bin/python3 -I "$dir/servidor.py"
sleep 1
if ! systemctl --user is-active --quiet "$unidad"; then
  echo "La sala no arrancó: journalctl --user -u $unidad -n 20" >&2
  exit 1
fi
limite="$(systemctl --user show -p MemoryMax --value "$unidad")"
actual="$(systemctl --user show -p MemoryCurrent --value "$unidad")"
if [ "$limite" = "infinity" ] || [ "$actual" = "[not set]" ]; then
  echo "Aviso: systemd no aplica el límite de memoria (sin controlador); queda el vigilante del servidor." >&2
fi
echo "Sala en marcha en http://127.0.0.1:$(/usr/bin/python3 -I -c '
import sys, tomllib
with open(sys.argv[1], "rb") as f:
    print(tomllib.load(f)["sala"]["puerto"])
' "$raiz/config.toml")/ (MemoryMax=$limite, MemoryCurrent=$actual)."
