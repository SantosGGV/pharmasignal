"""
Prueba de referencia (0.5), parte rápida: la muestra sintética de
tests/referencia/muestra es la que da su generador, es solo ASCII con nombres
inventados y no repite (caseid, caseversion) en DEMO entre trimestres; y
tests/referencia/esperado.json es el que da calcular_esperado.py, con los umbrales
de config.toml y cada fallo fijado enlazado a su fila de docs/criterio.md; el
cálculo independiente en pandas da lo mismo y cada mutación declarada en el LEEME
mueve al menos una cifra de la muestra. Sin Spark.

Los datos son sintéticos; una señal de la muestra no significa nada clínico y
una señal no es causalidad.
"""

import ast
import importlib.util
import json
import math
import re
import subprocess  # nosec B404: solo git check-attr, sin shell
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from src import config

RAIZ = Path(__file__).resolve().parent.parent
GENERADOR = RAIZ / "tests" / "referencia" / "generar_muestra.py"
CALCULO = RAIZ / "tests" / "referencia" / "calcular_esperado.py"
INDEPENDIENTE = RAIZ / "tests" / "referencia" / "calculo_independiente.py"
ESPERADO = RAIZ / "tests" / "referencia" / "esperado.json"
CRITERIO = RAIZ / "docs" / "criterio.md"


def _cargar(nombre, ruta):
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    assert spec is not None and spec.loader is not None, ruta
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


gen = _cargar("generar_muestra", GENERADOR)
esp = _cargar("calcular_esperado", CALCULO)
ind = _cargar("calculo_independiente", INDEPENDIENTE)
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
    salida = subprocess.run(["git", "check-attr", "text", "--", *rutas], cwd=RAIZ,  # nosec B603 B607
                            capture_output=True, text=True, check=True).stdout
    assert salida.count(": text: unset") == len(rutas), salida


@pytest.mark.parametrize("ruta", [GENERADOR, CALCULO], ids=lambda r: r.name)
def test_generador_solo_biblioteca_estandar(ruta):
    # Ni el generador ni el esperado importan src/, pyspark ni scripts/.
    arbol = ast.parse(ruta.read_text(encoding="utf-8"))
    modulos = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            modulos |= {a.name.split(".")[0] for a in nodo.names}
        elif isinstance(nodo, ast.ImportFrom):
            modulos.add((nodo.module or "").split(".")[0])
    assert modulos <= set(sys.stdlib_module_names), modulos - set(sys.stdlib_module_names)


# --- Esperado (paso 3) ----------------------------------------------------------

def _esperado():
    return json.loads(ESPERADO.read_text(encoding="utf-8"))


def test_esperado_registra_los_umbrales_de_config():
    u = _esperado()["umbrales"]
    assert u["senal"] == {"prr_min": config.SENAL_PRR_MIN, "casos_min": config.SENAL_CASOS_MIN,
                          "chi2_min": config.SENAL_CHI2_MIN,
                          "ror_ic_inf_umbral": config.SENAL_ROR_IC_INF_UMBRAL}
    assert u["geografia"]["trimestres_recodificados"] == list(config.GEOGRAFIA_TRIMESTRES_RECODIFICADOS)


def test_esperado_se_regenera_igual():
    assert esp.MUESTRA == MUESTRA and esp.ESPERADO == ESPERADO
    nuevo = esp.serializar(esp.calcular())
    assert nuevo == ESPERADO.read_text(encoding="utf-8"), \
        "regenera el esperado con calcular_esperado.py (y explica el cambio en su commit)"
    esperado = _esperado()
    assert esperado["d_corregida"] is False
    o = esperado["oro"]["senales_prr_ror"]
    assert o["combinaciones"] == len(o["filas"])
    assert o["senales"] == sum(f["es_senal"] for f in o["filas"])
    assert o["ror_significativas"] == sum(f["ror_significativo"] for f in o["filas"])
    assert o["senal_y_ror"] == sum(f["es_senal"] and f["ror_significativo"] for f in o["filas"])


