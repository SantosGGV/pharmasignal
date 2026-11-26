#!/usr/bin/env bash
# Integra en main una rama de tarea y la sube (0.14). Lo lanza Santos, nunca Claude Code:
#   scripts/git/integrar.sh faseN/<id>-<nombre>
# Pasos: árbol limpio y rama con formato; pruebas y pre-commit sobre la rama; resumen y
# confirmación s/n; release de datos pendiente (si la hay), antes del push; fusión --no-ff en
# main, push y comprobación de que main coincide con origin/main. Para en el primer fallo.
set -euo pipefail

rama="${1:-}"
falla() { echo "integrar.sh: $*" >&2; exit 1; }

[ -t 0 ] || [ -n "${INTEGRAR_SIN_TERMINAL:-}" ] || falla "hace falta una terminal para confirmar (s/n)"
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
