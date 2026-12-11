#!/usr/bin/env bash
# Visor web del modo autónomo (0.18): agents-observe (MIT), fijado a un commit y
# parcheado (docs/visor/agents-observe-b3a7238.patch), en Docker y solo en 127.0.0.1.
# Lo lanza Santos fuera de Claude (autorizar.py no deja a Claude usar docker).
# Guía: docs/visor/README.md.
#
#   scripts/visor.sh preparar   comprueba el clon y el parche y construye la imagen
#   scripts/visor.sh arrancar   arranca el servidor (http://localhost:4981)
#   scripts/visor.sh parar      lo para (los datos se quedan en $PHARMASIGNAL_PRIVADO/visor)
#   scripts/visor.sh estado     contenedor, dirección publicada y salud
#   scripts/visor.sh verificar  comprueba que el plugin instalado lleva el parche
set -euo pipefail

COMMIT="b3a7238b3913976c10da052f75c73e29ad084c61"
CLON="${VISOR_CLON:-$HOME/herramientas/agents-observe}"
IMAGEN="agents-observe:b3a7238-ps"
NOMBRE="agents-observe"
PUERTO="4981"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PARCHE="$REPO/docs/visor/agents-observe-b3a7238.patch"

: "${PHARMASIGNAL_PRIVADO:?Falta PHARMASIGNAL_PRIVADO: los datos del visor van en la carpeta privada}"
DATOS="$PHARMASIGNAL_PRIVADO/visor"

falla() { echo "visor: $*" >&2; exit 1; }

preparar() {
  [ -d "$CLON/.git" ] || falla "no está el clon en $CLON"
  local cabeza
  cabeza="$(git -C "$CLON" rev-parse HEAD)"
  [ "$cabeza" = "$COMMIT" ] || falla "el clon está en $cabeza y debe estar en $COMMIT"
  if git -C "$CLON" apply --reverse --check "$PARCHE" 2>/dev/null; then
    echo "visor: el parche ya estaba aplicado"
  else
    git -C "$CLON" apply --check "$PARCHE" || falla "el parche no aplica limpio: revisa cambios locales en $CLON"
    git -C "$CLON" apply "$PARCHE"
    echo "visor: parche aplicado"
  fi
  docker build -t "$IMAGEN" "$CLON"
  docker image inspect --format 'visor: imagen {{.Id}}' "$IMAGEN"
}

arrancar() {
  docker image inspect "$IMAGEN" >/dev/null 2>&1 || falla "no existe la imagen $IMAGEN: lanza antes «preparar»"
  if [ -n "$(docker ps -q --filter "name=^${NOMBRE}$")" ]; then
    echo "visor: ya está en marcha en http://localhost:$PUERTO"; return 0
  fi
  docker rm "$NOMBRE" >/dev/null 2>&1 || true
  mkdir -p "$DATOS/data" "$DATOS/logs"
  chmod 700 "$DATOS"
  # Solo loopback (-p 127.0.0.1:...): el panel no tiene autenticación. Sin root, sin
  # capacidades, sistema de ficheros de solo lectura, sin DNS (cualquier salida por
  # nombre falla) y sin autoapagado. Las transcripciones, de solo lectura (tokens).
  docker run -d --name "$NOMBRE" --restart no \
    -p "127.0.0.1:$PUERTO:4981" \
    --user "$(id -u):$(id -g)" -e HOME=/tmp \
    --cap-drop ALL --security-opt no-new-privileges \
    --read-only --tmpfs /tmp --dns 127.0.0.1 \
    --log-opt max-size=1m --log-opt max-file=1 \
    -e NPM_CONFIG_UPDATE_NOTIFIER=false -e NPM_CONFIG_CACHE=/tmp/.npm \
    -e AGENTS_OBSERVE_SERVER_PORT=4981 \
    -e AGENTS_OBSERVE_BIND_HOST=0.0.0.0 \
    -e AGENTS_OBSERVE_RUNTIME=docker \
    -e AGENTS_OBSERVE_STORAGE_ADAPTER=sqlite \
    -e AGENTS_OBSERVE_DB_PATH=/data/observe.db \
    -e AGENTS_OBSERVE_HOST_DB_PATH="$DATOS/data/observe.db" \
    -e AGENTS_OBSERVE_CLIENT_DIST_PATH=/app/client/dist \
    -e AGENTS_OBSERVE_LOG_LEVEL=warn \
    -e AGENTS_OBSERVE_SHUTDOWN_DELAY_MS=0 \
    -e AGENTS_OBSERVE_ALLOW_DB_RESET=deny \
    -e AGENTS_OBSERVE_TRANSCRIPT_STATS=1 \
    -e AGENTS_OBSERVE_TRANSCRIPT_CLAUDE_HOST_BASE="$HOME/.claude/projects" \
    -e AGENTS_OBSERVE_TRANSCRIPT_CLAUDE_CONTAINER_BASE=/host/.claude/projects \
    -v "$DATOS/data:/data" \
    -v "$HOME/.claude/projects:/host/.claude/projects:ro" \
    "$IMAGEN" >/dev/null
  for _ in $(seq 1 20); do
    if curl -fsS "http://127.0.0.1:$PUERTO/api/health" >/dev/null 2>&1; then
      echo "visor: en marcha en http://localhost:$PUERTO (datos en $DATOS)"; return 0
    fi
    sleep 1
  done
  falla "no responde en 20 s: docker logs $NOMBRE"
}

parar() {
  docker stop "$NOMBRE" >/dev/null 2>&1 && echo "visor: parado" || echo "visor: no estaba en marcha"
}

estado() {
  docker ps -a --filter "name=^${NOMBRE}$" --format 'visor: {{.Status}} · {{.Ports}}'
  curl -fsS "http://127.0.0.1:$PUERTO/api/health" 2>/dev/null && echo || echo "visor: sin respuesta en 127.0.0.1:$PUERTO"
}

verificar() {
  # Cada copia del plugin bajo ~/.claude/plugins debe llevar el parche (ADR 0086).
  local copias=0 mal=0 dir
  while IFS= read -r dir; do
    dir="$(dirname "$(dirname "$(dirname "$dir")")")"
    [ -f "$dir/.claude-plugin/plugin.json" ] && grep -q '"agents-observe"' "$dir/.claude-plugin/plugin.json" || continue
    copias=$((copias + 1))
    if grep -q 'observe_cli.mjs' "$dir/hooks/hooks.json" || [ -e "$dir/.mcp.json" ] \
       || ! grep -q 'ALLOW_LOCAL_CALLBACKS:-none' "$dir/hooks/scripts/hook.sh" \
       || ! grep -q 'PHARMASIGNAL_PRIVADO' "$dir/hooks/scripts/hook.sh"; then
      echo "visor: SIN PARCHE en $dir"; mal=$((mal + 1))
    else
      echo "visor: parcheado en $dir"
    fi
  done < <(find "$HOME/.claude/plugins" -path '*/hooks/scripts/hook.sh' 2>/dev/null)
  [ "$copias" -gt 0 ] || falla "no hay ninguna copia instalada de agents-observe en ~/.claude/plugins"
  [ "$mal" -eq 0 ] || falla "$mal copia(s) sin parche: desinstala el plugin, lanza «preparar» y vuelve a instalar"
}

case "${1:-}" in
  preparar) preparar ;;
  arrancar) arrancar ;;
  parar) parar ;;
  estado) estado ;;
  verificar) verificar ;;
  *) echo "Uso: scripts/visor.sh {preparar|arrancar|parar|estado|verificar}" >&2; exit 2 ;;
esac