def _filas_fallos_conocidos():
    texto = CRITERIO.read_text(encoding="utf-8").split("## Fallos conocidos", 1)[1].split("\n## ", 1)[0]
    filas = []
    for linea in texto.splitlines():
        if linea.startswith("| ") and not linea.startswith(("| Fallo |", "| ---")):
            celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
            filas.append((celdas[0], celdas[-1]))
    return filas


def test_cada_fallo_fijado_tiene_su_fila_en_criterio():
    filas = _filas_fallos_conocidos()
    fallos = _esperado()["fallos_fijados"]
    assert [f["id"] for f in fallos] == [f["id"] for f in esp.FALLOS]
    assert len({f["id"] for f in fallos}) == len(fallos)
    for fallo in fallos:
        assert fallo["regla"] and fallo["inicio"], fallo["id"]
        suyas = [destino for celda, destino in filas if celda.startswith(fallo["inicio"])]
        assert len(suyas) == 1, f"{fallo['id']}: su inicio no abre una y solo una fila de «Fallos conocidos»"
        # La tarea destino aparece en la columna Destino como número completo (1.1 no es 1.12).
        assert re.search(rf"(?<![\d.]){re.escape(fallo['destino'])}(?![\d])", suyas[0]), \
            f"{fallo['id']}: destino {fallo['destino']} no está en «{suyas[0]}»"


# Medidas del esperado contra valores calculados a mano (Evans 2001 para PRR y
# chi cuadrado, Rothman 2004 para el ROR), con la corrección de docs/criterio.md:
# a, b y c + 0,5 y d = N - a - b - c + 0,5 con a, b y c ya corregidas.
U = {"prr_min": Fraction(2), "casos_min": 3, "chi2_min": Fraction(4), "ror_ic_inf_umbral": Fraction(1)}


@pytest.mark.parametrize("n,abc,d,prr,ror,chi2_num,chi2_den", [
    # a pequeño (S2): d = 1030 - 3,5 - 1,5 - 1,5 + 0,5 = 1024;
    # PRR = (3,5/5) / (1,5/1025,5) = 14357/30; ROR = 3,5·1024 / 2,25 = 14336/9;
    # χ² = 1030 · 3581,75² / (5 · 1025,5 · 5 · 1025,5).
    (1030, (3, 1, 1), Fraction(1024), Fraction(14357, 30), Fraction(14336, 9),
     1030 * Fraction(14327, 4) ** 2, 5 * Fraction(2051, 2) * 5 * Fraction(2051, 2)),
    # b real = 0 (B0): d = 1022; PRR = (4,5/5) / (3,5/1025,5) = 263,7; ROR = 4,5·1022 / 1,75 = 2628.
    (1030, (4, 0, 3), Fraction(1022), Fraction(2637, 10), Fraction(2628),
     1030 * Fraction(18389, 4) ** 2, 5 * Fraction(2051, 2) * 8 * Fraction(2045, 2)),
    # c real = 0 (C0): PRR = (4,5/8) / (0,5/1022,5) = 1150,3125; ROR, el mismo que B0.
    (1030, (4, 3, 0), Fraction(1022), Fraction(18405, 16), Fraction(2628),
     1030 * Fraction(18389, 4) ** 2, 8 * Fraction(2045, 2) * 5 * Fraction(2051, 2)),
    # Muy desequilibrada: N = 10^6, a = 3 y b = c = 0. d = 999996;
    # PRR = (3,5/4) / (0,5/999996,5) = 1749993,875; ROR = 3,5·999996 / 0,25 = 13999944.
    (10**6, (3, 0, 0), Fraction(999996), Fraction(13999951, 8), Fraction(13999944),
     10**6 * Fraction(13999943, 4) ** 2, 4 * Fraction(1999993, 2) * 4 * Fraction(1999993, 2)),
])
def test_medidas_a_mano(n, abc, d, prr, ror, chi2_num, chi2_den):
    m = esp.medidas(n, *abc, U)
    assert (m["a"], m["b"], m["c"]) == tuple(Fraction(2 * x + 1, 2) for x in abc)
    assert m["d"] == d
    assert m["prr"] == prr and m["ror"] == ror and m["chi2"] == chi2_num / chi2_den
    # IC95 de Woolf, recalculado en float aparte.
    se = math.sqrt(sum(1 / float(m[k]) for k in "abcd"))
    for clave, signo in (("ror_ic_inf", -1), ("ror_ic_sup", 1)):
        assert math.isclose(float(m[clave]), math.exp(math.log(float(ror)) + signo * 1.96 * se), rel_tol=1e-12)
    assert m["es_senal"] and m["ror_significativo"]


