#!/usr/bin/env bash
# Integra en main una rama de tarea y la sube (0.14). Lo lanza Santos, nunca Claude Code:
#   scripts/git/integrar.sh faseN/<id>-<nombre>
# Modo --auto (0.16): lo lanza solo scripts/autonomo.sh, fuera de Claude, desde la copia
# instalada de solo lectura (~/.local/lib/pharmasignal/):
#   integrar.sh --auto <rama> --desde <ruta del clon autónomo>
# No usa el .venv ni ejecuta código de la rama: pruebas y pre-commit los pasó la sesión y manda
# el CI. Códigos: 0 integrada, 1 precondición, 3 puerta para Santos (main intacto), 4 CI rojo o
# sin respuesta (revertida), 5 fallo al revertir. Última línea de la salida: JSON de una línea.
# Pasos: árbol limpio y rama con formato; pruebas y pre-commit sobre la rama; resumen y
# confirmación s/n; release de datos pendiente (si la hay), antes del push; fusión --no-ff en
# main, push y comprobación de que main coincide con origin/main. Para en el primer fallo.
set -euo pipefail

falla() { echo "integrar.sh: $*" >&2; exit 1; }

# ---------------------------------------------------------------------------------------------
# Modo --auto
# ---------------------------------------------------------------------------------------------
modo_auto() {
  local aviso="" rama="${1:-}" desde="" id="" sha="" tmp="" url="" api="" sondeo=60
  shift || true
  if [ "${1:-}" = "--desde" ]; then desde="${2:-}"; fi

  # Cierre único: imprime la línea JSON final y sale con el código dado.
  sale() {
    local codigo="$1" resultado="$2" motivo="$3"
    AVISO_J="$aviso" RAMA_J="$rama" ID_J="$id" RES_J="$resultado" COD_J="$codigo" SHA_J="$sha" MOT_J="$motivo" \
      /usr/bin/python3 -I -c 'import json,os;e=os.environ;print(json.dumps({"rama":e["RAMA_J"],"id":e["ID_J"],"resultado":e["RES_J"],"codigo":int(e["COD_J"]),"sha":e["SHA_J"],"motivo":e["MOT_J"],"aviso":e["AVISO_J"]},ensure_ascii=False))'
    exit "$codigo"
  }

  local inst
  inst="$(realpath -m "$HOME/.local/lib/pharmasignal")"
  case "$(realpath "$0")" in
    "$inst"/*) ;;
    *) echo "integrar.sh --auto solo corre desde la copia instalada" >&2; sale 1 precondicion "no se ejecuta desde la copia instalada" ;;
  esac

  # Entorno saneado: nada heredado que cambie el comportamiento de git o de Python.
  local privado="${PHARMASIGNAL_PRIVADO:-}" api_ci="${INTEGRAR_API_CI:-}" sondeo_ci="${INTEGRAR_SONDEO_S:-}"
  local v
  for v in $(compgen -e); do
    case "$v" in GIT_*|PYTHON*|VIRTUAL_ENV|BASH_ENV|ENV|LD_*) unset "$v" ;; esac
  done
  export PATH=/usr/bin:/bin GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL="$inst/gitconfig" GIT_TERMINAL_PROMPT=0
  [ -z "$privado" ] || export PHARMASIGNAL_PRIVADO="$privado"

  [[ "$rama" =~ ^fase[0-9]+/([0-9]+\.[0-9]+)-[a-z0-9][a-z0-9.-]*$ ]] || sale 1 precondicion "rama mal formada"
  id="${BASH_REMATCH[1]}"
  { [ -n "$desde" ] && [ "${desde#/}" != "$desde" ] && [ -d "$desde" ]; } || sale 1 precondicion "falta --desde con una ruta absoluta válida"
  { [ -f "$inst/config.toml" ] && [ -f "$inst/gitconfig" ]; } || sale 1 precondicion "la copia instalada está incompleta"

  local raiz
  raiz="$(git rev-parse --show-toplevel 2>/dev/null)" || sale 1 precondicion "no se ejecuta dentro de un repositorio"
  url="$(git -C "$raiz" remote get-url origin 2>/dev/null)" || sale 1 precondicion "sin origin"
  local local_origen=0
  if [[ "$url" =~ ^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)$ ]]; then
    api="https://api.github.com/repos/${BASH_REMATCH[1]}/${BASH_REMATCH[2]%.git}"
  elif [ "${url#/}" != "$url" ] && [ -d "$url" ]; then
    local_origen=1
  else
    sale 1 precondicion "origin no es de GitHub por https ni una ruta local"
  fi
  if [ -n "$api_ci" ]; then
    [ "$local_origen" = 1 ] || sale 1 precondicion "INTEGRAR_API_CI solo se admite con un origin local"
    api="$api_ci"
    [ -z "$sondeo_ci" ] || sondeo="$sondeo_ci"
  elif [ "$local_origen" = 1 ]; then
    sale 1 precondicion "origin local sin INTEGRAR_API_CI"
  fi

  local gitleaks=""
  for v in /usr/bin/gitleaks /usr/local/bin/gitleaks "$inst/bin/gitleaks"; do
    if [ -x "$v" ]; then gitleaks="$v"; break; fi
  done

  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  local clon="$tmp/clon"
  git -c core.hooksPath=/dev/null clone -q "$url" "$clon" 2>/dev/null || sale 1 precondicion "no se pudo clonar origin"
  cd "$clon"
  git config core.hooksPath /dev/null
  git fetch -q "$desde" "$rama:refs/remotes/tarea/$rama" 2>/dev/null || sale 1 precondicion "no se pudo traer la rama desde el clon autónomo"
  local tarea="refs/remotes/tarea/$rama"

  # a) commits nuevos y Cierre de la tarea en la bitácora de la rama
  [ "$(git rev-list --count "origin/main..$tarea")" -gt 0 ] || sale 1 precondicion "la rama no tiene commits nuevos respecto a origin/main"
  local f cierre=0
  while IFS= read -r -d '' f; do
    case "$f" in docs/bitacora/*.md)
      if git show "$tarea:$f" | grep -Fq "## Cierre de la tarea $id"; then cierre=1; fi ;;
    esac
  done < <(git diff --name-only -z "origin/main...$tarea")
  [ "$cierre" = 1 ] || sale 1 precondicion "falta «## Cierre de la tarea $id» en la bitácora de la rama"

  # b) fusión --no-ff en el clon temporal (se confirma tras las puertas)
  git checkout -q -b integracion origin/main
  git merge --no-ff --no-commit "$tarea" >/dev/null 2>&1 || sale 1 precondicion "conflicto al fusionar"

  # c) puertas de ficheros: protegidos, enlaces simbólicos, submódulos y la sección [autonomia]
  git diff --cached --no-renames --raw -z > "$tmp/raw"
  git show origin/main:config.toml > "$tmp/config_antes.toml" 2>/dev/null || : > "$tmp/config_antes.toml"
  git show :config.toml > "$tmp/config_despues.toml" 2>/dev/null || : > "$tmp/config_despues.toml"
  local r=0
  /usr/bin/python3 -I -c '
import sys, tomllib
cfg, raw, antes, despues = sys.argv[1:5]
with open(cfg, "rb") as h:
    protegidos = tuple(tomllib.load(h)["autonomia"]["ficheros_protegidos"])
def tabla(ruta):
    with open(ruta, "rb") as h:
        contenido = h.read()
    return tomllib.loads(contenido.decode("utf-8")).get("autonomia", {}) if contenido else {}
partes = open(raw, "rb").read().split(b"\0")
motivo = None
for i in range(0, len(partes) - 1, 2):
    meta = partes[i].decode().lstrip(":").split()
    ruta = partes[i + 1].decode("utf-8", "replace")
    # Entrada con «/» final: carpeta (la ruta igual sin la barra o que empieza por ella); otra: prefijo simple.
    if any(ruta == p[:-1] or ruta.startswith(p) if p.endswith("/") else ruta.startswith(p) for p in protegidos):
        motivo = "toca ficheros protegidos"
    if "120000" in meta[:2] or "160000" in meta[:2] or ruta == ".gitmodules":
        motivo = "enlace simbólico o submódulo"
try:
    if tabla(antes) != tabla(despues):
        motivo = "cambia la sección [autonomia]"
except Exception:
    motivo = "config.toml ilegible"
if motivo:
    print(motivo)
    sys.exit(3)
' "$inst/config.toml" "$tmp/raw" "$tmp/config_antes.toml" "$tmp/config_despues.toml" > "$tmp/motivo" || r=$?
  [ "$r" = 0 ] || sale 3 puerta "$(head -n 1 "$tmp/motivo")"

  # d) escaneo: gitleaks, lista privada de términos y rutas personales
  [ -n "$gitleaks" ] || sale 3 puerta "no hay gitleaks en las rutas del sistema"
  : > "$tmp/vacio"
  local cfg_gl=()
  if git show origin/main:.gitleaks.toml > "$tmp/gitleaks.toml" 2>/dev/null; then cfg_gl=(-c "$tmp/gitleaks.toml"); fi
  "$gitleaks" git --redact --no-banner --log-level error --ignore-gitleaks-allow -i "$tmp/vacio" "${cfg_gl[@]}" \
    --log-opts="origin/main..$tarea" "$clon" >/dev/null 2>&1 || sale 3 puerta "gitleaks detecta un posible secreto o falla"
  # Sin SANDBOX_RUNTIME: aquí la lista nunca se salta (dentro del sandbox el hook de pre-commit
  # se la salta avisando y esta es la revisión que cuenta).
  [ -x "$inst/scripts/git/terminos_prohibidos.sh" ] || sale 3 puerta "falta terminos_prohibidos.sh en la copia instalada"
  env -u SANDBOX_RUNTIME "$inst/scripts/git/terminos_prohibidos.sh" >/dev/null 2>&1 || sale 3 puerta "términos prohibidos o lista no disponible"
  if git diff --cached -U0 --no-renames --no-color --no-ext-diff | grep -E '^\+' | grep -vE '^\+\+\+ ' \
      | grep -Eiq '/home/[A-Za-z0-9_.-]+|pharmasignal_privado'; then
    sale 3 puerta "rutas personales en líneas añadidas"
  fi

  # d2) historial completo que viaja con la fusión --no-ff: cada commit de origin/main..tarea
  # (mensaje, autor, committer y líneas añadidas de su diff), sin enseñar nunca lo encontrado
  local correo c meta
  correo="$(git config -f "$inst/gitconfig" user.email 2>/dev/null || true)"
  [ -n "$correo" ] || sale 3 puerta "la copia instalada no declara user.email"
  while IFS= read -r c; do
    meta="$(git log -1 --no-color --format='%an%n%ae%n%cn%n%ce%n%B' "$c")"
    if [ "$(git log -1 --format=%ae "$c")" != "$correo" ] || [ "$(git log -1 --format=%ce "$c")" != "$correo" ]; then
      sale 3 puerta "el commit ${c:0:9} tiene un autor o committer con otro correo (datos personales de otros)"
    fi
    git show -m --no-color --no-ext-diff --no-renames -U0 --format= "$c" > "$tmp/diff_commit"
    grep -E '^\+' "$tmp/diff_commit" > "$tmp/anadidas_commit" || true
    { printf '%s\n' "$meta"; cat "$tmp/anadidas_commit"; } > "$tmp/texto_commit"
    env -u SANDBOX_RUNTIME "$inst/scripts/git/terminos_prohibidos.sh" --stdin < "$tmp/texto_commit" >/dev/null 2>&1 \
      || sale 3 puerta "términos prohibidos o lista no disponible en el commit ${c:0:9} del historial"
    if grep -Eiq '/home/[A-Za-z0-9_.-]+|pharmasignal_privado' "$tmp/texto_commit"; then
      sale 3 puerta "rutas personales en el commit ${c:0:9} del historial"
    fi
  done < <(git rev-list --reverse "origin/main..$tarea")

  # e) release de datos que debe existir ya en origin
  local etiqueta
  etiqueta="$(git show :docker/Dockerfile 2>/dev/null | sed -nE 's#^ARG URL_DATOS=.*/releases/download/([^/]+)/.*#\1#p' | head -n 1 || true)"
  if [ -n "$etiqueta" ] && ! git ls-remote --exit-code --tags origin "refs/tags/$etiqueta" >/dev/null 2>&1; then
    sale 3 puerta "la release «$etiqueta» no existe en origin"
  fi

  # Confirmación de la fusión y push sin forzar ni etiquetas
  git commit -q -m "[$id] Fusión de $rama en main (integrar.sh --auto)" || sale 1 precondicion "no se pudo crear la fusión"
  sha="$(git rev-parse HEAD)"
  git push -q --no-follow-tags origin "$sha:refs/heads/main" >/dev/null 2>&1 || sale 1 precondicion "el push a main ha fallado"
  [ "$(git ls-remote origin refs/heads/main | cut -f1)" = "$sha" ] || sale 1 precondicion "origin main no coincide con la fusión"

  # CI: sondeo sin credenciales hasta ci_espera_min
  local limite
  limite="$(/usr/bin/python3 -I -c 'import sys,tomllib;d=tomllib.load(open(sys.argv[1],"rb"))["autonomia"];print(max(1,round(float(d["ci_espera_min"])*60)))' "$inst/config.toml")" || limite=1800
  local noproxy=()
  [ "$local_origen" = 0 ] || noproxy=(--noproxy '*')
  local estado="pendiente" resto codigo_http ultimo_limite=0
  SECONDS=0
  while :; do
    codigo_http="$(/usr/bin/curl -sS --max-time 20 "${noproxy[@]}" -o "$tmp/respuesta" -w '%{http_code}' "$api/actions/runs?head_sha=$sha" 2>/dev/null || true)"
    case "$codigo_http" in
      200)
        ultimo_limite=0
        estado="$(/usr/bin/python3 -I -c '
