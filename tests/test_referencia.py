"""
Prueba de referencia (0.5), parte rápida: la muestra sintética de
tests/referencia/muestra es la que da su generador, es solo ASCII con nombres
inventados y no repite (caseid, caseversion) en DEMO entre trimestres. Sin Spark.

Los datos son sintéticos; una señal de la muestra no significa nada clínico y
una señal no es causalidad.
"""

import ast
import importlib.util
import re
import subprocess  # nosec B404: solo git check-attr, sin shell
import sys
from pathlib import Path

from src import config

RAIZ = Path(__file__).resolve().parent.parent
GENERADOR = RAIZ / "tests" / "referencia" / "generar_muestra.py"


def _cargar_generador():
    spec = importlib.util.spec_from_file_location("generar_muestra", GENERADOR)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


gen = _cargar_generador()
MUESTRA = Path(config.REFERENCIA_MUESTRA)


def _en_disco():
    return {p.relative_to(MUESTRA).as_posix(): p.read_bytes()
            for p in sorted(MUESTRA.rglob("*")) if p.is_file()}


def test_muestra_coincide_con_el_generador():
    assert gen.DESTINO == MUESTRA
    ficheros = gen.generar()
    # El generador vuelve a comprobar el diseño: N, combinaciones, pares y márgenes.
    resumen = gen.comprobar(ficheros)
    assert resumen["n"] == gen.N_OBJETIVO
    esperados = {f"faers_ascii_{q}/ASCII/{t}{q[2:4]}Q{q[-1]}.txt"
                 for q in gen.TRIMESTRES for t in gen.TABLAS}
    assert set(ficheros) == esperados
    disco = _en_disco()
    assert set(disco) == esperados, "sobran o faltan ficheros en la muestra"
    distintos = sorted(r for r in esperados if disco[r] != ficheros[r])
    assert not distintos, f"regenera la muestra con generar_muestra.py: {distintos}"
    assert all(len(c) <= 1024 * 1024 for c in disco.values())


def test_muestra_solo_ascii_y_nombres_inventados():
    imprimible = re.compile(rb"^[\x20-\x7e]*$")
    disco = _en_disco()
    for ruta, contenido in disco.items():
        tabla = ruta.rsplit("/", 1)[1][:4]
        fin = gen.FIN_DE_LINEA[tabla].encode()
        lineas = contenido.split(fin)
        assert lineas[-1] == b"", ruta
        for linea in lineas[:-1]:
            assert imprimible.match(linea), f"{ruta}: carácter fuera del ASCII imprimible"
    # Fármacos «FARMACO …», reacciones «REACCION …» e indicaciones «INDICACION …»;
    # vacíos o sin nombre solo donde el diseño los pide.
    def solo_nombre(valor):
        return re.sub(r"\(.*?\)|[.,;\-(]", " ", valor).split()

    for fila in gen.leer(disco, "DRUG"):
        palabras = solo_nombre(fila["drugname"])
        assert not palabras or palabras[0].upper() == "FARMACO", fila["drugname"]
        assert fila["prod_ai"] == ""
    for tabla, columna, prefijo in (("REAC", "pt", "REACCION"), ("INDI", "indi_pt", "INDICACION")):
        for fila in gen.leer(disco, tabla):
            palabras = fila[columna].split()
            assert not palabras or palabras[0].upper() == prefijo, fila[columna]
    # Sin texto libre en DEMO: fabricante, autorización y bibliografía, vacíos.
    for fila in gen.leer(disco, "DEMO"):
        for columna in ("auth_num", "mfr_num", "mfr_sndr", "lit_ref"):
            assert fila[columna] == ""


def test_caseid_caseversion_unico_en_demo():
    filas = gen.leer(_en_disco(), "DEMO")
    claves = [(f["caseid"], f["caseversion"]) for f in filas]
    assert len(claves) == len(set(claves))
    for f in filas:
        assert f["primaryid"] == f["caseid"] + f["caseversion"]
    assert len({f["primaryid"] for f in filas}) == len(filas)


def test_git_no_normaliza_los_fines_de_linea_de_la_muestra():
    # Con la normalización del .gitattributes de la raíz, un clon limpio tendría
    # DRUG en LF y ya no sería la muestra del generador.
    rutas = [str(MUESTRA / r) for r in gen.generar()]
    salida = subprocess.run(["git", "check-attr", "text", "--", *rutas], cwd=RAIZ,
                            capture_output=True, text=True, check=True).stdout
    assert salida.count(": text: unset") == len(rutas), salida


def test_generador_solo_biblioteca_estandar():
    arbol = ast.parse(GENERADOR.read_text(encoding="utf-8"))
    modulos = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            modulos |= {a.name.split(".")[0] for a in nodo.names}
        elif isinstance(nodo, ast.ImportFrom):
            modulos.add((nodo.module or "").split(".")[0])
    assert modulos <= set(sys.stdlib_module_names), modulos - set(sys.stdlib_module_names)