def test_interruptor_d_corregida():
    # d corregida = d real + 0,5: en S2, 1025 + 0,5. El χ² sigue con N.
    m = esp.medidas(1030, 3, 1, 1, U, d_corregida=True)
    assert m["d"] == Fraction(2051, 2)
    a, b, c, d = (m[k] for k in "abcd")
    assert m["chi2"] == 1030 * (a * d - b * c) ** 2 / ((a + b) * (c + d) * (a + c) * (b + d))


# --- Cálculo independiente y falsación (paso 4) -----------------------------------

def test_calculo_independiente_da_el_esperado():
    obtenido = ind.proyectar(ind.calcular(MUESTRA))
    esperado = ind.proyectar(_esperado())
    assert esperado["d_corregida"] is False and obtenido["d_corregida"] is False
    distintas = ind.diferencias(obtenido, esperado, config.REFERENCIA_RTOL)
    assert not distintas, f"el cálculo en pandas no da las cifras de la muestra del esperado: {distintas[:20]}"


# Resolución declarada en el LEEME («Resolución declarada»): ±0,5 % en PRR, χ² e IC.
RESOLUCION = 0.005
ALFA, BETA, IOTA = "farmaco alfa | reaccion alfa", "farmaco beta | reaccion beta", "farmaco iota | reaccion iota"
FILAS = ("oro", "senales_prr_ror", "filas")
TOTAL = ("oro", "senales_prr_ror")


def _par(letra):
    return f"farmaco {letra} | reaccion {letra}"


# (id, reglas, ruta de la cifra que mueve, antes, después). None: la ruta no existe.
# La tabla «Mutaciones» del LEEME lleva el fichero y la regla que modela cada una.
MUTACIONES = [
    ("prr+", {"prr_min": config.SENAL_PRR_MIN * (1 + RESOLUCION)}, FILAS + (_par("lambda"), "es_senal"), True, False),
    ("prr-", {"prr_min": config.SENAL_PRR_MIN * (1 - RESOLUCION)}, FILAS + (_par("mu"), "es_senal"), False, True),
    ("chi2+", {"chi2_min": config.SENAL_CHI2_MIN * (1 + RESOLUCION)}, FILAS + (_par("nu"), "es_senal"), True, False),
    ("chi2-", {"chi2_min": config.SENAL_CHI2_MIN * (1 - RESOLUCION)}, FILAS + (_par("xi"), "es_senal"), False, True),
    ("ic+", {"ror_ic_inf_umbral": config.SENAL_ROR_IC_INF_UMBRAL * (1 + RESOLUCION)},
     FILAS + (_par("omicron"), "ror_significativo"), True, False),
    ("ic-", {"ror_ic_inf_umbral": config.SENAL_ROR_IC_INF_UMBRAL * (1 - RESOLUCION)},
     FILAS + (_par("pi"), "ror_significativo"), False, True),
    ("casos_min+1", {"casos_min": config.SENAL_CASOS_MIN + 1}, TOTAL + ("combinaciones",), 14, 9),
    ("casos_min-1", {"casos_min": config.SENAL_CASOS_MIN - 1}, TOTAL + ("combinaciones",), 14, 16),
    ("sin_correccion", {"correccion": 0.0}, FILAS + (IOTA, "ror_significativo"), True, False),
    ("d_corregida", {"d_corregida": True}, FILAS + (BETA, "d"), 1024.0, 1025.5),
    ("chi2_n_mas_medio", {"chi2_n_extra": 0.5}, FILAS + (BETA, "chi2"), 502.592989, 502.836960),
    ("chi2_yates", {"yates": True}, FILAS + (_par("nu"), "es_senal"), True, False),
    ("n_demo_curado", {"n_base": "demo"}, TOTAL + ("n",), 1030, 1039),
    ("contar_filas", {"contar": "filas"}, FILAS + (ALFA, "a"), 10.5, 13.5),
    ("todos_los_roles", {"roles": ("PS", "SS", "C", "I", "UNK")}, FILAS + (_par("rho"), "a"), None, 4.5),
    ("sin_deduplicar", {"deduplicar": False}, TOTAL + ("n",), 1030, 1033),
    ("caseversion_texto", {"caseversion_texto": True}, FILAS + (ALFA, "a"), 10.5, 9.5),
    ("sin_alinear", {"alinear": False}, FILAS + (_par("theta"), "a"), None, 3.5),
    ("sin_parentesis", {"quitar_parentesis": False}, FILAS + (ALFA, "a"), 10.5, 8.5),
    ("pt_sin_minusculas", {"pt_minusculas": False}, FILAS + ("farmaco alfa | REACCION ALFA", "a"), None, 8.5),
    ("trimestres_recodificados_vacio", {"trimestres_recodificados": []},
     ("plata", "demo_geo", "geo_analizable", "true"), 517, 1039),
]