import json, sys
try:
    runs = json.load(open(sys.argv[1])).get("workflow_runs", [])
except Exception:
    runs = []
if not runs:
    print("pendiente")
elif any(r.get("status") == "completed" and r.get("conclusion") != "success" for r in runs):
    print("rojo")
elif all(r.get("status") == "completed" and r.get("conclusion") == "success" for r in runs):
    print("verde")
else:
    print("pendiente")
' "$tmp/respuesta" 2>/dev/null || echo pendiente)" ;;
      403|429)
        # Límite de la API sin autenticar: sin dato, nunca rojo
        ultimo_limite=1
        aviso="la API de GitHub respondió $codigo_http (límite de peticiones) en algún sondeo" ;;
      *) ultimo_limite=0 ;;
    esac
    [ "$estado" = "pendiente" ] || break
    [ "$SECONDS" -lt "$limite" ] || break
    resto=$((limite - SECONDS))
    if [ "$resto" -lt "$sondeo" ]; then sleep "$resto"; else sleep "$sondeo"; fi
  done
  [ "$estado" != "verde" ] || sale 0 integrada "CI en verde"

  # CI rojo o sin respuesta a tiempo: revertir la fusión en main y dejar la rama -rN con el trabajo
  local motivo_rev="CI rojo"
  [ "$estado" = "rojo" ] || motivo_rev="el CI no respondió a tiempo"
  if [ "$estado" = "pendiente" ] && [ "$ultimo_limite" = 1 ]; then motivo_rev="CI sin dato (límite de la API)"; fi
  git revert -m 1 --no-edit "$sha" >/dev/null 2>&1 || sale 5 fallo_revert "$motivo_rev; el revert ha fallado"
  local rev
  rev="$(git rev-parse HEAD)"
  git push -q --no-follow-tags origin "$rev:refs/heads/main" >/dev/null 2>&1 || sale 5 fallo_revert "$motivo_rev; el push del revert ha fallado"
  local n=1
  while git ls-remote --exit-code --heads "$desde" "refs/heads/$rama-r$n" >/dev/null 2>&1 \
      || git ls-remote --exit-code --heads origin "refs/heads/$rama-r$n" >/dev/null 2>&1; do n=$((n + 1)); done
  git checkout -q -b recuperar "$rev"
  git revert --no-edit "$rev" >/dev/null 2>&1 || sale 5 fallo_revert "$motivo_rev; main revertido, pero no se pudo crear la rama de recuperación"
  git push -q "$desde" "recuperar:refs/heads/$rama-r$n" >/dev/null 2>&1 || sale 5 fallo_revert "$motivo_rev; main revertido, pero no se pudo crear la rama de recuperación"
  sha="$rev"
  sale 4 revertida "$motivo_rev; main revertido; trabajo en $rama-r$n"
}

