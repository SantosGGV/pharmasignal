"""
Prueba de referencia (0.5), parte rápida: la muestra sintética de
tests/referencia/muestra es la que da su generador, es solo ASCII con nombres
inventados y no repite (caseid, caseversion) en DEMO entre trimestres salvo un empate
declarado (1.0), y lleva las listas de casos eliminados y, desde la 1.1, un diccionario
de equivalencias sintético con el formato de src/ingesta/fuentes/equivalencias.py; y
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
    esperados |= {f"faers_ascii_{q}/{carpeta}/{nombre}" for q, (carpeta, nombre, _) in gen.ELIMINADOS.items()}
    # 1.1: el diccionario sintético de equivalencias.
    esperados |= {f"{gen.DICCIONARIO_CARPETA}/{n}" for n in
                  [f"equivalencias_{h}.tsv" for h in "0123456789abcdef"] + ["unidades.tsv", "meta.json"]}
    assert set(ficheros) == esperados
    disco = _en_disco()
    assert set(disco) == esperados, "sobran o faltan ficheros en la muestra"
    distintos = sorted(r for r in esperados if disco[r] != ficheros[r])
    assert not distintos, f"regenera la muestra con generar_muestra.py: {distintos}"
    assert all(len(c) <= 1024 * 1024 for c in disco.values())


def test_muestra_solo_ascii_y_nombres_inventados():
    imprimible = re.compile(rb"^[\x20-\x7e]*$")
    disco = _en_disco()
    diccionario = f"{gen.DICCIONARIO_CARPETA}/"
    con_tabulador = []
    for ruta, contenido in disco.items():
        if "/ASCII/" not in ruta:
            continue  # las listas de eliminados y el diccionario, abajo
        tabla = ruta.rsplit("/", 1)[1][:4]
        fin = gen.FIN_DE_LINEA[tabla].encode()
        lineas = contenido.split(fin)
        assert lineas[-1] == b"", ruta
        for linea in lineas[:-1]:
            # 1.1: un solo drugname empieza por un tabulador (recorte final de R6).
            if b"$\tFarmaco Alfa$" in linea:
                con_tabulador.append(ruta)
                linea = linea.replace(b"$\tFarmaco Alfa$", b"$Farmaco Alfa$")
            assert imprimible.match(linea), f"{ruta}: carácter fuera del ASCII imprimible"
    assert con_tabulador == ["faers_ascii_2025q3/ASCII/DRUG25Q3.txt"]
    # Listas de eliminados: solo cifras, espacios, tabuladores y fin de línea.
    for ruta, contenido in disco.items():
        if "/ASCII/" not in ruta and not ruta.startswith(diccionario):
            assert re.fullmatch(rb"[0-9 \t\r\n]*", contenido), ruta
    # Diccionario (1.1): ASCII imprimible, tabulador y LF; sin claves en claro, solo huellas.
    for ruta, contenido in disco.items():
        if ruta.startswith(diccionario):
            assert re.fullmatch(rb"[\x20-\x7e\t\n]*", contenido), ruta
            if "/equivalencias_" in ruta:
                assert not re.search(rb"farmaco|principio", contenido), ruta
    # Fármacos «FARMACO …», reacciones «REACCION …» e indicaciones «INDICACION …»;
    # vacíos o sin nombre solo donde el diseño los pide.
    def solo_nombre(valor):
        return re.sub(r"\(.*?\)|[.,;\-(]", " ", valor).split()

    for fila in gen.leer(disco, "DRUG"):
        palabras = solo_nombre(fila["drugname"])
        assert not palabras or palabras[0].upper() == "FARMACO", fila["drugname"]
        # 1.1: prod_ai vacío o con componentes «PRINCIPIO …» (entre comillas simples, en
        # cualquier caja o vacíos); nunca con la comilla doble, que Spark leería como entrecomillado.
        assert '"' not in fila["prod_ai"]
        for parte in fila["prod_ai"].split("\\"):
            palabras = parte.strip(" '").split()
            assert not palabras or palabras[0].upper() == "PRINCIPIO", fila["prod_ai"]
    for tabla, columna, prefijo in (("REAC", "pt", "REACCION"), ("INDI", "indi_pt", "INDICACION")):
        for fila in gen.leer(disco, tabla):
            palabras = fila[columna].split()
            assert not palabras or palabras[0].upper() == prefijo, fila[columna]
    # Sin texto libre en DEMO: fabricante, autorización y bibliografía, vacíos.
    for fila in gen.leer(disco, "DEMO"):
        for columna in ("auth_num", "mfr_num", "mfr_sndr", "lit_ref"):
            assert fila[columna] == ""


def test_caseid_caseversion_unico_en_demo_salvo_el_empate_declarado():
    # Desde la 1.0 hay un empate de caseversion entre dos trimestres (mismo caseid,
    # caseversion y primaryid), a propósito; ningún otro (caseid, caseversion) se repite.
    filas = gen.leer(_en_disco(), "DEMO")
    claves = [(f["caseid"], f["caseversion"]) for f in filas]
    repetidas = {c for c in claves if claves.count(c) > 1}
    assert len(repetidas) == 1 and claves.count(next(iter(repetidas))) == 2
    for f in filas:
        assert f["primaryid"] == f["caseid"] + f["caseversion"]
    ids = [f["primaryid"] for f in filas]
    assert len(ids) - len(set(ids)) == 1
    empate = [f for f in filas if (f["caseid"], f["caseversion"]) in repetidas]
    assert {f["trimestre"] for f in empate} == set(gen.TRIMESTRES)


def test_listas_de_eliminados_cubren_los_casos_del_dictamen():
    disco = _en_disco()
    # Dos grafías de carpeta y dos formatos de nombre, con CRLF y LF.
    rutas = sorted(r for r in disco if r.startswith("faers_ascii_") and "/ASCII/" not in r)
    assert [r.split("/")[1] for r in rutas] == ["DELETED", "Deleted"]
    assert [r.split("/")[2] for r in rutas] == ["DELETE25Q2.txt", "ADR25Q3DeletedCases.txt"]
    q2, q3 = (disco[r] for r in rutas)
    assert b"\r\n" in q2 and b"\r" not in q3.replace(b"\r\n", b"")
    assert q2.startswith(b" \r\n") and q3.startswith(b"   \n")      # primera línea de espacios
    assert b"\r\n\r\n" in q2 and b"\n\n" in q3                          # línea vacía
    assert b"\t\n" in q3                                              # id con tabulador
    validos, vacias = gen.leer_eliminados(disco)
    assert any(len(i) == 7 for i in validos) and vacias == 4
    demo = gen.leer(disco, "DEMO")
    por_caso = {}
    for f in demo:
        por_caso.setdefault(f["caseid"], []).append(f["trimestre"])
    con_demo = {i for i in validos if i in por_caso}
    assert len(con_demo) == 4 and len(set(validos) - con_demo) == 1   # con y sin DEMO
    reaparecidos = [i for i in con_demo if max(por_caso[i]) > min(validos[i])]
    assert len(reaparecidos) == 1                                        # DEMO posterior a su lista
    assert any(len(por_caso[i]) == 2 for i in con_demo)                  # eliminado con dos versiones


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
                          "ror_ic_inf_umbral": config.SENAL_ROR_IC_INF_UMBRAL,
                          "ic025_umbral": config.SENAL_IC025_UMBRAL}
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


def test_esperado_aplica_las_decisiones_del_dictamen_de_la_1_0():
    e = _esperado()
    el = e["eliminados"]
    # Listas: 6 líneas con id y 4 descartadas (vacías o de espacios); 5 caseid, 4 con DEMO y 1 sin.
    assert (el["filas_deleted"], el["lineas_descartadas_vacias"], el["invalidas"]) == (6, 4, 0)
    assert (el["caseid_distintos"], el["caseid_con_demo"], el["caseid_sin_demo"], el["reaparecidos"]) == (5, 4, 1, 1)
    assert e["bronce"]["deleted"] == {"filas": 6, "por_trimestre_lista": [["2025q2", 2], ["2025q3", 4]]}
    # Exclusión del caseid en todas sus versiones: 5 filas de DEMO y 4 casos menos.
    assert el["filas_demo_excluidas"] == 5
    assert el["casos_antes_de_excluir"] - el["casos_despues_de_excluir"] == el["casos_excluidos"] == 4
    assert e["plata"]["demo_curado"]["caseid_distintos"] == el["casos_despues_de_excluir"]
    # HR con 8760 horas por año (36 horas) y edad sin unidad que queda nula.
    demo = e["plata"]["demo_curado"]
    assert demo["age_hr_convertidas"] > 0 and demo["age_con_edad_sin_unidad"] > 0
    assert [36 / 8760, 1] in [[v, n] for v, n in demo["age_years"] if v == 36 / 8760]
    # Los eliminados no entran en N ni mueven a ALFA (a = 13,5 desde la 1.1; 10,5 en la 1.0).
    o = e["oro"]["senales_prr_ror"]
    assert o["n"] == gen.N_OBJETIVO
    alfa = next(f for f in o["filas"] if f["caso"] == "S1")
    assert alfa["a"] == 13.5


def test_esperado_por_principio_activo():
    """PA5 (1.1, paso 7): misma N, las 15 combinaciones por grafía como grafías sin principio
    activo con las mismas cifras y una más, PU, calculada a mano en el LEEME."""
    e = _esperado()["oro"]
    prr, pa = e["senales_prr_ror"], e["senales_principio_activo"]
    assert pa["n"] == prr["n"] == gen.N_OBJETIVO
    assert pa["combinaciones"] == prr["combinaciones"] + 1 == len(pa["filas"])
    assert (pa["senales"], pa["ror_significativas"], pa["senal_y_ror"], pa["ic_significativas"]) == (
        prr["senales"] + 1, prr["ror_significativas"] + 1, prr["senal_y_ror"] + 1, prr["ic_significativas"] + 1)
    medidas = ("a", "b", "c", "d", "prr", "ror", "ror_ic_inf", "ror_ic_sup", "chi2", "es_senal",
               "ror_significativo", "ic", "ic025", "ic_significativo")
    por_grafia = {(f["drugname_norm"], f["pt_norm"]): {k: f[k] for k in ("caso",) + medidas} for f in prr["filas"]}
    sin_pa = {(f["unidad"], f["pt_norm"]): {k: f[k] for k in ("caso",) + medidas}
              for f in pa["filas"] if f["unidad_tipo"] == "sin_pa"}
    assert sin_pa == por_grafia
    [pu] = [f for f in pa["filas"] if f["unidad_tipo"] == "principio_activo"]
    assert (pu["caso"], pu["unidad"], pu["rxcui_pa"], pu["pt_norm"]) == \
        ("PU", "principio uno", "990001", "reaccion pa uno")
    assert all(f["rxcui_pa"] is None for f in pa["filas"] if f["unidad_tipo"] == "sin_pa")
    # A mano (LEEME, «Oro por principio activo»): reales 5, 2, 0 y 1023; corregidas 5,5, 2,5,
    # 0,5 y 1022. PRR = (5,5 / 8) / (0,5 / 1022,5) = 1405,9375; ROR = 5621 / 1,25 = 4496,8;
    # χ² = 1030 · 5619,75² / (8 · 1022,5 · 6 · 1024,5).
    assert (pu["a"], pu["b"], pu["c"], pu["d"]) == (5.5, 2.5, 0.5, 1022.0)
    assert pu["prr"] == 1405.9375 and pu["ror"] == pytest.approx(4496.8, rel=1e-12)
    assert pu["chi2"] == pytest.approx(1030 * 5619.75 ** 2 / (8 * 1022.5 * 6 * 1024.5), rel=1e-12)
    se = math.sqrt(1 / 5.5 + 1 / 2.5 + 1 / 0.5 + 1 / 1022)
    assert pu["ror_ic_inf"] == pytest.approx(4496.8 * math.exp(-1.96 * se), rel=1e-12)
    assert pu["es_senal"] is True and pu["ror_significativo"] is True
    # D2: ni el principio activo «farmaco colision» ni la grafía del mismo nombre llegan a a = 3.
    assert not [f for f in pa["filas"] if f["unidad"] == "farmaco colision"]
    # Revisión de método de la 1.1: «principio uno» con 990001 (T3, T4) y con 990003 (T5, T6)
    # son dos unidades con a = 2 en «reaccion pa tres»; fundidas tendrían a = 4 y entrarían.
    assert not [f for f in pa["filas"] if f["pt_norm"] == "reaccion pa tres"]


def test_esperado_bcpnn_del_par_i0():
    """1.4 (dictamen previo, §6): el par I0± con los valores del oráculo en Decimal del
    generador, que el revisor de método verificó después con mpmath y scipy (error 0,0), con
    tolerancia absoluta (cruzan el cero), y el mismo es_senal en los dos."""
    filas = {f["drugname_norm"]: f for f in _esperado()["oro"]["senales_prr_ror"]["filas"]}
    aleph, gimel = filas["farmaco aleph"], filas["farmaco gimel"]
    assert aleph["ic"] == pytest.approx(1.3852505769, abs=1e-9)
    assert aleph["ic025"] == pytest.approx(0.00926161085, abs=1e-9)
    assert gimel["ic"] == pytest.approx(1.3673495170, abs=1e-9)
    assert gimel["ic025"] == pytest.approx(-0.00863944910, abs=1e-9)
    assert (aleph["ic_significativo"], gimel["ic_significativo"]) == (True, False)
    assert aleph["es_senal"] == gimel["es_senal"] and aleph["ror_significativo"] == gimel["ror_significativo"]
    # Bandas del dictamen y ninguna otra combinación a menos de 0,05 de cero.
    assert 0.005 <= aleph["ic025"] <= 0.020 and -0.020 <= gimel["ic025"] <= -0.005
    otras = [f for k, f in filas.items() if k not in ("farmaco aleph", "farmaco gimel")]
    assert min(abs(f["ic025"]) for f in otras) > 0.05
    # El IC usa las casillas reales: a guardada − 0,5 es O; E = (a + b)(a + c) / N reales.
    e = (6 + 26) * (6 + 58) / 1030
    assert aleph["ic"] == pytest.approx(math.log2(6.5 / (e + 0.5)), abs=1e-12)


def test_cruce_bcpnn_y_prr_del_esperado():
    """1.4: recuentos BCPNN y cruce con el criterio PRR coherentes con las filas (§4.4 del
    dictamen: MU es IC+ sin señal PRR; EPSILON y NU, señal PRR con IC−; y GIMEL)."""
    for tabla in ("senales_prr_ror", "senales_principio_activo"):
        o = _esperado()["oro"][tabla]
        assert o["ic_significativas"] == sum(f["ic_significativo"] for f in o["filas"])
        assert sum(o["cruce_ic_prr"].values()) == o["combinaciones"]
        assert o["cruce_ic_prr"]["senal_e_ic"] + o["cruce_ic_prr"]["senal_sin_ic"] == o["senales"]
    filas = {f["caso"]: f for f in _esperado()["oro"]["senales_prr_ror"]["filas"]}
    assert {c for c, f in filas.items() if f["ic_significativo"] and not f["es_senal"]} == {"P−"}
    assert {c for c, f in filas.items() if f["es_senal"] and not f["ic_significativo"]} == {"S5", "X+", "I0−"}


@pytest.mark.parametrize("o", [3, 4, 6, 11, 13, 24])
def test_delta_por_los_tres_caminos_de_los_oraculos(o):
    """1.4: δ(O) de las `a` de la muestra por los tres caminos (Decimal por Newton, Decimal por
    bisección en el generador y forma cerrada en float del modelo en pandas), a ≤ 1e-9."""
    decimal = float(esp.delta_ic025(o))
    assert float(gen.delta_exacta(o)) == pytest.approx(decimal, abs=1e-9)
    assert ind.delta_ic025(o) == pytest.approx(decimal, abs=1e-9)


def test_esperado_aplica_el_dictamen_de_la_1_1():
    e = _esperado()
    drug = e["plata"]["drug_curado"]
    # R2, R5 y R6: las variantes de ALFA son una sola clave, sin espacio, guion ni paréntesis
    # abierto al final; ningún drugname_norm acaba en algo que no es letra ni número, salvo lo que
    # protege R5 revisada (dictamen final de la 1.1, 5a): un «%» tras un dígito o un cierre con
    # su apertura antes. Los nueve nombres de NOMBRES_R5 (generar_muestra.py) lo ejercitan.
    nombres = [v for v, _ in drug["drugname_norm"]]
    assert not [x for x in nombres if x != x.strip(" ") or not x[-1].isalnum()
                and not (x[-1] == "%" and x[:-1].rstrip(" ")[-1:].isdigit())
                and not (x[-1] in "]}^" and {"]": "[", "}": "{", "^": "^"}[x[-1]] in x[:-1])]
    assert {v: n for v, n in drug["drugname_norm"] if v.startswith("farmaco r5")} == {
        "farmaco r5 0.05 %": 1, "farmaco r5 [mesalazina]": 2, "farmaco r5 bondil": 1,
        "farmaco r5 cierre": 1, "farmaco r5 gel, 0.1%": 1, "farmaco r5 inj. 50mg ^nk^": 1,
        "farmaco r5 solo": 1, "farmaco r5 tab 5mg tab": 1}
    assert [n for v, n in drug["drugname_norm"] if v.startswith("farmaco alfa")] == [18]
    alfa = next(f for f in e["oro"]["senales_prr_ror"]["filas"] if f["caso"] == "S1")
    assert (alfa["a"], alfa["b"], alfa["c"]) == (13.5, 4.5, 1.5)
    # PA1-PA4: todos los orígenes del dictamen están en la muestra, y solo ellos.
    assert [v for v, _ in drug["pa_origen"]] == sorted(esp.ORIGENES)
    assert dict(map(tuple, drug["pa_origen"])) == {"ambiguo": 2, "conflicto": 1, "nombre": 6,
                                                  "nombre_sin_forma": 1, "prod_ai": 9, "sin_pa": 1034}
    # Sin principio activo, rxcui_pa y principio_activo nulos; con él, los dos informados.
    con_pa = sum(n for v, n in drug["pa_origen"] if v not in ("ambiguo", "sin_pa"))
    assert drug["rxcui_pa"][0] == [None, drug["filas"] - con_pa]
    assert drug["principio_activo"][0] == [None, drug["filas"] - con_pa]
    # La combinación, con sus IN ordenados; el conflicto, con el principio activo de prod_ai.
    casos = {tuple(k[:3]): k[3:] for k, _ in drug["pa_casos"]}
    assert casos[("PS", "farmaco desconocido dos", "principio dos\\principio uno")] == \
        ["prod_ai", "990012", "principio dos / principio uno"]
    assert casos[("PS", "farmaco marca dos", "principio uno")] == ["conflicto", "990001", "principio uno"]
    # D2: el nombre sin principio activo que se llama como uno real sigue sin él.
    assert casos[("PS", "farmaco colision", None)] == ["sin_pa", None, None]
    # La 1.1 corrige los dos fallos de drugname_norm: ya no se fijan.
    assert {f["id"] for f in e["fallos_fijados"]}.isdisjoint({"drugname_espacio_final", "puntuacion_final"})


# R2-R6 (1.1) con valores a mano, en los dos oráculos: casos límite del dictamen (D7).
NOMBRES_A_MANO = [
    ("FARMACO ALFA (50 MG", "farmaco alfa"),          # R2: paréntesis sin cerrar
    ("FARMACO ALFA-", "farmaco alfa"),                # R5: guion final
    ("FARMACO ALFA .", "farmaco alfa"),               # R5 y R6: espacio y punto
    ("\tFarmaco Alfa", "farmaco alfa"),               # R6: recorte final tras colapsar
    ("(50 MG", "(50 mg"),                             # R2: no queda texto antes, no se toca
    ("  (50 MG", "(50 mg"),                           # R2: solo espacios antes, tampoco
    ("((A", "((a"),                                   # R2: el primer «(» sin cerrar está al principio
    ("FARMACO X (A) (B", "farmaco x"),                # R2: el cerrado primero, luego el abierto
    ("FARMACO X (A (B) C", "farmaco x c"),            # R2: «(A (B)» es un paréntesis cerrado
    ("FARMACO X) Y", "farmaco x) y"),                 # R5: solo la cola
    ("FARMACO 5%", "farmaco 5%"),                     # R5 revisada: el «%» tras un dígito se conserva
    ("FARMACO X%", "farmaco x"),                      # R5: un «%» sin dígito antes se quita
    ("FARMACO_", "farmaco"),                          # R5: el guion bajo no es letra ni número
    ("FARMACO  X\t Y ;", "farmaco x y"),              # R6: tramos de espacios en el interior
    # R5 revisada (dictamen final de la 1.1, 5a): lo protegido se conserva y el resto de la cola se quita.
    ("adapalene gel, 0.1%", "adapalene gel, 0.1%"),
    ("x 0.05 %", "x 0.05 %"),                         # con un espacio entre el dígito y el «%»
    ("salofalk [mesalazine]", "salofalk [mesalazine]"),
    ("carboplatin inj. 50mg ^nk^", "carboplatin inj. 50mg ^nk^"),
    ("x [y].", "x [y]"),                              # se conserva el cierre y se quita el punto
    ("x]", "x"),                                      # cierre sin apertura
    ("x%", "x"),
    ("warfarin 5mg tab)", "warfarin 5mg tab"),
    ("bondil?", "bondil"),
    ("x {y}", "x {y}"), ("x {y", "x {y"), ("x }", "x"),
    ("x 5%]", "x 5%"),                                # el «]» sin «[» antes se quita, el «%» tras dígito no
    ("[x 5%]", "[x 5%]"),
    ("x 5%%", "x 5%"),                                # solo el primer «%» sigue a un dígito
    ("x ^y", "x ^y"),                                 # el «^» abierto acaba en letra: no hay cola
    ("x ^", "x"),                                     # un «^» sin otro antes se quita
    ("-(", None),                                     # solo signos: vacío (lo descarta R7)
    (".", None), ("(10 MG).", None), ("   ", None),
]


@pytest.mark.parametrize("nombre,norma", NOMBRES_A_MANO, ids=[repr(n) for n, _ in NOMBRES_A_MANO])
def test_drugname_norm_a_mano(nombre, norma):
    import pandas as pd
    norma = norma or ""
    assert esp.drugname_norm(nombre) == norma
    assert ind._drugname_norm(pd.Series([nombre], dtype=object), ind.REGLAS).iloc[0] == norma
    # Idempotentes (dictamen de la 1.1, D7).
    assert esp.drugname_norm(norma) == norma


PROD_AI_A_MANO = [
    (" Principio  Uno ", "principio uno"),
    ("'PRINCIPIO DOS'", "principio dos"),
    ('"\u201cPrincipio Dos\u201d"', "principio dos"),
    ("principio dos\\PRINCIPIO UNO\\ \\Principio Uno", "principio dos\\principio uno"),
    ("B\\A", "a\\b"),
    ("\\", None), ("   ", None), ("''", None), (None, None),
    ("A\x01B", None),                                 # carácter de control: clave nula
    ("A" * 200, "a" * 200), ("A" * 201, None),        # tope de 200 caracteres, incluido
    ("B" * 99 + "\\" + "A" * 100, "a" * 100 + "\\" + "b" * 99),  # combinación de 200 justos, ordenada
    ("B" * 100 + "\\" + "A" * 100, None),           # 201 con el separador: nula
]


@pytest.mark.parametrize("prod_ai,norma", PROD_AI_A_MANO, ids=[repr(p)[:40] for p, _ in PROD_AI_A_MANO])
def test_prod_ai_norm_a_mano(prod_ai, norma):
    import pandas as pd
    assert esp.prod_ai_norm(prod_ai) == norma
    assert ind._prod_ai_norm(pd.Series([prod_ai], dtype=object), ind.REGLAS).iloc[0] == norma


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
U = {"prr_min": Fraction(2), "casos_min": 3, "chi2_min": Fraction(4), "ror_ic_inf_umbral": Fraction(1),
     "ic025_umbral": Fraction(0)}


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
PA_ORIGEN = ("plata", "drug_curado", "pa_origen")
FILAS_PA = ("oro", "senales_principio_activo", "filas")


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
    ("casos_min+1", {"casos_min": config.SENAL_CASOS_MIN + 1}, TOTAL + ("combinaciones",), 17, 11),
    ("casos_min-1", {"casos_min": config.SENAL_CASOS_MIN - 1}, TOTAL + ("combinaciones",), 17, 22),
    ("sin_correccion", {"correccion": 0.0}, FILAS + (IOTA, "ror_significativo"), True, False),
    ("d_corregida", {"d_corregida": True}, FILAS + (BETA, "d"), 1024.0, 1025.5),
    ("chi2_n_mas_medio", {"chi2_n_extra": 0.5}, FILAS + (BETA, "chi2"), 502.592989, 502.836960),
    ("chi2_yates", {"yates": True}, FILAS + (_par("nu"), "es_senal"), True, False),
    ("n_demo_curado", {"n_base": "demo"}, TOTAL + ("n",), 1030, 1039),
    ("contar_filas", {"contar": "filas"}, FILAS + (ALFA, "a"), 13.5, 16.5),
    ("todos_los_roles", {"roles": ("PS", "SS", "C", "I", "UNK")}, FILAS + (_par("rho"), "a"), None, 4.5),
    ("sin_deduplicar", {"deduplicar": False}, TOTAL + ("n",), 1030, 1033),
    ("caseversion_texto", {"caseversion_texto": True}, FILAS + (ALFA, "a"), 13.5, 12.5),
    ("sin_alinear", {"alinear": False}, FILAS + (_par("theta"), "a"), None, 3.5),
    ("sin_parentesis", {"quitar_parentesis": False}, FILAS + (ALFA, "a"), 13.5, 11.5),
    ("pt_sin_minusculas", {"pt_minusculas": False}, FILAS + ("farmaco alfa | REACCION ALFA", "a"), None, 11.5),
    ("trimestres_recodificados_vacio", {"trimestres_recodificados": []},
     ("plata", "demo_geo", "geo_analizable", "true"), 517, 1039),
    # 1.0: reglas del dictamen previo. El esperado ya las aplica; con la regla al revés cambian estas cifras.
    ("sin_eliminados", {"excluir_eliminados": False}, TOTAL + ("n",), 1030, 1034),
    ("hr_sin_convertir", {"hr_a_anos": False}, ("plata", "demo_curado", "age_hr_convertidas"), 59, 0),
    ("horas_8766", {"horas_por_anio": 8766.0},
     ("plata", "demo_curado", "age_years", "0.00410958904109589"), 1, None),
    ("empate_trimestre_asc", {"desempate_trimestre": "asc"},
     ("plata", "demo_curado", "reporter_country", '"DE"'), 71, 70),
    # 1.1: R2, R5 y R6 corregidas (dictamen previo de la 1.1, D7). Con cada regla de la 1.0,
    # una variante de ALFA vuelve a ser otro fármaco.
    ("r2_sin_cerrar", {"parentesis_sin_cerrar": False}, FILAS + (ALFA, "a"), 13.5, 12.5),
    ("r5_puntuacion_1_0", {"cola_no_alfanumerica": False}, FILAS + (ALFA, "a"), 13.5, 12.5),
    ("r6_sin_recorte_final", {"recorte_final": False}, FILAS + (ALFA, "a"), 13.5, 12.5),
    # 1.1: R8 y la cascada PA1-PA4 (D2, D3 y D4).
    ("prod_ai_sin_ordenar", {"prod_ai_ordenar": False}, PA_ORIGEN + ('"sin_pa"',), 1034, 1035),
    ("prod_ai_con_comillas", {"prod_ai_comillas": False}, PA_ORIGEN + ('"nombre"',), 6, 7),
    ("prod_ai_sin_tope", {"prod_ai_max": None}, ("plata", "drug_curado", "prod_ai_norm", "null"), 1040, 1039),
    ("nombre_antes_que_prod_ai", {"nombre_primero": True},
     ("plata", "drug_curado", "principio_activo", '"principio dos"'), 3, 4),
    ("combinacion_por_partes", {"combinacion_todo_o_nada": False}, PA_ORIGEN + ('"sin_pa"',), 1034, 1033),
    ("ambiguo_como_sin_pa", {"marcar_ambiguo": False}, PA_ORIGEN + ('"ambiguo"',), 2, None),
    ("ambiguo_corta_la_cascada", {"ambiguo_sigue": False}, PA_ORIGEN + ('"ambiguo"',), 2, 3),
    ("conflicto_sin_marcar", {"marcar_conflicto": False}, PA_ORIGEN + ('"conflicto"',), 1, None),
    ("pa_solo_ps", {"pa_roles": ("PS",)}, PA_ORIGEN + ('"prod_ai"',), 9, 8),
    ("campos_mezclados", {"campo_separado": False}, PA_ORIGEN + ('"conflicto"',), 1, 2),
    # 1.1, paso 7: PA5, la tabla de oro por principio activo (D2 y amenaza 5).
    ("contar_filas_pa", {"contar": "filas"},
     FILAS_PA + ("principio_activo: principio uno (990001) | reaccion pa uno", "a"), 5.5, 6.5),
    ("unidad_sin_tipo", {"unidad_con_tipo": False},
     FILAS_PA + ("sin_pa: farmaco colision | reaccion pa cuatro", "a"), None, 4.5),
    # Revisión de método de la 1.1: dos RxCUI con el mismo nombre (990001 y 990003) se funden.
    ("unidad_sin_rxcui", {"unidad_con_rxcui": False},
     FILAS_PA + ("principio_activo: principio uno | reaccion pa tres", "a"), None, 4.5),
    # 1.4: BCPNN (D9 y §6 del dictamen previo de la 1.4). El par I0± (ALEPH y GIMEL) cae a ±0,009
    # de cero; el umbral se mueve ±0,025 y voltea un miembro.
    ("ic025+", {"ic025_umbral": config.SENAL_IC025_UMBRAL + 0.025},
     FILAS + (_par("aleph"), "ic_significativo"), True, False),
    ("ic025-", {"ic025_umbral": config.SENAL_IC025_UMBRAL - 0.025},
     FILAS + (_par("gimel"), "ic_significativo"), False, True),
    ("ic_sin_contraccion", {"ic_alfa": 0.0}, FILAS + (_par("gimel"), "ic_significativo"), False, True),
    ("ic_celdas_corregidas", {"ic_celdas_corregidas": True},
     FILAS + (_par("gimel"), "ic_significativo"), False, True),
    ("ic025_aproximado", {"ic025_ecuacion_13": True}, FILAS + (_par("aleph"), "ic_significativo"), True, False),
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
    if despues is None:
        assert _en(mutado, ruta) is None, f"{ident}: {'.'.join(ruta)} = {_en(mutado, ruta)}"
    else:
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


def test_el_divisor_de_hr_de_los_dos_oraculos_es_el_de_config():
    """Los oráculos llevan 8760 a mano (no leen config.toml ni importan src/): aquí se
    comprueba que coincide con [curacion] horas_por_anio, que usa curar_demo.py (1.0)."""
    assert esp.HORAS_POR_ANIO == config.CURACION_HORAS_POR_ANIO
    assert ind.FACTOR_EDAD["HR"] == ("/", float(config.CURACION_HORAS_POR_ANIO))
    assert ind.REGLAS["horas_por_anio"] == float(config.CURACION_HORAS_POR_ANIO)


def test_las_constantes_de_la_1_1_de_los_oraculos_son_las_de_config():
    """Los oráculos llevan a mano el tope de prod_ai_norm (200) y el generador el largo de la
    huella (16) y la palabra de forma de U2 («tablet»); manda [rxnorm] de config.toml."""
    assert esp.CLAVE_MAX_CARACTERES == ind.CLAVE_MAX_CARACTERES == config.RXNORM_CLAVE_MAX_CARACTERES
    assert ind.REGLAS["prod_ai_max"] == config.RXNORM_CLAVE_MAX_CARACTERES
    assert gen.HUELLA_HEX == config.RXNORM_HUELLA_HEX
    assert "tablet" in config.RXNORM_PALABRAS_FORMA
    assert ("farmaco marca uno tablet", "drugname_norm", "990001", "nombre_sin_forma") in gen.DICCIONARIO


def test_el_diccionario_de_la_muestra_cumple_el_contrato(tmp_path):
    """El diccionario sintético es el que escribe src/ingesta/fuentes/equivalencias.py con las
    mismas entradas, byte a byte, y pasa su verificación (formato, orden y sumas sha256)."""
    sys.path.insert(0, str(RAIZ / "src"))
    from ingesta.fuentes import equivalencias as eq
    carpeta = MUESTRA / gen.DICCIONARIO_CARPETA
    meta = eq.verificar(carpeta)
    assert meta["version_rxnorm"] == gen.VERSION_RXNORM
    eq.escribir(tmp_path, gen.DICCIONARIO, gen.UNIDADES, gen.VERSION_RXNORM, gen.FECHA_DICCIONARIO)
    for fichero in sorted(carpeta.iterdir()):
        assert (tmp_path / fichero.name).read_bytes() == fichero.read_bytes(), fichero.name
    # Los dos oráculos leen lo mismo que equivalencias.leer.
    filas, unidades, _ = eq.leer(carpeta)
    assert esp.leer_diccionario(carpeta)[:2] == (filas, unidades)


def test_la_referencia_no_copia_el_diccionario_a_raw(tmp_path):
    """El arnés de extremo a extremo copia a raw solo los trimestres de FAERS y apunta
    PHARMASIGNAL_EQUIVALENCIAS al diccionario de la muestra (1.1)."""
    import shutil
    arnes = _cargar("conftest_referencia", RAIZ / "tests" / "conftest.py")
    assert arnes.DICCIONARIO_MUESTRA == gen.DICCIONARIO_CARPETA
    raw = tmp_path / "raw"
    shutil.copytree(MUESTRA, raw, ignore=arnes._sin_diccionario)
    copiados = {f.relative_to(raw).as_posix() for f in raw.rglob("*") if f.is_file()}
    assert copiados == {r for r in gen.generar() if not r.startswith(f"{gen.DICCIONARIO_CARPETA}/")}


def test_el_maximo_de_cifras_de_los_oraculos_es_el_de_config():
    """Los dos oráculos validan un id de eliminados con 1 a 9 cifras, a mano; config.toml
    ([ingesta] eliminados_max_cifras) manda en el pipeline."""
    assert config.INGESTA_ELIMINADOS_MAX_CIFRAS == 9
    for ruta in (CALCULO, INDEPENDIENTE):
        assert "{1,9}" in ruta.read_text(encoding="utf-8"), ruta.name
