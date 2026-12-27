"""
medir_sesgo_pais.py

Medición de la tarea 1.12: ¿la parte española de FAERS es, frente a EE. UU., un
subconjunto con muchos más casos notificados como graves y como urgentes (EXP)?

    python src/analisis/medir_sesgo_pais.py [--salida RUTA] [--sin-s3]

Solo lee, sin Spark: deltalake y pyarrow por lotes ([ciencia] filas_lote). Coge
el candado del lanzador (no corre a la vez que Spark) y para si el pico de
memoria del proceso supera [ciencia] memoria_gb. Escribe un único JSON, por
defecto en outputs/sesgo_pais.json del repositorio (D10), aunque los datos se
lean de otra base con PHARMASIGNAL_BASE.

Se proporcionan proporciones de casos notificados a FAERS. No miden la gravedad
de ningún fármaco ni lo que se notifica en España: España en FAERS no es la
farmacovigilancia española. Una señal no es una prueba de causalidad y una tasa
de notificación no es una incidencia.

Definiciones (dictamen previo, docs/ciencia/2026-12-25_1.12-dictamen-previo.md,
sección 2):
- Unidad: el caso, una fila de plata/demo_geo (última versión). Se comprueba que
  caseid y primaryid son únicos en la población; si no, se para (código 4).
- Población: geo_analizable y nivel_geografico NACIONAL, como en
  analisis_geografico.py. El booleano se filtra con pa.scalar(True), y todos
  los filtros se aplican en memoria por lote, no en el escáner (ver lotes()).
- País: reporter_country (análisis principal) y occr_country (S5 y R11).
- EE. UU.: solo «US». PR, GU, VI, AS y MP son domésticos (21 U.S.C. 321(a)), van
  aparte y PR es el control negativo (M2).
- Grave: el primaryid tiene al menos una fila en plata/outc_curado con uno de los
  7 códigos de desenlace (ASC_NTS de la FDA). Los códigos ajenos se cuentan.
- EXP: rept_cod recortado y en mayúsculas igual a «EXP». Nulo o vacío, «no EXP»,
  y se cuentan aparte.
- Año: el del trimestre de la última versión (publicación).

Métodos:
- IC95 de cada proporción: intervalo de score de Wilson (Wilson EB. J Am Stat
  Assoc. 1927;22:209-212), sin corrección de continuidad (Newcombe RG. Stat Med.
  1998;17:857-872, método 3).
- IC95 de la diferencia de dos proporciones independientes: híbrido de score de
  Newcombe (Newcombe RG. Stat Med. 1998;17:873-890, método 10).
- S3: diferencia de riesgos de Mantel-Haenszel por drugname_norm del sospechoso
  principal, con la varianza de Greenland y Robins (Biometrics. 1985;41:55-68).
  Un grupo de un solo caso aporta 0 a la varianza (A·B = 0).
- Cuantiles del rango fuera de EE. UU.: interpolación lineal (tipo 7 de Hyndman
  y Fan, la de numpy).

El script solo da cifras: no aplica la regla preregistrada (sección 3 del
dictamen; C3 y C5). Ninguno de sus umbrales está en el código. S2 se da como un
barrido por la cuota de «no especificado» de cada trimestre, para que el
dictamen final lea el corte que preregistró sin que el umbral viva aquí. No se
lee ni se desglosa ningún remitente (D9).

Códigos de salida: 0 bien, 2 de uso (falta una tabla, candado inseguro), 3 tope
de memoria superado, 4 datos que no cumplen la unicidad, 75 candado ocupado.
"""

import argparse
import hashlib
import json
import math
import os
import resource
import shutil
import subprocess  # nosec B404
import sys
from datetime import date
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import config, lanzador, sello  # noqa: E402

SALIDA_TOPE = 3
SALIDA_DATOS = 4
NOMBRE_SALIDA = "sesgo_pais.json"

# IC95: es la definición del intervalo del dictamen (sección 2), no un umbral.
Z95 = NormalDist().inv_cdf(0.975)

PAIS_ES = "ES"
PAIS_US = "US"
# Territorios de EE. UU., domésticos para la FDA (21 U.S.C. 321(a)).
TERRITORIOS_EEUU = ("PR", "GU", "VI", "AS", "MP")
PAIS_CONTROL = "PR"
# Los 7 códigos de OUTC_COD de la FDA (ASC_NTS); todos son criterios de gravedad.
CODIGOS_GRAVES = ("DE", "LT", "HO", "DS", "CA", "RI", "OT")
REPT_EXP = "EXP"
REPT_DIR = "DIR"
# Mismos códigos que src/curacion/curar_geografia.py (lo comprueba una prueba).
CODIGOS_SUPRANACIONALES = ("EU",)
CODIGOS_NO_ESPECIFICADOS = ("COUNTRY NOT SPECIFIED", "A1")
NACIONAL = "NACIONAL"
NULO, VACIO = "(nulo)", "(vacío)"

# Tablas que se leen: clave → (capa, tabla). demo_curado solo aporta su sello,
# porque es la entrada de demo_geo.
TABLAS = {
    "demo_geo": ("plata", "demo_geo"),
    "outc": ("plata", "outc_curado"),
    "perfil": ("oro", "geo_perfil_paises"),
    "bronce_demo": ("bronce", "demo"),
    "eliminados": ("bronce", "deleted"),
    "drug": ("plata", "drug_curado"),
    "demo_curado": ("plata", "demo_curado"),
}

AVISO = ("Proporciones de casos notificados a FAERS por país del notificador. No miden la gravedad de "
         "ningún fármaco ni lo que se notifica en España: España en FAERS no es la farmacovigilancia "
         "española. Una señal no es una prueba de causalidad y una tasa de notificación no es una "
         "incidencia.")


class ErrorDeUso(Exception):
    pass


class TopeSuperado(Exception):
    pass


class DatosNoValidos(Exception):
    pass


# ── Rutas y memoria ───────────────────────────────────────────────────────────

def salida_por_defecto():
    """outputs/sesgo_pais.json del repositorio, con [rutas] outputs relativa a la base."""
    relativa = Path(config.RUTAS_OUTPUTS).relative_to(config.BASE)
    return config.RAIZ_REPO / relativa / NOMBRE_SALIDA


def filas_lote_por_defecto():
    return config.CIENCIA_FILAS_LOTE


def rutas_de_capas():
    return {"bronce": config.RUTAS_BRONCE, "plata": config.RUTAS_PLATA, "oro": config.RUTAS_ORO}


