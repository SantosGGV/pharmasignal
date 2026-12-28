#!/usr/bin/env bash
# Hook pre-commit: pasa las pruebas con el entorno virtual del proyecto, esté activado o no.
# En un worktree usa el entorno del repositorio principal. El bin del entorno va primero en el PATH
# para que los scripts que lanzan las pruebas (como preparar_demo.sh) usen ese mismo Python.
set -euo pipefail
if [ -n "${VIRTUAL_ENV:-}" ] && [ -x "$VIRTUAL_ENV/bin/python" ]; then
  py="$VIRTUAL_ENV/bin/python"
else
  comun="$(git rev-parse --path-format=absolute --git-common-dir)"
  py="$(dirname "$comun")/.venv/bin/python"
fi
if [ ! -x "$py" ]; then
  echo "No encuentro el entorno virtual del proyecto ($py)." >&2
  exit 1
fi
export VIRTUAL_ENV="$(dirname "$(dirname "$py")")"
export PATH="$(dirname "$py"):$PATH"
# Sin argumentos: todas las pruebas, en silencio. Con argumentos (hook «referencia», 0.5): se pasan tal cual a pytest.
if [ "$#" -gt 0 ]; then
  exec "$py" -m pytest "$@"
fi
# En paralelo con pytest-xdist (0.20, ADR 0106) si está instalado (requirements-dev.txt): un proceso por
# núcleo y cada fichero entero en el mismo proceso (--dist loadfile), así las fixtures de módulo, como la
# sesión de Spark de las pruebas, se crean una vez. Sin xdist, en serie: mismas pruebas, mismo resultado.
if "$py" -c "import xdist" > /dev/null 2>&1; then
  exec "$py" -m pytest tests/ -q -n auto --dist loadfile
fi
echo "pytest-xdist no está instalado: pruebas en serie (pip install -r requirements-dev.txt)." >&2
exec "$py" -m pytest tests/ -q