rama="${1:-}"
if [ "$rama" = "--auto" ]; then
  shift
  modo_auto "$@"
fi

# Modo manual: hace falta una terminal real para la confirmación s/n.
[ -t 0 ] || falla "hace falta una terminal para confirmar (s/n)"
[ -n "$rama" ] || falla "uso: scripts/git/integrar.sh faseN/<id>-<nombre>"
[[ "$rama" =~ ^fase[0-9]+/([0-9]+\.[0-9]+)-[a-z0-9][a-z0-9.-]*$ ]] || falla "la rama «$rama» no sigue el formato faseN/<id>-<nombre>"
id="${BASH_REMATCH[1]}"

raiz="$(git rev-parse --show-toplevel)"
cd "$raiz"
git show-ref --verify --quiet "refs/heads/$rama" || falla "la rama «$rama» no existe"
git show-ref --verify --quiet refs/heads/main || falla "no hay rama main"
[ -z "$(git status --porcelain)" ] || falla "el árbol de trabajo no está limpio; commitea o guarda los cambios antes"
partida="$(git branch --show-current)"
git fetch -q origin main || falla "no se pudo leer origin/main"
[ "$(git rev-parse main)" = "$(git rev-parse origin/main)" ] || falla "main no coincide con origin/main; ponlo al día antes de integrar"
[ -z "$(git log --oneline "$rama..main")" ] || echo "Aviso: main tiene commits que la rama no tiene; la fusión los combinará."
[ -n "$(git log --oneline "main..$rama")" ] || falla "la rama «$rama» no tiene commits nuevos respecto a main"