def _en(arbol, ruta):
    for clave in ruta:
        if not isinstance(arbol, dict) or clave not in arbol:
            return None
        arbol = arbol[clave]
    return arbol


def _igual(valor, objetivo):
    if isinstance(objetivo, float) and not isinstance(valor, bool) and isinstance(valor, (int, float)):
        return math.isclose(valor, objetivo, rel_tol=1e-6)
    return type(valor) is type(objetivo) and valor == objetivo


def test_mutaciones_cubren_el_leeme():
    texto = (RAIZ / "tests" / "referencia" / "LEEME.md").read_text(encoding="utf-8")
    bloque = texto.split("<!-- referencia:mutaciones:inicio -->", 1)[1].split("<!-- referencia:mutaciones:fin -->", 1)[0]
    ids = re.findall(r"^\| `([a-z0-9_+\-]+)` \|", bloque, re.M)
    assert ids == [m[0] for m in MUTACIONES]


@pytest.mark.parametrize("ident,reglas,ruta,antes,despues", MUTACIONES, ids=[m[0] for m in MUTACIONES])
def test_la_muestra_detecta_cada_cambio(ident, reglas, ruta, antes, despues):
    esperado = ind.proyectar(_esperado())
    mutado = ind.proyectar(ind.calcular(MUESTRA, **reglas))
    # La cifra declarada tiene el valor del esperado y la mutación la mueve.
    assert _igual(_en(esperado, ruta), antes) if antes is not None else _en(esperado, ruta) is None
    assert _igual(_en(mutado, ruta), despues), f"{ident}: {'.'.join(ruta)} = {_en(mutado, ruta)}"
    cifras = [r for r in ind.diferencias(mutado, esperado, config.REFERENCIA_RTOL)
              if not r.startswith(("umbrales", "d_corregida", "fallos_fijados.d_menos_1.d_corregida"))]
    assert cifras, f"{ident}: la mutación no mueve ninguna cifra de la muestra"


PROHIBIDOS = {"src", "pyspark", "scripts", "generar_muestra", "calcular_esperado", "calculo_independiente",
              "importlib", "delta", "deltalake"}


@pytest.mark.parametrize("ruta", [GENERADOR, CALCULO, INDEPENDIENTE], ids=lambda r: r.name)
def test_oraculos_no_importan_el_pipeline(ruta):
    arbol = ast.parse(ruta.read_text(encoding="utf-8"))
    modulos = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            modulos |= {a.name.split(".")[0] for a in nodo.names}
        elif isinstance(nodo, ast.ImportFrom):
            assert nodo.level == 0, f"{ruta.name}: import relativo"
            modulos.add((nodo.module or "").split(".")[0])
        elif isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name):
            assert nodo.func.id not in ("__import__", "exec", "eval"), f"{ruta.name}: {nodo.func.id}"
    assert not modulos & PROHIBIDOS, modulos & PROHIBIDOS
    permitidos = set(sys.stdlib_module_names) | ({"pandas", "numpy"} if ruta == INDEPENDIENTE else set())
    assert modulos <= permitidos, modulos - permitidos
