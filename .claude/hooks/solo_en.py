#!/usr/bin/env python3
"""Hook PreToolUse para Edit y Write: limita dónde puede escribir un agente.

Uso: solo_en.py tests/             (calidad)
     solo_en.py docs/ CHANGELOG.md README.md --excepto docs/ciencia/ (documentador)
     solo_en.py --privado hoja_de_ruta.md estado.md                  (jefe-proyecto)
Las rutas se comparan con la raíz del repositorio en el que trabaja la sesión,
también dentro de un worktree y aunque el agente haya cambiado de carpeta.
--excepto deja fuera rutas que caen dentro de una permitida (0.14).
--privado permite ficheros concretos de $PHARMASIGNAL_PRIVADO, comparados por
ruta absoluta con realpath (0.14). La lista privada y los ficheros de horas no
se permiten nunca, aunque se pidan.
Sale con código 2 (bloquea) si el fichero queda fuera de lo permitido o si la
entrada del hook no se entiende.
"""
import json
import os
import subprocess
import sys

# Ficheros privados que ningún agente escribe, se pidan o no.
PRIVADOS_VETADOS = ("terminos_prohibidos.txt",)


def raiz_del_repo(cwd):
    """Raíz del repositorio que contiene cwd; si no hay, la del proyecto o cwd."""
    try:
        salida = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=cwd, capture_output=True, text=True, check=True,
        ).stdout.strip()
        if salida:
            return salida
    except (OSError, subprocess.CalledProcessError):
        pass
    return os.environ.get("CLAUDE_PROJECT_DIR") or cwd


def leer_argumentos(argumentos):
    """Separa las rutas permitidas, las excepciones y los ficheros privados."""
    grupos = {"permitidos": [], "excepto": [], "privado": []}
    actual = "permitidos"
    for argumento in argumentos:
        if argumento == "--excepto":
            actual = "excepto"
        elif argumento == "--privado":
            actual = "privado"
        else:
            grupos[actual].append(argumento)
    return grupos


def vetado(nombre):
    base = os.path.basename(nombre)
    return base in PRIVADOS_VETADOS or base.startswith("horas")


def casa(relativa, ruta):
    return relativa == ruta or (ruta.endswith("/") and relativa.startswith(ruta))


def privado_permitido(absoluta, privados):
    carpeta = os.environ.get("PHARMASIGNAL_PRIVADO")
    if not carpeta or vetado(absoluta):
        return False
    for nombre in privados:
        if vetado(nombre):
            continue
        if absoluta == os.path.realpath(os.path.join(os.path.expanduser(carpeta), nombre)):
            return True
    return False


def main():
    grupos = leer_argumentos(sys.argv[1:])
    try:
        datos = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        print("No se pudo leer la entrada del hook; se bloquea por seguridad.", file=sys.stderr)
        return 2
    entrada = datos.get("tool_input") or {}
    ruta = entrada.get("file_path") or entrada.get("notebook_path") or ""
    if not ruta:
        return 0
    cwd = datos.get("cwd") or os.getcwd()
    absoluta = os.path.realpath(os.path.join(cwd, os.path.expanduser(ruta)))
    if privado_permitido(absoluta, grupos["privado"]):
        return 0
    raiz = os.path.realpath(raiz_del_repo(cwd))
    relativa = os.path.relpath(absoluta, raiz)
    if not relativa.startswith("..") and not any(casa(relativa, e) for e in grupos["excepto"]):
        if any(casa(relativa, p) for p in grupos["permitidos"]):
            return 0
    permitidos = grupos["permitidos"] + [f"$PHARMASIGNAL_PRIVADO/{p}" for p in grupos["privado"]]
    excepto = f" (salvo {', '.join(grupos['excepto'])})" if grupos["excepto"] else ""
    print(
        f"Bloqueado: este agente solo puede escribir en {', '.join(permitidos) or 'ningún sitio'}{excepto} "
        f"(intentó: {relativa}).",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