# Entorno virtual del proyecto, como scripts/git/pruebas.sh: el activado si lo hay y, si no, el
# del repositorio principal (también desde un worktree). Se exporta para que pytest, pre-commit y
# los scripts que lanzan las pruebas (preparar_demo.sh) usen ese mismo Python.
if [ -n "${VIRTUAL_ENV:-}" ] && [ -x "$VIRTUAL_ENV/bin/python" ]; then
  venv="$VIRTUAL_ENV"
else
  comun="$(git rev-parse --path-format=absolute --git-common-dir)"
  venv="$(dirname "$comun")/.venv"
fi
[ -x "$venv/bin/python" ] || falla "no encuentro el entorno virtual del proyecto ($venv)"
[ -x "$venv/bin/pre-commit" ] || falla "no encuentro pre-commit en el entorno del proyecto ($venv)"
export VIRTUAL_ENV="$venv"
export PATH="$venv/bin:$PATH"

echo "== Comprobaciones sobre $rama"
git switch -q "$rama"
vuelve() { [ -z "$partida" ] || git switch -q "$partida" 2>/dev/null || true; }
scripts/git/pruebas.sh || { vuelve; falla "las pruebas no pasan en $rama"; }
"$venv/bin/pre-commit" run --all-files || { vuelve; falla "pre-commit no pasa en $rama"; }
[ -z "$(git status --porcelain)" ] || falla "las comprobaciones han cambiado ficheros; revísalos antes de integrar"

