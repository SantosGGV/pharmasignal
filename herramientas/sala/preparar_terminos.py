#!/usr/bin/env python3
"""Huellas con sal de la lista privada de términos, para el hook de la sala (0.17, ADR 0051).

Lee $PHARMASIGNAL_PRIVADO/terminos_prohibidos.txt con la misma regla que
scripts/git/terminos_prohibidos.sh (sin comentarios ni líneas vacías) y escribe
$PHARMASIGNAL_PRIVADO/sala/terminos.sha256 de forma atómica y con permisos 0600:

    sal <hex>
    <longitud> <sha256(sal + término en NFC y minúsculas)>

Nunca imprime un término ni cuántos hay. La sala y el hook solo ven las huellas.
Lo lanza herramientas/sala/arrancar.sh cuando la lista es más nueva que las huellas.
Sale con 0 si escribe, 1 si falta la lista o la carpeta privada.
"""
import hashlib
import os
import re
import secrets
import sys
import tempfile
import unicodedata

COMENTARIO = re.compile(r"^[ \t]*(#|$)")


def huellas(terminos, sal):
    filas = set()
    for termino in terminos:
        normal = unicodedata.normalize("NFC", termino).lower()
        if normal:
            filas.add((len(normal), hashlib.sha256(sal + normal.encode("utf-8")).hexdigest()))
    return sorted(filas)


def leer_lista(ruta):
    with open(ruta, encoding="utf-8", errors="replace") as f:
        return [linea.rstrip("\r\n") for linea in f if not COMENTARIO.match(linea.rstrip("\r\n"))]


def escribir(destino, sal, filas):
    carpeta = os.path.dirname(destino)
    os.makedirs(carpeta, mode=0o700, exist_ok=True)
    fd, temporal = tempfile.mkstemp(dir=carpeta, prefix=".terminos-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(f"sal {sal.hex()}\n")
            for longitud, huella in filas:
                f.write(f"{longitud} {huella}\n")
        os.chmod(temporal, 0o600)
        os.replace(temporal, destino)
    except BaseException:
        if os.path.exists(temporal):
            os.unlink(temporal)
        raise


def main():
    privado = os.environ.get("PHARMASIGNAL_PRIVADO", "")
    lista = os.path.join(privado, "terminos_prohibidos.txt")
    if not privado or not os.path.isabs(privado) or not os.path.isfile(lista):
        print("Falta la lista privada de términos (PHARMASIGNAL_PRIVADO).", file=sys.stderr)
        return 1
    sal = secrets.token_bytes(16)
    escribir(os.path.join(privado, "sala", "terminos.sha256"), sal, huellas(leer_lista(lista), sal))
    print("Huellas de la lista privada al día.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