def pico_memoria_gb():
    """Pico de memoria residente del proceso, en GB (ru_maxrss va en KB en Linux)."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 ** 2


def vigilar(tope_gb):
    if pico_memoria_gb() > tope_gb:
        raise TopeSuperado(f"el pico de memoria supera {tope_gb} GB")


# ── Estadística ───────────────────────────────────────────────────────────────

def wilson(x, n, z=Z95):
    """IC de score de Wilson (1927) para x/n, sin corrección de continuidad; None si n = 0."""
    if n == 0:
        return None
    p = x / n
    z2 = z * z
    den = 1 + z2 / n
    centro = (p + z2 / (2 * n)) / den
    semi = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / den
    # Con x = 0 el límite inferior es exactamente 0, y con x = n el superior es 1:
    # se fijan para que la resta en coma flotante no deje un residuo.
    li = 0.0 if x == 0 else max(0.0, centro - semi)
    ls = 1.0 if x == n else min(1.0, centro + semi)
    return li, ls


def newcombe(x1, n1, x2, n2, z=Z95):
    """IC híbrido de score de Newcombe (1998, método 10) para p1 − p2; None si falta un grupo."""
    if n1 == 0 or n2 == 0:
        return None
    p1, p2 = x1 / n1, x2 / n2
    l1, u1 = wilson(x1, n1, z)
    l2, u2 = wilson(x2, n2, z)
    d = p1 - p2
    return (d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2),
            d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2))


def proporcion(x, n):
    """Numerador, denominador, porcentaje e IC95 de Wilson en porcentaje."""
    x, n = int(x), int(n)
    ic = wilson(x, n)
    return {"x": x, "n": n, "pct": 100 * x / n if n else None,
            "ic95_pct": [100 * ic[0], 100 * ic[1]] if ic else None}


def diferencia(x1, n1, x2, n2):
    """Diferencia p1 − p2 en puntos porcentuales, con el IC95 de Newcombe."""
    ic = newcombe(x1, n1, x2, n2)
    if ic is None:
        return {"dif_pp": None, "ic95_pp": None}
    return {"dif_pp": 100 * (x1 / n1 - x2 / n2), "ic95_pp": [100 * ic[0], 100 * ic[1]]}


def mh_diferencia_riesgos(a, n1, b, n0, z=Z95):
    """Diferencia de riesgos de Mantel-Haenszel con la varianza de Greenland y Robins (1985).

    a y b son los casos con el suceso en el grupo 1 (n1) y en el grupo 0 (n0) de
    cada estrato. Solo informan los estratos con los dos grupos. Un grupo de un
    caso aporta 0 a la varianza: A·B = 0 y el cociente A·B/(N²(N − 1)) se toma 0.
    """
    a, n1, b, n0 = (np.asarray(v, dtype=float) for v in (a, n1, b, n0))
    informa = (n1 > 0) & (n0 > 0)
    if not informa.any():
        return None
    a, n1, b, n0 = a[informa], n1[informa], b[informa], n0[informa]
    t = n1 + n0
    w = n1 * n0 / t
    dr = float(np.sum((a * n0 - b * n1) / t) / np.sum(w))
    with np.errstate(divide="ignore", invalid="ignore"):
        v1 = np.where(n1 > 1, a * (n1 - a) / (n1 ** 2 * (n1 - 1)), 0.0)
        v0 = np.where(n0 > 1, b * (n0 - b) / (n0 ** 2 * (n0 - 1)), 0.0)
    var = float(np.sum(w ** 2 * (v1 + v0)) / np.sum(w) ** 2)
    ee = math.sqrt(var)
    return {"dif_pp": 100 * dr, "ic95_pp": [100 * (dr - z * ee), 100 * (dr + z * ee)],
            "varianza": var, "estratos_informativos": int(informa.sum()),
            "estratos_con_un_caso": int(((n1 == 1) | (n0 == 1)).sum())}


def cuantiles(valores):
    """Mínimo, cuartiles y máximo con interpolación lineal (tipo 7); None si no hay valores."""
    if len(valores) == 0:
        return None
    q = np.quantile(np.asarray(valores, dtype=float), [0, 0.25, 0.5, 0.75, 1])
    return dict(zip(("min", "q1", "mediana", "q3", "max"), (float(v) for v in q)))


# ── Normalizaciones (las mismas reglas que la curación) ───────────────────────

def normalizar_rept(arr):
    """rept_cod recortado y en mayúsculas; nulo sigue nulo."""
    return pc.utf8_upper(pc.utf8_trim_whitespace(arr))


def pais_curado(arr):
    """upper(trim()) de Spark: trim solo quita espacios."""
    return pc.utf8_upper(pc.utf8_trim(arr, characters=" "))


def nivel_geografico(pais_bruto):
    """Clasificación de curar_geografia.py sobre el país en bruto de bronce."""
    pais = pais_curado(pais_bruto)
    supra = pc.fill_null(pc.is_in(pais, value_set=pa.array(CODIGOS_SUPRANACIONALES)), False)
    no_esp = pc.or_(pc.is_null(pais), pc.fill_null(
        pc.is_in(pais, value_set=pa.array(CODIGOS_NO_ESPECIFICADOS)), False))
    return pc.if_else(supra, "SUPRANACIONAL", pc.if_else(no_esp, "NO_ESPECIFICADO", NACIONAL))


def no_vacio(arr):
    """True si el texto no es nulo ni queda vacío al recortarlo."""
    return pc.fill_null(pc.not_equal(pc.utf8_trim_whitespace(arr), ""), False)


def pais_o_nulo(arr):
    """occr_country recortado y en mayúsculas, con el vacío como nulo."""
    limpio = pc.utf8_upper(pc.utf8_trim_whitespace(arr))
    return pc.if_else(no_vacio(arr), limpio, pa.scalar(None, pa.string()))


def entero_o_nulo(arr):
    """Texto a entero como el cast de Spark: lo que no es un entero queda nulo."""
    t = pc.utf8_trim_whitespace(arr)
    ok = pc.match_substring_regex(t, r"^[+-]?[0-9]{1,18}$")
    return pc.cast(pc.if_else(ok, t, pa.scalar(None, pa.string())), pa.int64())


COLUMNAS_POBLACION = ("geo_analizable", "nivel_geografico")


def filtro_poblacion():
    """geo_analizable y NACIONAL; el booleano con pa.scalar(True) (F6 de la 1.0).

    Se aplica en memoria con lotes() y COLUMNAS_POBLACION, nunca en el escáner.
    """
    return ((pc.field("geo_analizable") == pa.scalar(True))
            & (pc.field("nivel_geografico") == pa.scalar(NACIONAL)))


def anio(trimestre):
    return pc.cast(pc.utf8_slice_codeunits(trimestre, 0, 4), pa.int32())


def ultima_version(tabla):
    """Una fila por caseid: caseversion numérica, trimestre y primaryid, de mayor a menor.

    Es el orden de curar_demo.py (1.0) sin el último desempate por hash de la fila.
    """
    if tabla.num_rows == 0:
        return tabla
    t = tabla.append_column("_v", entero_o_nulo(tabla["caseversion"]))
    t = t.append_column("_p", entero_o_nulo(tabla["primaryid"]))
    orden = pc.sort_indices(t, sort_keys=[("caseid", "ascending"), ("_v", "descending"),
                                          ("trimestre", "descending"), ("_p", "descending")],
                            null_placement="at_end")
    t = t.take(orden)
    c = np.asarray(t["caseid"].to_numpy(zero_copy_only=False), dtype=object)
    primera = np.ones(len(c), dtype=bool)
    primera[1:] = c[1:] != c[:-1]
    return t.filter(pa.array(primera)).drop_columns(["_v", "_p"])


# ── Conteos ───────────────────────────────────────────────────────────────────

MEDIDAS = ("n", "graves", "exp", "exp_y_grave", "dir", "lit")
_COLUMNA = {"graves": "g", "exp": "e", "exp_y_grave": "ge", "dir": "d", "lit": "l"}


def vacio():
    return dict.fromkeys(MEDIDAS, 0)


def sumar(*conteos):
    total = vacio()
    for c in conteos:
        for k in MEDIDAS:
            total[k] += c[k]
    return total


def conteos(tabla, claves, mascara=None):
    """{clave: conteo} con n, graves, exp, exp_y_grave, dir y lit por grupo."""
    t = tabla if mascara is None else tabla.filter(mascara)
    if t.num_rows == 0:
        return {}
    agg = t.group_by(list(claves)).aggregate(
        [([], "count_all")] + [(c, "sum") for c in _COLUMNA.values()])
    salida = {}
    for fila in agg.to_pylist():
        clave = tuple(fila[k] for k in claves)
        salida[clave if len(claves) > 1 else clave[0]] = {
            "n": int(fila["count_all"]), **{k: int(fila[f"{c}_sum"] or 0) for k, c in _COLUMNA.items()}}
    return salida


def describir(c):
    return {"n": c["n"], "graves": proporcion(c["graves"], c["n"]), "exp": proporcion(c["exp"], c["n"]),
            "exp_dado_grave": proporcion(c["exp_y_grave"], c["graves"]),
            "grave_dado_exp": proporcion(c["exp_y_grave"], c["exp"]),
            "dir": proporcion(c["dir"], c["n"]), "lit": proporcion(c["lit"], c["n"])}


def comparar(c1, c2, nombre1=PAIS_ES, nombre2=PAIS_US):
    """Graves y EXP de dos grupos, con la diferencia del primero menos el segundo."""
    salida = {}
    for medida in ("graves", "exp"):
        salida[medida] = {nombre1: proporcion(c1[medida], c1["n"]), nombre2: proporcion(c2[medida], c2["n"]),
                          **diferencia(c1[medida], c1["n"], c2[medida], c2["n"])}
    return salida


# ── Lectura ───────────────────────────────────────────────────────────────────

def abrir(ruta):
    """(dataset, versión) de una tabla Delta, fijada en su versión vigente."""
    from deltalake import DeltaTable
    dt = DeltaTable(str(ruta))
    return dt.to_pyarrow_dataset(), dt.version()


def lotes(dataset, columnas, filtro, filas_lote, tope_gb, columnas_filtro=()):
    """Lotes de las columnas pedidas, con el filtro aplicado en memoria a cada lote.

    El filtro no se pasa al escáner: deltalake 1.6.2 convierte las estadísticas
    del log en garantías de cada fragmento, y Spark (Delta 4.3.1) no guarda
    mínimo ni máximo de las columnas booleanas. La garantía queda en
    «geo_analizable >= null» y pyarrow descarta todos los ficheros con cualquier
    filtro sobre esa columna (0 filas con los datos reales). columnas_filtro son
    las columnas que usa el filtro; se leen y no salen en el lote.
    """
    leer = list(dict.fromkeys([*columnas, *columnas_filtro]))
    for lote in dataset.to_batches(columns=leer, batch_size=filas_lote):
        vigilar(tope_gb)
        if filtro is not None:
            lote = lote.filter(filtro).select(list(columnas))
        if lote.num_rows:
            yield lote


def contar_nulos(dataset, columna, filas_lote, tope_gb):
    """Filas con la columna nula, contadas en memoria (sin las estadísticas del log)."""
    return int(sum(lote.column(columna).null_count for lote in lotes(dataset, [columna], None, filas_lote, tope_gb)))


def leer_outc(dataset, filas_lote, tope_gb):
    """primaryid con algún desenlace de los 7 códigos, filas por código y códigos ajenos."""
    graves, ajenos, por_codigo, filas = [], [], {}, 0
    for lote in lotes(dataset, ["primaryid", "outc_cod_norm"], None, filas_lote, tope_gb):
        filas += lote.num_rows
        cod = lote.column("outc_cod_norm")
        es_grave = pc.fill_null(pc.is_in(cod, value_set=pa.array(CODIGOS_GRAVES)), False)
        graves.append(pc.unique(pc.filter(lote.column("primaryid"), es_grave)))
        ajenos.append(pc.unique(pc.filter(lote.column("primaryid"), pc.invert(es_grave))))
        for fila in pa.table({"c": cod}).group_by("c").aggregate([([], "count_all")]).to_pylist():
            clave = NULO if fila["c"] is None else fila["c"]
            por_codigo[clave] = por_codigo.get(clave, 0) + fila["count_all"]
    unir = (lambda partes: pc.unique(pa.chunked_array(partes, pa.string()))
            if partes else pa.array([], pa.string()))
    g, aj = unir(graves), unir(ajenos)
    return g, aj, {"filas": filas, "por_codigo": dict(sorted(por_codigo.items())),
                   "filas_codigo_ajeno": int(sum(v for k, v in por_codigo.items() if k not in CODIGOS_GRAVES)),
                   "casos_codigo_ajeno": len(aj)}


def marcas(lote, graves):
    """Columnas 0/1 de grave, EXP, EXP y grave, DIR y literatura de un lote de demo_geo."""
    rept = normalizar_rept(lote.column("rept_cod"))
    g = pc.is_in(lote.column("primaryid"), value_set=graves)
    e = pc.fill_null(pc.equal(rept, REPT_EXP), False)
    d = pc.fill_null(pc.equal(rept, REPT_DIR), False)
    i8 = pa.int8()
    cols = {"rept": rept, "g": pc.cast(g, i8), "e": pc.cast(e, i8), "ge": pc.cast(pc.and_(g, e), i8),
            "d": pc.cast(d, i8)}
    if "lit_ref" in lote.schema.names:
        cols["l"] = pc.cast(no_vacio(lote.column("lit_ref")), i8)
    return cols


def leer_poblacion(dataset, graves, filas_lote, tope_gb):
    columnas = ["primaryid", "caseid", "reporter_country", "occr_country", "rept_cod", "lit_ref", "trimestre"]
    partes = []
    for lote in lotes(dataset, columnas, filtro_poblacion(), filas_lote, tope_gb, COLUMNAS_POBLACION):
        partes.append(pa.table({
            "primaryid": lote.column("primaryid"), "caseid": lote.column("caseid"),
            "pais": lote.column("reporter_country"), "occr": pais_o_nulo(lote.column("occr_country")),
            "trimestre": lote.column("trimestre"), "anio": anio(lote.column("trimestre")),
            **marcas(lote, graves)}))
    if not partes:
        raise DatosNoValidos("la población (geo_analizable y NACIONAL) está vacía")
    return pa.concat_tables(partes).combine_chunks()


def leer_recodificados(dataset, graves, filas_lote, tope_gb):
    """Casos sin geo_analizable (trimestres recodificados), con las mismas marcas que la población.

    La literatura se lee de lit_ref con no_vacio(), igual que en leer_poblacion:
    nunca se rellena (CF1 del dictamen final de la 1.12).
    """
    columnas = ["primaryid", "caseid", "reporter_country", "rept_cod", "lit_ref", "trimestre"]
    partes = []
    for lote in lotes(dataset, columnas, pc.field("geo_analizable") == pa.scalar(False), filas_lote, tope_gb,
                      ["geo_analizable"]):
        m = marcas(lote, graves)
        partes.append(pa.table({"caseid": lote.column("caseid"), "pais": lote.column("reporter_country"),
                                "trimestre": lote.column("trimestre"), "g": m["g"], "e": m["e"],
                                "ge": m["ge"], "d": m["d"], "l": m["l"]}))
    if not partes:
        return pa.table({"caseid": pa.array([], pa.string()), "pais": pa.array([], pa.string()),
                         "trimestre": pa.array([], pa.string()),
                         **{c: pa.array([], pa.int8()) for c in _COLUMNA.values()}})
    return pa.concat_tables(partes).combine_chunks()


def contar_analizables(dataset, filas_lote, tope_gb):
    """{(trimestre, nivel): casos} de las filas con geo_analizable."""
    total = {}
    for lote in lotes(dataset, ["trimestre", "nivel_geografico"], pc.field("geo_analizable") == pa.scalar(True),
                      filas_lote, tope_gb, ["geo_analizable"]):
        agg = pa.Table.from_batches([lote]).group_by(["trimestre", "nivel_geografico"]).aggregate(
            [([], "count_all")])
        for f in agg.to_pylist():
            clave = (f["trimestre"], f["nivel_geografico"])
            total[clave] = total.get(clave, 0) + f["count_all"]
    return total


def recorrer_bronce(dataset, eliminados, salen_caseids, filas_lote, tope_gb):
    """Una pasada por bronce/demo: casos distintos, filas de eliminados y versiones previas.

    Las versiones previas son las de los casos cuya última versión cae en los
    trimestres recodificados y que estaban dentro de la población (NACIONAL y
    trimestre analizable).
    """
    recodificados = pa.array(config.GEOGRAFIA_TRIMESTRES_RECODIFICADOS)
    columnas = ["caseid", "caseversion", "trimestre", "primaryid", "reporter_country", "rept_cod"]
    distintos, filas_el, filas_s = [], [], []
    for lote in lotes(dataset, columnas, None, filas_lote, tope_gb):
        t = pa.Table.from_batches([lote])
        distintos.append(pc.unique(t["caseid"]))
        recortado = pc.utf8_trim(t["caseid"], characters=" \t\r")
        es_el = pc.fill_null(pc.is_in(recortado, value_set=eliminados), False)
        if pc.any(es_el).as_py():
            filas_el.append(t.filter(es_el))
        dentro = pc.and_(pc.invert(pc.is_in(t["trimestre"], value_set=recodificados)),
                         pc.equal(nivel_geografico(t["reporter_country"]), NACIONAL))
        es_s = pc.and_(pc.fill_null(pc.is_in(t["caseid"], value_set=salen_caseids), False), dentro)
        if pc.any(es_s).as_py():
            filas_s.append(t.filter(es_s))
    casos = len(pc.unique(pa.chunked_array(distintos, pa.string()))) if distintos else 0
    vacia = dataset.schema.empty_table().select(columnas)
    return (casos, pa.concat_tables(filas_el) if filas_el else vacia,
            pa.concat_tables(filas_s) if filas_s else vacia)


def leer_ps(dataset, primaryids, filas_lote, tope_gb):
    """(primaryid, drugname_norm) distintos del sospechoso principal de los casos pedidos."""
    partes = []
    for lote in lotes(dataset, ["primaryid", "drugname_norm"], pc.field("rol") == pa.scalar("PS"),
                      filas_lote, tope_gb, ["rol"]):
        t = pa.Table.from_batches([lote])
        t = t.filter(pc.is_in(t["primaryid"], value_set=primaryids))
        if t.num_rows:
            partes.append(t.group_by(["primaryid", "drugname_norm"]).aggregate([]))
    if not partes:
        return pa.table({"primaryid": pa.array([], pa.string()), "drugname_norm": pa.array([], pa.string())})
    return pa.concat_tables(partes).group_by(["primaryid", "drugname_norm"]).aggregate([])


# ── Trazabilidad ──────────────────────────────────────────────────────────────

def scripts_cambiados(raiz, commit, scripts):
    """Scripts que cambian entre un commit y el árbol de trabajo actual (git diff)."""
    scripts = sorted(set(scripts))
    salida = {"commit": commit, "verificable": False, "scripts": scripts, "cambian": None}
    git = shutil.which("git")
    if git is None or not isinstance(commit, str) or not sello.RE_COMMIT.fullmatch(commit):
        return salida
    try:
        subprocess.run([git, "-C", str(raiz), "cat-file", "-e", f"{commit}^{{commit}}"],  # nosec B603
                       capture_output=True, check=True)
        dif = subprocess.run([git, "-C", str(raiz), "diff", "--name-only", commit, "--", *scripts],  # nosec B603
                             capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return salida
    return {**salida, "verificable": True, "cambian": sorted(l for l in dif.splitlines() if l)}


def rutas_modificadas(raiz):
    """Rutas de ficheros versionados con cambios sin commitear (git status), o None sin git.

    Solo las rutas, nunca su contenido. Los ficheros no versionados no entran:
    son los que el sandbox de Bash pone en la raíz del clon (.bashrc, .gitconfig,
    .mcp.json…), que sello.estado_git cuenta como «sucio». Se da su número, sin
    sus nombres, para que se vea de dónde sale el «sucio» (CF1 de la 1.12).
    """
    git = shutil.which("git")
    if git is None:
        return None
    try:
        estado = subprocess.run([git, "-C", str(raiz), "status", "--porcelain", "-z"],  # nosec B603
                                capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    modificadas, no_versionados = set(), 0
    entradas = estado.split("\0")
    i = 0
    while i < len(entradas):
        e = entradas[i]
        i += 1
        if len(e) < 4:
            continue
        xy, ruta = e[:2], e[3:]
        if xy == "??":
            no_versionados += 1
            continue
        if xy == "!!":
            continue
        modificadas.add(ruta)
        if "R" in xy or "C" in xy:
            # Con -z, el origen de un renombrado o copia va en la entrada siguiente.
            if i < len(entradas) and entradas[i]:
                modificadas.add(entradas[i])
            i += 1
    return {"versionados_cambiados": sorted(modificadas), "no_versionados": no_versionados}


def sha256_script():
    """sha256 del propio script, tal como está en disco al medir."""
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def leer_sello(ruta, base, ejecuciones):
    try:
        return sello.leer(ruta, ejecuciones=ejecuciones, base=base)
    except (OSError, ValueError):
        return None


# ── Medición ──────────────────────────────────────────────────────────────────

def medir(rutas, base, ejecuciones=None, raiz=None, con_s3=True, filas_lote=None, tope_gb=None):
    """Todas las cifras de la 1.12, como un diccionario listo para JSON."""
    filas_lote = filas_lote or filas_lote_por_defecto()
    tope_gb = config.CIENCIA_MEMORIA_GB if tope_gb is None else tope_gb
    raiz = config.RAIZ_REPO if raiz is None else raiz
    base = Path(base)
    ejecuciones = str(base / Path(config.RUTAS_EJECUCIONES).relative_to(config.BASE)) \
        if ejecuciones is None else ejecuciones
    recodificados = list(config.GEOGRAFIA_TRIMESTRES_RECODIFICADOS)
    rutas_t = {k: Path(rutas[capa]) / t for k, (capa, t) in TABLAS.items()}
    for k, ruta in rutas_t.items():
        if k == "drug" and not con_s3:
            continue
        if not (ruta / "_delta_log").is_dir():
            raise ErrorDeUso(f"no existe la tabla Delta {TABLAS[k][0]}/{TABLAS[k][1]}")
    rel = {k: sello.relativa(r, base) for k, r in rutas_t.items()}

    datasets, entradas = {}, {}
    for k, ruta in rutas_t.items():
        if k == "drug" and not con_s3:
            continue
        ds, v = abrir(ruta)
        datasets[k] = ds
        entradas[rel[k]] = {"version": v, "sello": leer_sello(ruta, base, ejecuciones)}
    vigilar(tope_gb)

    # Desenlaces y población.
    graves, ajenos, outc = leer_outc(datasets["outc"], filas_lote, tope_gb)
    pob = leer_poblacion(datasets["demo_geo"], graves, filas_lote, tope_gb)
    n_pob = pob.num_rows
    caseid_unicos = len(pc.unique(pob["caseid"])) == n_pob
    primaryid_unicos = len(pc.unique(pob["primaryid"])) == n_pob
    if not (caseid_unicos and primaryid_unicos):
        raise DatosNoValidos("caseid o primaryid se repiten en la población: no es un caso por fila")
    outc["casos_codigo_ajeno_en_poblacion"] = int(pc.sum(pc.is_in(pob["primaryid"], value_set=ajenos)).as_py() or 0)
    pob = pob.drop_columns(["caseid"])
    vigilar(tope_gb)

    recod = leer_recodificados(datasets["demo_geo"], graves, filas_lote, tope_gb)
    analizables = contar_analizables(datasets["demo_geo"], filas_lote, tope_gb)
    filas_demo_geo = datasets["demo_geo"].count_rows()
    nulos_analizable = contar_nulos(datasets["demo_geo"], "geo_analizable", filas_lote, tope_gb)
    del graves

    # Conteos base.
    por_pais_trim = conteos(pob, ["pais", "trimestre"])
    por_pais = {}
    for (pais, _), c in por_pais_trim.items():
        por_pais[pais] = sumar(por_pais.get(pais, vacio()), c)
    c_es, c_us = por_pais.get(PAIS_ES, vacio()), por_pais.get(PAIS_US, vacio())
    total = sumar(*por_pais.values())

    res = {
        "tarea": "1.12",
        "aviso": AVISO,
        "regla": ("no se aplica aquí: el script solo mide. La regla preregistrada (dictamen previo, sección 3) "
                  "la aplica el dictamen final y metodo revisa la aritmética (C3 y C5)."),
    }
    commit, sucio = sello.estado_git(raiz)
    res["generado"] = {"script": "src/analisis/medir_sesgo_pais.py", "commit": commit, "sucio": sucio,
                       "cambios_sin_commitear": rutas_modificadas(raiz), "sha256_script": sha256_script(),
                       "fecha": date.today().isoformat()}
    res["base"] = {"nombre": base.name,
                   "es_la_del_repositorio": base.resolve() == Path(config.RAIZ_REPO).resolve()}
    res["entradas"] = entradas
    res["coherencia"] = _coherencia(entradas, rel)
    res["scripts_desde_el_commit_del_sello"] = _scripts_por_commit(entradas, raiz)
    res["parametros"] = {
        "min_reportes_pais": config.GEOGRAFIA_MIN_REPORTES_PAIS,
        "trimestres_recodificados": recodificados,
        "ultimo_trimestre_es": config.GEOGRAFIA_ULTIMO_TRIMESTRE_ES,
        "territorios_eeuu": list(TERRITORIOS_EEUU), "codigos_graves": list(CODIGOS_GRAVES),
        "z_ic95": Z95, "filas_lote": filas_lote, "memoria_gb": tope_gb,
    }
    res["definiciones"] = {
        "unidad": "caso: una fila de plata/demo_geo (última versión), con caseid y primaryid únicos",
        "poblacion": "geo_analizable == True y nivel_geografico == NACIONAL",
        "pais": "reporter_country; occr_country en S5 y R11",
        "grave": "primaryid con alguna fila de outc_curado con uno de los 7 códigos de la FDA",
        "exp": "rept_cod recortado y en mayúsculas igual a EXP; nulo o vacío cuenta como no EXP",
        "anio": "año del trimestre de la última versión",
        "ic_proporcion": "Wilson (1927), score sin corrección de continuidad",
        "ic_diferencia": "Newcombe (1998), método 10 (híbrido de score)",
        "s3": "Mantel-Haenszel por drugname_norm del PS, varianza de Greenland y Robins (1985)",
        "cuantiles": "interpolación lineal, tipo 7 de Hyndman y Fan",
    }
    res["poblacion"] = {
        "filas_demo_geo": filas_demo_geo, "casos": n_pob,
        "filas_analizables": int(sum(analizables.values())), "filas_recodificadas": recod.num_rows,
        "geo_analizable_nulo": nulos_analizable, "caseid_unicos": caseid_unicos,
        "primaryid_unicos": primaryid_unicos, "reporter_country_vacio": por_pais.get("", vacio())["n"],
    }
    res["outc"] = outc
    res["rept_cod"] = _rept(pob)
    res["P0"] = {"poblacion": proporcion(total["exp_y_grave"], total["exp"]),
                 PAIS_ES: proporcion(c_es["exp_y_grave"], c_es["exp"]),
                 PAIS_US: proporcion(c_us["exp_y_grave"], c_us["exp"])}
    res["principal"] = _principal(pob, c_es, c_us)
    res["sensibilidades"] = _sensibilidades(pob, por_pais_trim, analizables, c_es, c_us)
    vigilar(tope_gb)
    res["S3_mantel_haenszel"] = _s3(pob, datasets["drug"], c_es, filas_lote, tope_gb) if con_s3 \
        else {"calculado": False}
    res["territorios"] = _territorios(por_pais, c_es, c_us)
    res["rango_fuera_eeuu"] = _rango(por_pais, c_us)
    res["A2"] = _a2(analizables, por_pais_trim)
    res["R11"] = _r11(pob)

    # Bronce: eliminados (F2) y casos que salen.
    el = datasets["eliminados"].to_table(columns=["caseid", "valido"])
    lista = pc.drop_null(pc.unique(pc.filter(el["caseid"], pc.fill_null(el["valido"], False))))
    salen_ids = pc.unique(recod["caseid"]) if recod.num_rows else pa.array([], pa.string())
    casos_bronce, filas_el, filas_s = recorrer_bronce(datasets["bronce_demo"], lista, salen_ids, filas_lote, tope_gb)
    res["F2"] = _f2(filas_el, lista, por_pais, casos_bronce, filas_demo_geo)
    res["casos_que_salen"] = _salen(filas_s, recod, por_pais)
    res["P12"] = _p12(recod, por_pais_trim, por_pais)
    res["cuadre_geo_perfil_paises"] = _cuadre(datasets["perfil"], por_pais)
    vigilar(tope_gb)
    res["pico_memoria_gb"] = pico_memoria_gb()
    return res


def _coherencia(entradas, rel):
    claves = ("demo_geo", "outc", "perfil")
    ejec = {rel[k]: (entradas[rel[k]]["sello"] or {}).get("ejecucion") for k in claves}
    sello_perfil = entradas[rel["perfil"]]["sello"] or {}
    de_perfil = sello_perfil.get("entradas", {})
    comprobadas = {rel[k]: {"sello_de_geo_perfil": de_perfil.get(rel[k]), "leida": entradas[rel[k]]["version"]}
                   for k in ("demo_geo", "outc")}
    return {"ejecuciones": ejec,
            "misma_ejecucion": len(set(ejec.values())) == 1 and None not in ejec.values(),
            "entradas_de_geo_perfil": comprobadas,
            "entradas_de_geo_perfil_coinciden": all(v["sello_de_geo_perfil"] == v["leida"]
                                                    for v in comprobadas.values())}


def _scripts_por_commit(entradas, raiz):
    por_commit = {}
    for e in entradas.values():
        s = e["sello"]
        if s:
            por_commit.setdefault(s.get("commit"), set()).add(s.get("script"))
    return [scripts_cambiados(raiz, c, sorted(x for x in s if x)) for c, s in sorted(
        por_commit.items(), key=lambda kv: str(kv[0]))]


def _rept(pob):
    rept = pc.if_else(pc.is_null(pob["rept"]), NULO, pc.if_else(pc.equal(pob["rept"], ""), VACIO, pob["rept"]))
    agg = pa.table({"pais": pob["pais"], "r": rept}).group_by(["pais", "r"]).aggregate([([], "count_all")])
    salida = {g: {NULO: 0, VACIO: 0} for g in (PAIS_ES, PAIS_US, PAIS_CONTROL, "poblacion")}
    for f in agg.to_pylist():
        for g in (f["pais"], "poblacion"):
            if g in salida:
                salida[g][f["r"]] = salida[g].get(f["r"], 0) + f["count_all"]
    return {g: dict(sorted(v.items(), key=lambda kv: (-kv[1], kv[0]))) for g, v in salida.items()}


def _principal(pob, c_es, c_us):
    por_anio = conteos(pob, ["pais", "anio"], pc.is_in(pob["pais"], value_set=pa.array([PAIS_ES, PAIS_US])))
    anios = sorted({a for _, a in por_anio})
    return {PAIS_ES: describir(c_es), PAIS_US: describir(c_us), "comparacion": comparar(c_es, c_us),
            "por_anio": {str(a): {PAIS_ES: describir(por_anio.get((PAIS_ES, a), vacio())),
                                  PAIS_US: describir(por_anio.get((PAIS_US, a), vacio())),
                                  "comparacion": comparar(por_anio.get((PAIS_ES, a), vacio()),
                                                          por_anio.get((PAIS_US, a), vacio()))}
                         for a in anios}}


def _cuotas_no_especificado(analizables):
    trimestres = sorted({t for t, _ in analizables})
    cuotas = {}
    for t in trimestres:
        nac = analizables.get((t, NACIONAL), 0)
        ne = analizables.get((t, "NO_ESPECIFICADO"), 0)
        cuotas[t] = ne / (nac + ne) if nac + ne else 0.0
    return cuotas


def _sensibilidades(pob, por_pais_trim, analizables, c_es, c_us):
    es_us = pa.array([PAIS_ES, PAIS_US])
    s1 = conteos(pob, ["pais"], pc.and_(pc.is_in(pob["pais"], value_set=es_us), pc.equal(pob["d"], 0)))
    s4 = conteos(pob, ["pais"], pc.and_(pc.is_in(pob["pais"], value_set=es_us), pc.equal(pob["l"], 0)))
    s5 = conteos(pob, ["occr"], pc.is_in(pob["occr"], value_set=es_us))
    salida = {
        "S1_sin_DIR": comparar(s1.get(PAIS_ES, vacio()), s1.get(PAIS_US, vacio())),
        "S4_sin_literatura": comparar(s4.get(PAIS_ES, vacio()), s4.get(PAIS_US, vacio())),
        "S5_occr_country": {
            "nota": "misma población; el país pasa a occr_country y los casos con occr nulo o vacío quedan fuera",
            "casos_con_occr_nulo": int(pc.sum(pc.is_null(pob["occr"])).as_py() or 0),
            "comparacion": comparar(s5.get(PAIS_ES, vacio()), s5.get(PAIS_US, vacio()))},
    }
    # S2: barrido por la cuota de «no especificado». Cada entrada quita los trimestres
    # con una cuota mayor o igual que la de su corte; el dictamen elige el corte.
    cuotas = _cuotas_no_especificado(analizables)
    cortes = sorted({c for c in cuotas.values() if c > 0}, reverse=True)
    barrido = []
    for corte in cortes:
        fuera = sorted(t for t, c in cuotas.items() if c >= corte)
        dentro = [c for t, c in cuotas.items() if c < corte]
        es = sumar(*(c for (p, t), c in por_pais_trim.items() if p == PAIS_ES and t not in fuera))
        us = sumar(*(c for (p, t), c in por_pais_trim.items() if p == PAIS_US and t not in fuera))
        barrido.append({"excluye": fuera, "cuota_min_excluida_pct": 100 * corte,
                        "cuota_max_incluida_pct": 100 * max(dentro) if dentro else None,
                        "comparacion": comparar(es, us)})
    salida["S2_sin_trimestres_A2"] = barrido
    return salida


def _s3(pob, drug, c_es, filas_lote, tope_gb):
    es_us = pc.is_in(pob["pais"], value_set=pa.array([PAIS_ES, PAIS_US]))
    sub = pob.filter(es_us).select(["primaryid", "pais", "g", "e"])
    pares = leer_ps(drug, sub["primaryid"].combine_chunks(), filas_lote, tope_gb)
    vigilar(tope_gb)
    n_nombres = pares.group_by("primaryid").aggregate([([], "count_all")])
    unicos = n_nombres.filter(pc.equal(n_nombres["count_all"], 1)).select(["primaryid"])
    pares = pares.join(unicos, "primaryid", join_type="inner")
    pares = pares.filter(pc.is_valid(pares["drugname_norm"]))
    casos = sub.join(pares, "primaryid", join_type="inner")
    agg = casos.group_by(["drugname_norm", "pais"]).aggregate([([], "count_all"), ("g", "sum"), ("e", "sum")])
    estratos = {}
    for f in agg.to_pylist():
        e = estratos.setdefault(f["drugname_norm"], {PAIS_ES: (0, 0, 0), PAIS_US: (0, 0, 0)})
        e[f["pais"]] = (f["count_all"], int(f["g_sum"] or 0), int(f["e_sum"] or 0))
    nombres = sorted(estratos)
    n1 = [estratos[d][PAIS_ES][0] for d in nombres]
    n0 = [estratos[d][PAIS_US][0] for d in nombres]
    informa = [a > 0 and b > 0 for a, b in zip(n1, n0)]
    en_estratos = sum(a for a, i in zip(n1, informa) if i)
    salida = {"calculado": True, "estratos": len(nombres), "estratos_informativos": sum(informa),
              "casos_ES": c_es["n"], "casos_ES_un_nombre_ps": sum(n1), "casos_ES_en_estratos": en_estratos,
              "casos_US_un_nombre_ps": sum(n0), "casos_US_en_estratos": sum(b for b, i in zip(n0, informa) if i),
              "cobertura_ES": proporcion(en_estratos, c_es["n"])}
    for medida, idx in (("graves", 1), ("exp", 2)):
        salida[medida] = mh_diferencia_riesgos([estratos[d][PAIS_ES][idx] for d in nombres], n1,
                                               [estratos[d][PAIS_US][idx] for d in nombres], n0)
    return salida


def _territorios(por_pais, c_es, c_us):
    salida = {t: describir(por_pais.get(t, vacio())) for t in TERRITORIOS_EEUU}
    pr = por_pais.get(PAIS_CONTROL, vacio())
    salida["PR_menos_US"] = comparar(pr, c_us, PAIS_CONTROL, PAIS_US)
    salida["ES_menos_PR"] = comparar(c_es, pr, PAIS_ES, PAIS_CONTROL)
    return salida


def _fuera_de_eeuu(pais):
    return pais not in (PAIS_US, "") and pais not in TERRITORIOS_EEUU and pais is not None


def _rango(por_pais, c_us):
    minimo = config.GEOGRAFIA_MIN_REPORTES_PAIS
    paises = {p: c for p, c in por_pais.items() if _fuera_de_eeuu(p) and c["n"] >= minimo}
    detalle = {}
    for p, c in sorted(paises.items()):
        detalle[p] = {"n": c["n"], "graves": proporcion(c["graves"], c["n"]), "exp": proporcion(c["exp"], c["n"]),
                      "dif_graves_pp_frente_a_US": diferencia(c["graves"], c["n"], c_us["graves"], c_us["n"])["dif_pp"],
                      "dif_exp_pp_frente_a_US": diferencia(c["exp"], c["n"], c_us["exp"], c_us["n"])["dif_pp"]}
    pct = {m: [d[m]["pct"] for d in detalle.values()] for m in ("graves", "exp")}

    def posicion(medida):
        if PAIS_ES not in detalle:
            return None
        return 1 + sum(v > detalle[PAIS_ES][medida]["pct"] for v in pct[medida])

    return {"min_reportes_pais": minimo, "paises": detalle, "graves_pct": cuantiles(pct["graves"]),
            "exp_pct": cuantiles(pct["exp"]),
            "posicion_ES": {"graves": posicion("graves"), "exp": posicion("exp"), "paises": len(detalle)},
            "nota": "sin US, sin territorios y sin reporter_country vacío; posición 1 = el porcentaje más alto"}


def _a2(analizables, por_pais_trim):
    cuotas = _cuotas_no_especificado(analizables)
    salida = {}
    for t in sorted(cuotas):
        nac = analizables.get((t, NACIONAL), 0)
        ne = analizables.get((t, "NO_ESPECIFICADO"), 0)
        fila = {"nacional": nac, "no_especificado": ne, "supranacional": analizables.get((t, "SUPRANACIONAL"), 0),
                "cuota_no_especificado_pct": 100 * cuotas[t]}
        for p in (PAIS_ES, PAIS_US):
            n = por_pais_trim.get((p, t), vacio())["n"]
            fila[p] = n
            fila[f"peso_{p}_pct"] = 100 * n / nac if nac else None
            fila[f"peso_{p}_con_no_especificado_pct"] = 100 * n / (nac + ne) if nac + ne else None
        salida[t] = fila
    return {"denominador": "casos analizables: NACIONAL y NO_ESPECIFICADO", "trimestres": salida}


def _r11(pob):
    grupos = (PAIS_ES, PAIS_US, PAIS_CONTROL)
    t = pob.filter(pc.is_in(pob["pais"], value_set=pa.array(grupos))).select(["pais", "occr"])
    agg = t.group_by(["pais", "occr"]).aggregate([([], "count_all")]).to_pylist()
    salida = {g: {"coincide": 0, "otro_pais": 0, "nulo": 0, "n": 0, "otros_paises": {}} for g in grupos}
    for f in agg:
        s = salida[f["pais"]]
        s["n"] += f["count_all"]
        if f["occr"] is None:
            s["nulo"] += f["count_all"]
        elif f["occr"] == f["pais"]:
            s["coincide"] += f["count_all"]
        else:
            s["otro_pais"] += f["count_all"]
            s["otros_paises"][f["occr"]] = f["count_all"]
    for s in salida.values():
        s["otros_paises"] = dict(sorted(s["otros_paises"].items(), key=lambda kv: (-kv[1], kv[0])))
    return salida


def _f2(filas_el, lista, por_pais, casos_bronce, filas_demo_geo):
    recodificados = pa.array(config.GEOGRAFIA_TRIMESTRES_RECODIFICADOS)
    ult = ultima_version(filas_el)
    dentro = pc.and_(pc.equal(nivel_geografico(ult["reporter_country"]), NACIONAL),
                     pc.invert(pc.is_in(ult["trimestre"], value_set=recodificados)))
    en_pob = ult.filter(dentro)
    exp = pc.fill_null(pc.equal(normalizar_rept(en_pob["rept_cod"]), REPT_EXP), False)
    agg = pa.table({"pais": pais_curado(en_pob["reporter_country"]), "e": pc.cast(exp, pa.int8())}) \
        .group_by("pais").aggregate([([], "count_all"), ("e", "sum")]).to_pylist()
    elim = {f["pais"]: (f["count_all"], int(f["e_sum"] or 0)) for f in agg}
    paises = {}
    for p in sorted(set(elim) | {PAIS_ES, PAIS_US}):
        e, e_exp = elim.get(p, (0, 0))
        despues = por_pais.get(p, vacio())["n"]
        paises[p] = {"eliminados": e, "eliminados_exp": e_exp, "casos_despues": despues,
                     "fraccion": proporcion(e, despues + e)}
    f = {p: paises[p]["fraccion"]["pct"] or 0.0 for p in (PAIS_ES, PAIS_US)}
    con_demo = ult.num_rows
    return {
        "definicion": ("casos eliminados cuya última versión antes de la exclusión cae en la población, "
                       "por país, sobre los casos de ese país antes de la exclusión"),
        "ids_validos_en_lista": len(lista), "casos_eliminados_con_demo": con_demo,
        "casos_eliminados_en_poblacion": en_pob.num_rows,
        "cuadre": {"casos_bronce": casos_bronce, "casos_demo_geo": filas_demo_geo,
                   "cuadra": casos_bronce - con_demo == filas_demo_geo},
        "paises": paises, "suma_f_ES_US_pp": f[PAIS_ES] + f[PAIS_US],
    }


def _salen(filas_s, recod, por_pais):
    ult = ultima_version(filas_s).select(["caseid", "reporter_country"])
    ult = ult.append_column("pais_previo", pais_curado(ult["reporter_country"])).drop_columns(["reporter_country"])
    unidos = ult.join(recod.select(["caseid", "g", "e"]), "caseid", join_type="inner")
    agg = unidos.group_by("pais_previo").aggregate([([], "count_all"), ("g", "sum"), ("e", "sum")]).to_pylist()
    salen = {f["pais_previo"]: (f["count_all"], int(f["g_sum"] or 0), int(f["e_sum"] or 0)) for f in agg}
    minimo = config.GEOGRAFIA_MIN_REPORTES_PAIS
    rango = {p for p, c in por_pais.items() if _fuera_de_eeuu(p) and c["n"] >= minimo}
    paises = {}
    for p in sorted(rango | {PAIS_ES, PAIS_US} | set(TERRITORIOS_EEUU)):
        n, g, e = salen.get(p, (0, 0, 0))
        q = por_pais.get(p, vacio())
        paises[p] = {"salen": n, "quedan": q["n"], "fraccion": proporcion(n, n + q["n"]),
                     "salen_graves": proporcion(g, n), "salen_exp": proporcion(e, n),
                     "dif_graves_salen_menos_quedan_pp": diferencia(g, n, q["graves"], q["n"])["dif_pp"],
                     "dif_exp_salen_menos_quedan_pp": diferencia(e, n, q["exp"], q["n"])["dif_pp"],
                     "en_rango": p in rango}
    en_rango = [v for p, v in paises.items() if v["en_rango"]]
    return {
        "definicion": ("casos con alguna versión dentro de la población, cuya última versión cae en los "
                       "trimestres recodificados; país de la versión más reciente dentro de la población; "
                       "grave y EXP de la última versión"),
        "total": int(sum(v[0] for v in salen.values())),
        "paises": paises,
        "rango_fraccion_max_pct": max((v["fraccion"]["pct"] for v in en_rango), default=None),
        "rango_dif_graves_abs_max_pp": max((abs(v["dif_graves_salen_menos_quedan_pp"]) for v in en_rango
                                            if v["dif_graves_salen_menos_quedan_pp"] is not None), default=None),
    }


def _p12(recod, por_pais_trim, por_pais):
    ultimo = config.GEOGRAFIA_ULTIMO_TRIMESTRE_ES
    con_ultimo = {p for (p, t), c in por_pais_trim.items() if t == ultimo and c["n"] > 0}
    en_recod = set(pc.unique(recod["pais"]).to_pylist()) if recod.num_rows else set()
    eee = sorted(p for p in con_ultimo - en_recod if _fuera_de_eeuu(p))
    eu = conteos(recod, ["pais"]).get("EU", vacio())
    c_eee = sumar(*(por_pais[p] for p in eee))
    fuera = sumar(*(c for p, c in por_pais.items() if _fuera_de_eeuu(p)))
    return {"eee_derivado": eee,
            "definicion_eee": f"códigos con casos en {ultimo} y ninguno en los trimestres recodificados",
            "EU": describir(eu), "EEE": describir(c_eee), "fuera_eeuu": describir(fuera),
            "EU_menos_EEE": comparar(eu, c_eee, "EU", "EEE"),
            "EU_menos_fuera_eeuu": comparar(eu, fuera, "EU", "fuera_eeuu")}


def _cuadre(perfil, por_pais):
    t = perfil.to_table(columns=["reporter_country", "reportes"]).to_pylist()
    oro = {f["reporter_country"]: int(f["reportes"]) for f in t}
    discrepancias = {}
    for p in sorted(set(oro) | set(por_pais), key=str):
        a, b = por_pais.get(p, vacio())["n"], oro.get(p, 0)
        if a != b:
            discrepancias[p] = {"poblacion": a, "geo_perfil_paises": b}
    return {"paises": len(oro), "exacto": not discrepancias, "discrepancias": discrepancias,
            "casos_poblacion": int(sum(c["n"] for c in por_pais.values())), "reportes_oro": sum(oro.values())}


# ── Orden ─────────────────────────────────────────────────────────────────────

def main(argv=None, candado=None, rutas=None, base=None):
    parser = argparse.ArgumentParser(prog="python src/analisis/medir_sesgo_pais.py",
                                     description="Medición de solo lectura del sesgo por país (1.12).")
    parser.add_argument("--salida", help="fichero JSON (por defecto, outputs/sesgo_pais.json del repositorio)")
    parser.add_argument("--sin-s3", action="store_true", help="no calcula S3 (Mantel-Haenszel por fármaco)")
    args = parser.parse_args(argv)
    salida = Path(args.salida) if args.salida else salida_por_defecto()
    rutas = rutas_de_capas() if rutas is None else rutas
    base = config.BASE if base is None else base
    candado = config.LANZADOR_CANDADO if candado is None else candado
    try:
        fd, quien = lanzador.coger_candado(candado)
    except lanzador.CandadoInseguro as e:
        print(f"Error: candado inseguro: {e}", file=sys.stderr)
        return lanzador.SALIDA_USO
    if fd is None:
        print(f"El lanzador está en marcha ({quien}): la medición espera a que termine.", file=sys.stderr)
        return lanzador.SALIDA_OCUPADO
    try:
        lanzador.anotar_candado(fd, f"pid={os.getpid()} medir_sesgo_pais")
        resultado = medir(rutas, base, con_s3=not args.sin_s3)
    except ErrorDeUso as e:
        print(f"Error: {e}", file=sys.stderr)
        return lanzador.SALIDA_USO
    except TopeSuperado as e:
        print(f"Parada: {e}", file=sys.stderr)
        return SALIDA_TOPE
    except DatosNoValidos as e:
        print(f"Parada: {e}", file=sys.stderr)
        return SALIDA_DATOS
    finally:
        os.close(fd)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps(resultado, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Medición escrita en {salida.name}. Pico de memoria: {resultado['pico_memoria_gb']:.2f} GB.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