echo
echo "== Commits que entran en main"
git log --oneline "main..$rama"
echo
git diff --stat "main...$rama"
echo
read -r -p "¿Fusiono $rama en main y lo subo a origin? (s/n) " respuesta
[ "$respuesta" = "s" ] || { vuelve; falla "cancelado; no se ha tocado main"; }

# Release de datos de la demo: si el Dockerfile de la rama apunta a una que aún no existe en
# origin, se publica antes del push, porque el CI de la imagen la descarga.
url_datos="$(git show "$rama:docker/Dockerfile" 2>/dev/null | sed -nE 's#^ARG URL_DATOS=.*/releases/download/([^/]+)/.*#\1#p' | head -n 1 || true)"
if [ -n "$url_datos" ] && ! git ls-remote --exit-code --tags origin "refs/tags/$url_datos" >/dev/null 2>&1; then
  echo
  echo "La rama usa la release «$url_datos», que todavía no está en origin. Publícala antes del push:"
  echo "  gh release create $url_datos docker/pharmasignal-datos-demo.tar.gz --title \"$url_datos\" --notes \"Datos de la demo ($id)\""
  read -r -p "¿Ya está publicada? (s/n) " publicada
  [ "$publicada" = "s" ] || { vuelve; falla "publica la release y vuelve a lanzar integrar.sh; no se ha tocado main"; }
fi

echo "== Fusión"
git switch -q main
git merge --no-ff -m "[$id] Fusión de $rama en main" "$rama" || { git merge --abort 2>/dev/null || true; vuelve; falla "la fusión ha fallado; main queda como estaba"; }
git push origin main || falla "el push ha fallado; main tiene la fusión en local (deshazla con «git reset --hard ORIG_HEAD» si no quieres reintentar)"

local_main="$(git rev-parse main)"
remoto_main="$(git ls-remote origin refs/heads/main | cut -f1)"
if [ "$local_main" = "$remoto_main" ]; then
  echo "Hecho: main y origin/main coinciden ($local_main)."
else
  falla "main ($local_main) y origin/main (${remoto_main:-ninguno}) no coinciden"
fi
