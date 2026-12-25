"""
medir_normalizacion.py

Medición de la normalización de nombres de fármaco (tarea 1.1, paso 1), sin
Spark: lee las tablas Delta con deltalake y pyarrow, por lotes, con el candado
del lanzador (no corre a la vez que Spark) y un tope de memoria. Solo lee y
solo escribe agregados: ninguna grafía de fármaco sale en claro.

    python src/analisis/medir_normalizacion.py linea_base [--version-drug V] [--salida F]
    python src/analisis/medir_normalizacion.py efecto [--version-antes V] [--version-despues V]
                                                      [--version-pa V] [--salida F]

Órdenes:

- linea_base: calidad de `drugname_norm` en las filas de sospechoso principal
  (PS) de `plata/drug_curado`, antes de cambiar la curación.
  · M1 drugname_espacio_final: claves que acaban en espacio (fallo conocido de
    `curar_drug.py`, que no recorta tras quitar la puntuación final) y cuántas
    se fundirían con otra clave existente si se recortaran.
  · M2 puntuacion_final: claves cuyo último carácter visible no es letra ni
    número (el guion final, entre otros), su reparto por signo, cuántas se
    fundirían con otra clave al quitar esa cola y cuántas tienen un paréntesis
    sin cerrar.
  · M3 prod_ai: filas PS con `prod_ai` informado (no nulo ni en blanco), claves
    con y sin él, combinaciones (prod_ai con «\\») y valores distintos.
  · M4 claves PS y volumen: claves distintas, filas, claves de una sola fila y
    cuántas claves, de mayor a menor volumen, cubren los niveles de volumen
    (`[rxnorm] cobertura_min`, 99 % y 100 %).
  Más el reparto por trimestre de filas PS, prod_ai, M1 y M2.
- efecto: lo que cambia en las señales al normalizar.
  · Localidad de los cambios entre dos versiones de `oro/senales_prr_ror` y
    entre `senales_prr_ror` y `oro/senales_principio_activo` (si ya existe):
    toda combinación que cambia, aparece o desaparece tiene que pertenecer a un
    fármaco cuyo volumen cambia o a una reacción cuyo volumen cambia. Las que
    no, son «violaciones» (lo esperado es 0).
  · N igual en las dos tablas de oro (D2 del plan: las grafías sin principio
    activo son una unidad propia, así que N no cambia).
    La clave de `senales_principio_activo` es triple (`unidad_tipo`, `unidad`,
    `rxcui_pa`; paso 7 y revisión de método de la 1.1). Para medir se une en
    una columna, «tipo␟unidad␟rxcui» (␟ = U+001F, que no está en ningún
    `unidad_tipo`; rxcui_pa nulo, sin principio activo, como texto vacío), y
    `senales_prr_ror` se lee como «sin_pa␟drugname_norm␟». Así una grafía sin
    principio activo se compara con la misma grafía de la tabla por nombre, un
    principio activo no coincide nunca con una grafía aunque se llamen igual y
    dos principios activos con el mismo nombre y distinto RxCUI son dos unidades.
  · Cobertura por principio activo en las filas PS de `drug_curado`, por
    origen (`pa_origen`) y por trimestre, frente a `[rxnorm] cobertura_min`
    (D9 del plan: cobertura por filas PS tras deduplicar) y, aparte, por claves
    distintas de `drugname_norm` (C3 del dictamen final).
  · H6 en código (C3): desacuerdo entre `prod_ai` y nombre = filas PS
    `conflicto` ÷ (`conflicto` + filas PS `prod_ai` cuyo `drugname_norm` también
    resuelve sin ambigüedad), y los conflictos por tipo, repetidos desde el
    diccionario de equivalencias (el mismo que leyó `curar_drug.py`). Solo
    recuentos de filas y de pares de claves, sin grafías.
  · Localidad entre dos versiones de `oro/senales_principio_activo` (la última y
    la anterior por defecto), con el tamaño de cada una en unidades y
    combinaciones.

La tabla de señales se lee tal como la escribe `prr_ror.py` (docs/criterio.md,
«Tabla 2x2 y corrección»; PRR de Evans et al. 2001, ROR de Rothman et al.
2004): a, b y c llevan +0,5 y d = N − a − b − c + 0,5, así que:

- N = a + b + c + d − 0,5 (las cuatro casillas suman N + 0,5);
- reportes del fármaco = a + b − 1 y reportes de la reacción = a + c − 1.

Con eso la medición no necesita volver a plata para saber el volumen de cada
fármaco y de cada reacción. Un cambio en a, b o c de una combinación solo puede
venir de su fármaco o de su reacción; d cambia además con N, que se mide aparte.

El volumen PS son filas de `drug_curado` con `rol` = PS (D9). No son reportes
distintos: un reporte con dos filas PS cuenta dos.

Esto mide la calidad de los nombres y el efecto de normalizarlos en la tabla de
señales. Una señal es una hipótesis de trabajo, no una prueba de causalidad, y
una tasa de notificación no es una incidencia.

Códigos de salida: 0 bien, 2 de uso (tabla o columnas que faltan), 3 tope de
memoria superado, 75 candado ocupado.
"""

import argparse
import datetime
import json
import os
import resource
import string
import sys
import time
from fractions import Fraction
from math import ceil
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

# Raíz del repositorio en el sys.path para importar la configuración común.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import config, lanzador, sello  # noqa: E402
# El diccionario de equivalencias (1.1) importa `config` suelto: hace falta src/ en el path
# (igual que en curar_drug.py).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ingesta.fuentes import equivalencias  # noqa: E402

SALIDA_TOPE = 3

# Niveles descriptivos de la curva de volumen, además de [rxnorm] cobertura_min.
# No deciden nada: solo dicen cuántas claves hacen falta para llegar a ellos.
NIVELES_DESCRIPTIVOS = (0.99, 1.0)

# Clave de oro/senales_principio_activo (paso 7 del plan, D2, y revisión de método de la
# 1.1): unidad_tipo, unidad y rxcui_pa, que para medir se unen en CLAVE_PA. Los dos
# tipos son los de src/analisis/desproporcion.py (aquí a mano para no importar Spark; tests/test_medir_normalizacion.py los compara).
COLUMNAS_CLAVE_PA = ["unidad_tipo", "unidad", "rxcui_pa"]
TIPO_SIN_PA = "sin_pa"
SEPARADOR_CLAVE = "\x1f"
CLAVE_PA = "clave_unidad"
CLAVE_PRR = "drugname_norm"

AVISO = ("Mide la calidad de los nombres de fármaco y el efecto de normalizarlos en la "
         "tabla de señales. Solo cifras agregadas. Una señal es una hipótesis de trabajo, "
         "no una prueba de causalidad, y una tasa de notificación no es una incidencia.")

# Patrones RE2 (los de pyarrow). \s es el espacio ASCII, como el \s de Spark en
# curar_drug.py; \p{L} y \p{N} son letras y números de cualquier alfabeto.
RE_ESPACIO_FINAL = r"\s$"
RE_PUNTUACION_FINAL = r"[^\p{L}\p{N}\s]\s*$"
RE_COLA_ESPACIOS = r"\s+$"
RE_COLA_NO_ALFANUMERICA = r"[^\p{L}\p{N}]+$"
RE_PARENTESIS_SIN_CERRAR = r"\([^)]*$"
RE_ULTIMO_SIGNO = r"(?P<signo>[^\p{L}\p{N}\s])\s*$"

COLUMNAS_DRUG = ["rol", "drugname_norm", "prod_ai", "trimestre"]
COLUMNAS_PA = ["principio_activo", "pa_origen"]
COLUMNAS_SENALES = ["pt_norm", "a", "b", "c", "d", "es_senal"]


class ErrorDeUso(Exception):
    pass


class TopeSuperado(Exception):
    pass


# ── Piezas comunes ────────────────────────────────────────────────────────────

def pico_memoria_gb():
    """Pico de memoria residente del proceso, en GB (ru_maxrss va en KB en Linux)."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 ** 2


def _vigilar_memoria(memoria_gb):
    if pico_memoria_gb() > memoria_gb:
        raise TopeSuperado(f"el pico de memoria supera {memoria_gb} GB: baja [rxnorm] filas_lote")


def niveles():
    """Niveles de volumen de M4: [rxnorm] cobertura_min y los descriptivos, ordenados."""
    return sorted({config.RXNORM_COBERTURA_MIN, *NIVELES_DESCRIPTIVOS})


def _dataset(ruta, version=None):
    from deltalake import DeltaTable
    if not (Path(ruta) / "_delta_log").is_dir():
        raise ErrorDeUso(f"no existe la tabla Delta {Path(ruta).parent.name}/{Path(ruta).name}")
    return DeltaTable(str(ruta), version=version).to_pyarrow_dataset()


def _exigir_columnas(esquema, columnas, nombre):
    faltan = sorted(set(columnas) - set(esquema.names))
    if faltan:
        raise ErrorDeUso(f"a {nombre} le faltan columnas: {', '.join(faltan)}")


def _bandera(arr, patron):
    """Booleano sin nulos: True si el texto casa con el patrón."""
    return pc.fill_null(pc.match_substring_regex(arr, patron), False)


def _con_texto(arr):
    """Booleano sin nulos: True si el texto no es nulo ni está en blanco."""
    return pc.fill_null(pc.not_equal(pc.utf8_trim_whitespace(arr), ""), False)


def _entero(arr):
    return pc.cast(arr, pa.int64())


def _suma(arr):
    return int(pc.sum(_entero(arr)).as_py() or 0)


def _proporcion(parte, total):
    return parte / total if total else None


def _reducir(parciales, claves, sumas):
    """Junta agregados parciales (suma por grupo) en uno, con los mismos nombres."""
    junto = pa.concat_tables(parciales).group_by(claves).aggregate([(c, "sum") for c in sumas])
    return junto.rename_columns([n[:-4] if n.endswith("_sum") else n for n in junto.column_names])


def _agregar(tabla, claves, sumas):
    """Agrega un lote: «filas» (cuenta) y la suma de cada columna de «sumas»."""
    tabla = tabla.append_column("filas", pa.array(np.ones(tabla.num_rows, dtype=np.int64)))
    return _reducir([tabla.select(claves + ["filas"] + sumas)], claves, ["filas"] + sumas)


def _orden_trimestre(fila):
    t = fila["trimestre"]
    return (t is None, t or "")


# ── M4: claves que cubren un nivel de volumen ─────────────────────────────────

def claves_para_volumen(volumenes, niveles_pedidos):
    """Cuántas claves, de mayor a menor volumen, hacen falta para cubrir cada nivel.

    Para un nivel p y un volumen total V es el menor k tal que la suma de los k
    volúmenes mayores es ≥ p · V. El umbral se calcula con fracciones exactas
    (p como decimal escrito), sin errores de coma flotante. Sin volumen, 0.
    Las claves se dan como texto del nivel («0.95», «1.0»).
    """
    vol = np.sort(np.asarray(volumenes, dtype=np.int64))[::-1]
    total = int(vol.sum()) if vol.size else 0
    acumulado = np.cumsum(vol)
    resultado = {}
    for p in niveles_pedidos:
        if total == 0:
            resultado[str(p)] = 0
            continue
        umbral = ceil(Fraction(str(p)) * total)
        resultado[str(p)] = int(np.searchsorted(acumulado, umbral, side="left")) + 1
    return resultado


# ── Línea base ────────────────────────────────────────────────────────────────

def _agregar_drug(ruta, version, filas_lote, memoria_gb):
    """Una pasada por drug_curado: agregados por clave PS, por trimestre y totales."""
    dataset = _dataset(ruta, version)
    _exigir_columnas(dataset.schema, COLUMNAS_DRUG, "drug_curado")
    por_clave, por_trimestre, valores_pa = None, None, None
    totales = {"filas_todos_roles": 0, "espacio_todos_roles": 0, "filas_combinacion": 0}
    for lote in dataset.to_batches(columns=COLUMNAS_DRUG, batch_size=filas_lote):
        t = pa.Table.from_batches([lote])
        if not t.num_rows:
            continue
        totales["filas_todos_roles"] += t.num_rows
        totales["espacio_todos_roles"] += _suma(_bandera(t["drugname_norm"], RE_ESPACIO_FINAL))
        ps = t.filter(pc.fill_null(pc.equal(t["rol"], "PS"), False))
        if ps.num_rows:
            prod = ps["prod_ai"]
            con_pa = _con_texto(prod)
            nombre = ps["drugname_norm"]
            ps = pa.table({
                "drugname_norm": nombre,
                "trimestre": ps["trimestre"],
                "filas_con_prod_ai": _entero(con_pa),
                "filas_espacio_final": _entero(_bandera(nombre, RE_ESPACIO_FINAL)),
                "filas_puntuacion_final": _entero(_bandera(nombre, RE_PUNTUACION_FINAL)),
            })
            parcial = _agregar(ps, ["drugname_norm"], ["filas_con_prod_ai"])
            por_clave = parcial if por_clave is None else _reducir(
                [por_clave, parcial], ["drugname_norm"], ["filas", "filas_con_prod_ai"])
            sumas_t = ["filas_con_prod_ai", "filas_espacio_final", "filas_puntuacion_final"]
            parcial = _agregar(ps, ["trimestre"], sumas_t)
            por_trimestre = parcial if por_trimestre is None else _reducir(
                [por_trimestre, parcial], ["trimestre"], ["filas"] + sumas_t)
            # prod_ai informados: combinaciones y valores distintos (minúsculas,
            # sin espacios a los lados y con un solo espacio entre palabras).
            prod = pc.filter(prod, con_pa)
            totales["filas_combinacion"] += _suma(pc.fill_null(pc.match_substring(prod, "\\"), False))
            prod = pc.replace_substring_regex(pc.utf8_trim_whitespace(pc.utf8_lower(prod)), r"\s+", " ")
            nuevos = pc.unique(prod)
            valores_pa = nuevos if valores_pa is None else pc.unique(pa.concat_arrays(
                [valores_pa, nuevos.cast(valores_pa.type)]))
        _vigilar_memoria(memoria_gb)
    vacio_clave = pa.table({"drugname_norm": pa.array([], pa.string()),
                            "filas": pa.array([], pa.int64()),
                            "filas_con_prod_ai": pa.array([], pa.int64())})
    totales["valores_prod_ai"] = 0 if valores_pa is None else len(valores_pa)
    return (por_clave if por_clave is not None else vacio_clave), por_trimestre, totales


def _fusionables(nombres, recortados, mascara, filas):
    """Claves marcadas cuyo nombre recortado ya es otra clave existente (y no vacío)."""
    existentes = pc.drop_null(nombres)
    funde = pc.and_(mascara, pc.fill_null(pc.and_(
        pc.is_in(recortados, value_set=existentes), pc.not_equal(recortados, "")), False))
    return _suma(funde), int(pc.sum(pc.filter(filas, funde)).as_py() or 0)


def _filas_por_signo(nombres, mascara, filas):
    """Filas por último signo visible; los que no son puntuación ASCII van a «otro»."""
    sub_nombres, sub_filas = pc.filter(nombres, mascara), pc.filter(filas, mascara)
    if not len(sub_nombres):
        return {}
    signos = pc.struct_field(pc.extract_regex(sub_nombres, RE_ULTIMO_SIGNO), "signo")
    agrupado = pa.table({"signo": signos, "filas": sub_filas}).group_by("signo").aggregate(
        [("filas", "sum")]).to_pylist()
    reparto = {}
    for fila in agrupado:
        signo = fila["signo"] if fila["signo"] in set(string.punctuation) else "otro"
        reparto[signo] = reparto.get(signo, 0) + fila["filas_sum"]
    return dict(sorted(reparto.items()))


def linea_base(ruta_drug, version=None, filas_lote=None, memoria_gb=None):
    """M1–M4 y el reparto por trimestre sobre las filas PS de drug_curado. Solo agregados."""
    filas_lote = filas_lote or config.RXNORM_FILAS_LOTE
    memoria_gb = memoria_gb or config.RXNORM_MEMORIA_GB
    claves, por_trimestre, totales = _agregar_drug(ruta_drug, version, filas_lote, memoria_gb)
    nombres, filas, con_prod = claves["drugname_norm"], claves["filas"], claves["filas_con_prod_ai"]
    total = int(pc.sum(filas).as_py() or 0)

    espacio = _bandera(nombres, RE_ESPACIO_FINAL)
    recortado = pc.replace_substring_regex(nombres, RE_COLA_ESPACIOS, "")
    m1_claves_f, m1_filas_f = _fusionables(nombres, recortado, espacio, filas)
    m1_filas = int(pc.sum(pc.filter(filas, espacio)).as_py() or 0)

    signo = _bandera(nombres, RE_PUNTUACION_FINAL)
    sin_cola = pc.replace_substring_regex(nombres, RE_COLA_NO_ALFANUMERICA, "")
    m2_claves_f, m2_filas_f = _fusionables(nombres, sin_cola, signo, filas)
    m2_filas = int(pc.sum(pc.filter(filas, signo)).as_py() or 0)
    parentesis = _bandera(nombres, RE_PARENTESIS_SIN_CERRAR)

    con_alguno = pc.greater(con_prod, 0)
    filas_con_prod = int(pc.sum(con_prod).as_py() or 0)
    una_fila = pc.equal(filas, 1)
    mayor = pc.max(filas).as_py() if len(filas) else None

    filas_trimestre = []
    if por_trimestre is not None:
        filas_trimestre = sorted(por_trimestre.rename_columns(
            ["filas_ps" if n == "filas" else n for n in por_trimestre.column_names]).to_pylist(),
            key=_orden_trimestre)
        filas_trimestre = [{"trimestre": f["trimestre"], "filas_ps": f["filas_ps"],
                            "filas_con_prod_ai": f["filas_con_prod_ai"],
                            "filas_espacio_final": f["filas_espacio_final"],
                            "filas_puntuacion_final": f["filas_puntuacion_final"]}
                           for f in filas_trimestre]

    return {
        "filas_todos_roles": totales["filas_todos_roles"],
        "filas_ps": total,
        "m1_espacio_final": {
            "filas_todos_roles": totales["espacio_todos_roles"],
            "claves": _suma(espacio),
            "filas": m1_filas,
            "proporcion_filas": _proporcion(m1_filas, total),
            "claves_fusionables": m1_claves_f,
            "filas_fusionables": m1_filas_f,
        },
        "m2_puntuacion_final": {
            "claves": _suma(signo),
            "filas": m2_filas,
            "proporcion_filas": _proporcion(m2_filas, total),
            "filas_por_caracter": _filas_por_signo(nombres, signo, filas),
            "claves_fusionables": m2_claves_f,
            "filas_fusionables": m2_filas_f,
            "claves_parentesis_sin_cerrar": _suma(parentesis),
            "filas_parentesis_sin_cerrar": int(pc.sum(pc.filter(filas, parentesis)).as_py() or 0),
        },
        "m3_prod_ai": {
            "filas_con_prod_ai": filas_con_prod,
            "proporcion_filas": _proporcion(filas_con_prod, total),
            "claves_con_prod_ai": _suma(con_alguno),
            "claves_sin_prod_ai": len(nombres) - _suma(con_alguno),
            "claves_con_prod_ai_en_todas": _suma(pc.equal(con_prod, filas)),
            "filas_combinacion": totales["filas_combinacion"],
            "valores_distintos": totales["valores_prod_ai"],
        },
        "m4_claves_volumen": {
            "claves": len(nombres),
            "filas": total,
            "claves_para_nivel": claves_para_volumen(filas.to_numpy(), niveles()),
            "claves_una_fila": _suma(una_fila),
            "filas_claves_una_fila": int(pc.sum(pc.filter(filas, una_fila)).as_py() or 0),
            "proporcion_clave_mayor": _proporcion(mayor, total) if mayor is not None else None,
        },
        "por_trimestre": filas_trimestre,
    }


# ── Tablas de señales ─────────────────────────────────────────────────────────

def leer_senales(ruta, version=None, clave=CLAVE_PRR, memoria_gb=None):
    """Columnas de una tabla de señales necesarias para la medición."""
    memoria_gb = memoria_gb or config.RXNORM_MEMORIA_GB
    dataset = _dataset(ruta, version)
    _exigir_columnas(dataset.schema, [clave] + COLUMNAS_SENALES, Path(ruta).name)
    columnas = [clave] + COLUMNAS_SENALES
    if "ror_significativo" in dataset.schema.names:
        columnas.append("ror_significativo")
    tabla = dataset.to_table(columns=columnas)
    _vigilar_memoria(memoria_gb)
    return tabla


def con_clave_unidad(tabla, tipo=None):
    """Añade CLAVE_PA: «unidad_tipo␟unidad␟rxcui_pa» (tabla por principio activo) o, con
    `tipo`, «tipo␟drugname_norm␟» (tabla por grafía, que es toda de ese tipo y sin RxCUI).
    Un rxcui_pa nulo (unidad sin principio activo) se une como texto vacío."""
    if tipo is None:
        partes = [tabla["unidad_tipo"], tabla["unidad"], tabla["rxcui_pa"]]
    else:
        partes = [tipo, tabla[CLAVE_PRR], ""]
    clave = pc.binary_join_element_wise(*partes, SEPARADOR_CLAVE,
                                        null_handling="replace", null_replacement="")
    return tabla.append_column(CLAVE_PA, clave)


def leer_senales_pa(ruta, version=None, memoria_gb=None):
    """oro/senales_principio_activo con su clave triple unida en CLAVE_PA."""
    memoria_gb = memoria_gb or config.RXNORM_MEMORIA_GB
    dataset = _dataset(ruta, version)
    columnas = COLUMNAS_CLAVE_PA + COLUMNAS_SENALES
    _exigir_columnas(dataset.schema, columnas, Path(ruta).name)
    if "ror_significativo" in dataset.schema.names:
        columnas.append("ror_significativo")
    tabla = con_clave_unidad(dataset.to_table(columns=columnas))
    _vigilar_memoria(memoria_gb)
    return tabla


def n_de_senales(tabla, rtol=None):
    """N de una tabla de señales: a + b + c + d − 0,5 en cada fila; debe ser la misma en todas."""
    rtol = config.COMPARADOR_RTOL if rtol is None else rtol
    if not tabla.num_rows:
        return {"n": None, "n_min": None, "n_max": None, "coherente": None}
    suma = pc.subtract(pc.add(pc.add(tabla["a"], tabla["b"]), pc.add(tabla["c"], tabla["d"])), 0.5)
    extremos = pc.min_max(suma).as_py()
    n_min, n_max = extremos["min"], extremos["max"]
    coherente = abs(n_max - n_min) <= rtol * abs(n_max)
    return {"n": n_min if coherente else None, "n_min": n_min, "n_max": n_max, "coherente": coherente}


def resumen_senales(tabla, clave=CLAVE_PRR):
    """Combinaciones, señales según criterio PRR, confirmadas y con respaldo (docs/criterio.md)."""
    es = pc.fill_null(tabla["es_senal"], False)
    casos = pc.subtract(tabla["a"], 0.5)   # casos reales: a corregida − 0,5
    respaldo = pc.and_(es, pc.greater_equal(casos, config.INTERFAZ_MIN_CASOS_RESPALDO))
    confirmadas = None
    if "ror_significativo" in tabla.column_names:
        confirmadas = _suma(pc.and_(es, pc.fill_null(tabla["ror_significativo"], False)))
    return {"combinaciones": tabla.num_rows, "es_senal": _suma(es), "confirmadas": confirmadas,
            "con_respaldo": _suma(respaldo), "farmacos": pc.count_distinct(tabla[clave]).as_py(),
            "reacciones": pc.count_distinct(tabla["pt_norm"]).as_py()}


def _volumenes(tabla, clave, otra):
    """Volumen por clave: max(a + otra) − 1 (reportes del fármaco con b, de la reacción con c)."""
    t = pa.table({"k": tabla[clave], "v": pc.subtract(pc.add(tabla["a"], tabla[otra]), 1.0)})
    agrupado = t.group_by("k").aggregate([("v", "max")])
    return agrupado.select(["k", "v_max"]).rename_columns(["k", "v"])


def _afectadas(antes, despues, clave, otra):
    """Claves cuyo volumen cambia o que solo están en una de las dos tablas."""
    va = _volumenes(antes, clave, otra).rename_columns(["k", "v_antes"])
    vd = _volumenes(despues, clave, otra).rename_columns(["k", "v_despues"])
    j = va.join(vd, keys="k", join_type="full outer")
    solo_antes = pc.is_null(j["v_despues"])
    solo_despues = pc.is_null(j["v_antes"])
    cambia = pc.fill_null(pc.not_equal(j["v_antes"], j["v_despues"]), True)
    afectada = pc.or_(pc.or_(solo_antes, solo_despues), cambia)
    return {"claves": pc.filter(j["k"], afectada), "antes": va.num_rows, "despues": vd.num_rows,
            "afectados": _suma(afectada), "solo_antes": _suma(solo_antes),
            "solo_despues": _suma(solo_despues)}


def localidad(antes, despues, clave_antes, clave_despues):
    """Compara dos tablas de señales y comprueba que los cambios son locales.

    Una combinación «cambia» si cambia a, b o c (d depende también de N, que se
    mide aparte). Toda combinación que cambia, aparece o desaparece debería ser
    de un fármaco afectado (su volumen a + b − 1 cambia o solo está en una de
    las tablas) o de una reacción afectada (a + c − 1). Las demás se cuentan
    como violaciones.
    """
    def normalizar(t, clave):
        return pa.table({"farmaco": t[clave], "pt_norm": t["pt_norm"], "a": t["a"], "b": t["b"],
                         "c": t["c"], "es_senal": pc.fill_null(t["es_senal"], False)})

    a, d = normalizar(antes, clave_antes), normalizar(despues, clave_despues)
    farmacos = _afectadas(a, d, "farmaco", "b")
    reacciones = _afectadas(a, d, "pt_norm", "c")

    sufijo = {n: n for n in ("farmaco", "pt_norm")}
    a = a.rename_columns([sufijo.get(n, f"{n}_antes") for n in a.column_names])
    d = d.rename_columns([sufijo.get(n, f"{n}_despues") for n in d.column_names])
    j = a.join(d, keys=["farmaco", "pt_norm"], join_type="full outer")

    en_antes, en_despues = pc.is_valid(j["a_antes"]), pc.is_valid(j["a_despues"])
    ambos = pc.and_(en_antes, en_despues)
    solo_antes = pc.and_(en_antes, pc.invert(en_despues))
    solo_despues = pc.and_(en_despues, pc.invert(en_antes))
    distinto = pc.fill_null(pc.or_(pc.or_(pc.not_equal(j["a_antes"], j["a_despues"]),
                                          pc.not_equal(j["b_antes"], j["b_despues"])),
                                   pc.not_equal(j["c_antes"], j["c_despues"])), False)
    cambian = pc.and_(ambos, distinto)
    iguales = pc.and_(ambos, pc.invert(distinto))

    farmaco_af = pc.fill_null(pc.is_in(j["farmaco"], value_set=farmacos["claves"]), False)
    reaccion_af = pc.fill_null(pc.is_in(j["pt_norm"], value_set=reacciones["claves"]), False)
    movida = pc.or_(cambian, pc.or_(solo_antes, solo_despues))
    violaciones = pc.and_(movida, pc.invert(pc.or_(farmaco_af, reaccion_af)))

    s_antes = pc.fill_null(j["es_senal_antes"], False)
    s_despues = pc.fill_null(j["es_senal_despues"], False)
    pasan = pc.and_(ambos, pc.and_(pc.invert(s_antes), s_despues))
    dejan = pc.and_(ambos, pc.and_(s_antes, pc.invert(s_despues)))
    senal_solo_antes = pc.and_(solo_antes, s_antes)
    senal_solo_despues = pc.and_(solo_despues, s_despues)
    cambian_senal = _suma(pasan) + _suma(dejan) + _suma(senal_solo_antes) + _suma(senal_solo_despues)

    return {
        "combinaciones": {"antes": antes.num_rows, "despues": despues.num_rows,
                          "solo_antes": _suma(solo_antes), "solo_despues": _suma(solo_despues),
                          "iguales": _suma(iguales), "cambian": _suma(cambian)},
        "farmacos": {k: farmacos[k] for k in ("antes", "despues", "afectados", "solo_antes", "solo_despues")},
        "reacciones_afectadas": reacciones["afectados"],
        "violaciones": _suma(violaciones),
        "es_senal": {"pasan_a_senal": _suma(pasan), "dejan_de_senal": _suma(dejan),
                     "senales_solo_antes": _suma(senal_solo_antes),
                     "senales_solo_despues": _suma(senal_solo_despues),
                     "cambian": cambian_senal, "union": j.num_rows,
                     "proporcion_cambian": _proporcion(cambian_senal, j.num_rows)},
    }


def _n_iguales(n1, n2, rtol=None):
    rtol = config.COMPARADOR_RTOL if rtol is None else rtol
    if n1 is None and n2 is None:
        return None
    if n1 is None or n2 is None:
        return False
    return abs(n1 - n2) <= rtol * max(abs(n1), abs(n2))


# ── Cobertura por principio activo ────────────────────────────────────────────

def cobertura_pa(ruta_drug, version=None, filas_lote=None, memoria_gb=None):
    """Filas PS con principio activo, por origen y por trimestre (D9).

    Si drug_curado aún no tiene las columnas del principio activo (antes del
    paso 6 del plan), lo dice y no falla.
    """
    filas_lote = filas_lote or config.RXNORM_FILAS_LOTE
    memoria_gb = memoria_gb or config.RXNORM_MEMORIA_GB
    dataset = _dataset(ruta_drug, version)
    faltan = sorted(set(COLUMNAS_PA) - set(dataset.schema.names))
    if faltan:
        return {"estado": "sin_columnas", "faltan": faltan}
    _exigir_columnas(dataset.schema, ["rol", "trimestre"], "drug_curado")
    con_claves = "drugname_norm" in dataset.schema.names
    columnas = ["rol", "trimestre"] + COLUMNAS_PA + (["drugname_norm"] if con_claves else [])
    agregado, por_clave = None, None
    for lote in dataset.to_batches(columns=columnas, batch_size=filas_lote):
        t = pa.Table.from_batches([lote])
        t = t.filter(pc.fill_null(pc.equal(t["rol"], "PS"), False))
        if t.num_rows:
            origen = pc.fill_null(t["pa_origen"], "sin_origen")
            con_pa = _entero(_con_texto(t["principio_activo"]))
            parcial = _agregar(pa.table({"trimestre": t["trimestre"], "origen": origen,
                                         "filas_con_pa": con_pa}), ["trimestre", "origen"], ["filas_con_pa"])
            agregado = parcial if agregado is None else _reducir(
                [agregado, parcial], ["trimestre", "origen"], ["filas", "filas_con_pa"])
            if con_claves:
                parcial = _agregar(pa.table({"drugname_norm": t["drugname_norm"], "origen": origen,
                                             "filas_con_pa": con_pa}), ["drugname_norm", "origen"],
                                   ["filas_con_pa"])
                por_clave = parcial if por_clave is None else _reducir(
                    [por_clave, parcial], ["drugname_norm", "origen"], ["filas", "filas_con_pa"])
        _vigilar_memoria(memoria_gb)
    grupos = [] if agregado is None else agregado.to_pylist()
    por_origen, por_trimestre = {}, {}
    for g in grupos:
        o = por_origen.setdefault(g["origen"], {"filas": 0, "filas_con_pa": 0})
        t = por_trimestre.setdefault(g["trimestre"], {"filas_ps": 0, "filas_con_pa": 0})
        o["filas"] += g["filas"]
        o["filas_con_pa"] += g["filas_con_pa"]
        t["filas_ps"] += g["filas"]
        t["filas_con_pa"] += g["filas_con_pa"]
    filas_ps = sum(o["filas"] for o in por_origen.values())
    con_pa = sum(o["filas_con_pa"] for o in por_origen.values())
    trimestres = sorted(({"trimestre": k, **v, "cobertura": _proporcion(v["filas_con_pa"], v["filas_ps"])}
                         for k, v in por_trimestre.items()), key=_orden_trimestre)
    cobertura = _proporcion(con_pa, filas_ps)
    return {
        "estado": "medida",
        "filas_ps": filas_ps,
        "filas_con_pa": con_pa,
        "cobertura": cobertura,
        "cobertura_min": config.RXNORM_COBERTURA_MIN,
        "cumple": None if cobertura is None else cobertura >= config.RXNORM_COBERTURA_MIN,
        "por_origen": dict(sorted(por_origen.items())),
        "por_trimestre": trimestres,
        "cobertura_trimestre_min": min((t["cobertura"] for t in trimestres), default=None),
        "claves": _cobertura_claves(por_clave) if con_claves else {"estado": "sin_columna_drugname_norm"},
    }


def _cobertura_claves(por_clave):
    """Cobertura por claves distintas de `drugname_norm` en las filas PS (C3, D9).

    Una clave está «cubierta del todo» si todas sus filas PS tienen principio activo y «cubierta
    en parte» si lo tienen algunas. La cifra principal es la primera (la más estricta). También
    cuenta las claves por origen: una clave con filas de varios orígenes cuenta en cada uno.
    """
    if por_clave is None or not por_clave.num_rows:
        return {"estado": "medida", "claves_ps": 0, "claves_cubiertas_del_todo": 0,
                "claves_cubiertas_en_parte": 0, "claves_sin_principio_activo": 0,
                "cobertura_claves": None, "cobertura_claves_alguna_fila": None, "por_origen": {}}
    por_origen = {}
    for g in por_clave.group_by("origen").aggregate([("filas", "count")]).to_pylist():
        por_origen[g["origen"]] = {"claves": g["filas_count"]}
    claves = por_clave.group_by("drugname_norm").aggregate([("filas", "sum"), ("filas_con_pa", "sum")])
    total = claves.num_rows
    del_todo = _suma(pc.equal(claves["filas_sum"], claves["filas_con_pa_sum"]))
    alguna = _suma(pc.greater(claves["filas_con_pa_sum"], 0))
    return {"estado": "medida", "claves_ps": total, "claves_cubiertas_del_todo": del_todo,
            "claves_cubiertas_en_parte": alguna - del_todo, "claves_sin_principio_activo": total - alguna,
            "cobertura_claves": _proporcion(del_todo, total),
            "cobertura_claves_alguna_fila": _proporcion(alguna, total),
            "por_origen": dict(sorted(por_origen.items()))}


# ── H6 y conflictos por tipo (C3) ─────────────────────────────────────────────

COLUMNAS_PARES = ["rol", "drugname_norm", "prod_ai_norm", "pa_origen"]
ORIGENES_H6 = ("conflicto", "prod_ai")

# Tipos de conflicto entre el principio activo de `prod_ai` y el del nombre, de más a menos
# específico. Se deciden con los nombres de las unidades del diccionario (IN o IN unidos
# por « / » si es MIN), sin mirar nada más:
TIPOS_CONFLICTO = (
    "mismo_nombre_otro_rxcui",     # misma unidad con dos RxCUI distintos (p. ej. un IN y su PIN)
    "in_prod_ai_en_min_nombre",    # el IN de prod_ai es un componente de la MIN del nombre
    "in_nombre_en_min_prod_ai",    # el IN del nombre es un componente de la MIN de prod_ai
    "min_con_componente_comun",    # las dos son MIN y comparten algún IN
    "in_contenido_en_in",          # dos IN y el nombre de uno contiene al otro (sal, éster…)
    "sin_relacion_aparente",       # nada de lo anterior
)


def tipo_conflicto(unidad_prod_ai, unidad_nombre):
    """Tipo de un conflicto a partir de los nombres de las dos unidades (RxCUI distintos).

    Función pura sobre texto. Las unidades son IN o MIN («a / b»), como en unidades.tsv.
    """
    sep = equivalencias.SEPARADOR_UNIDAD
    p, n = set(unidad_prod_ai.split(sep)), set(unidad_nombre.split(sep))
    if unidad_prod_ai == unidad_nombre:
        return "mismo_nombre_otro_rxcui"
    if len(p) == 1 and len(n) > 1 and p <= n:
        return "in_prod_ai_en_min_nombre"
    if len(n) == 1 and len(p) > 1 and n <= p:
        return "in_nombre_en_min_prod_ai"
    if len(p) > 1 and len(n) > 1 and p & n:
        return "min_con_componente_comun"
    if len(p) == 1 and len(n) == 1 and (unidad_prod_ai in unidad_nombre or unidad_nombre in unidad_prod_ai):
        return "in_contenido_en_in"
    return "sin_relacion_aparente"


def _agregar_pares(ruta_drug, version, filas_lote, memoria_gb):
    """Filas PS `conflicto` o `prod_ai` por par (drugname_norm, prod_ai_norm, pa_origen)."""
    dataset = _dataset(ruta_drug, version)
    faltan = sorted(set(COLUMNAS_PARES) - set(dataset.schema.names))
    if faltan:
        return None, faltan
    pares = None
    claves = ["drugname_norm", "prod_ai_norm", "pa_origen"]
    for lote in dataset.to_batches(columns=COLUMNAS_PARES, batch_size=filas_lote):
        t = pa.Table.from_batches([lote])
        marca = pc.and_(pc.fill_null(pc.equal(t["rol"], "PS"), False),
                        pc.fill_null(pc.is_in(t["pa_origen"], value_set=pa.array(ORIGENES_H6)), False))
        t = t.filter(marca)
        if t.num_rows:
            parcial = _agregar(t.select(claves), claves, [])
            pares = parcial if pares is None else _reducir([pares, parcial], claves, ["filas"])
        _vigilar_memoria(memoria_gb)
    if pares is None:
        pares = pa.table({"drugname_norm": pa.array([], pa.string()), "prod_ai_norm": pa.array([], pa.string()),
                          "pa_origen": pa.array([], pa.string()), "filas": pa.array([], pa.int64())})
    return pares, []


def h6_conflictos(ruta_drug, dir_equivalencias=None, version=None, filas_lote=None, memoria_gb=None):
    """H6 (desacuerdo entre `prod_ai` y nombre) y los conflictos por tipo, desde el código.

    H6 = filas PS `conflicto` ÷ (`conflicto` + filas PS `prod_ai` cuyo `drugname_norm` también
    resuelve sin ambigüedad). Se repite la búsqueda en el diccionario de equivalencias (el que
    leyó `curar_drug.py`, por huella y sin coincidencia aproximada) para saber qué dijo cada vía.
    Si el diccionario no coincide con la tabla, `no_reproducidos` lo dice (lo esperado es 0).
    Solo cuentas: ni una grafía sale en claro.
    """
    filas_lote = filas_lote or config.RXNORM_FILAS_LOTE
    memoria_gb = memoria_gb or config.RXNORM_MEMORIA_GB
    dir_equivalencias = dir_equivalencias or config.RXNORM_EQUIVALENCIAS
    pares, faltan = _agregar_pares(ruta_drug, version, filas_lote, memoria_gb)
    if pares is None:
        return {"estado": "sin_columnas", "faltan": faltan}
    filas_eq, unidades, meta = equivalencias.leer(dir_equivalencias)
    cache = {}

    def buscar(campo, clave):
        if clave is None:
            return None
        if (campo, clave) not in cache:
            cache[(campo, clave)] = filas_eq.get((equivalencias.huella(clave), campo))
        return cache[(campo, clave)]

    def resuelve(r):
        return r is not None and r[1] != "ambiguo"

    conflicto = {"filas": 0, "pares": 0}
    doble_prod_ai = {"filas": 0, "pares": 0}
    por_tipo = {t: {"filas": 0, "pares": 0} for t in TIPOS_CONFLICTO}
    no_reproducidos = {"filas": 0, "pares": 0}
    prod_ai_otro_rxcui = {"filas": 0, "pares": 0}
    for g in pares.to_pylist():
        filas = g["filas"]
        rp, rn = buscar("prod_ai", g["prod_ai_norm"]), buscar("drugname_norm", g["drugname_norm"])
        if g["pa_origen"] == "conflicto":
            conflicto["filas"] += filas
            conflicto["pares"] += 1
            if not (resuelve(rp) and resuelve(rn)) or rp[0] == rn[0]:
                no_reproducidos["filas"] += filas
                no_reproducidos["pares"] += 1
                continue
            tipo = tipo_conflicto(unidades[rp[0]], unidades[rn[0]])
            por_tipo[tipo]["filas"] += filas
            por_tipo[tipo]["pares"] += 1
        elif resuelve(rn):
            doble_prod_ai["filas"] += filas
            doble_prod_ai["pares"] += 1
            if not resuelve(rp) or rp[0] != rn[0]:
                prod_ai_otro_rxcui["filas"] += filas
                prod_ai_otro_rxcui["pares"] += 1
    base = conflicto["filas"] + doble_prod_ai["filas"]
    return {
        "estado": "medida",
        "equivalencias": {"version_rxnorm": meta["version_rxnorm"], "fecha": meta["fecha"]},
        "h6": _proporcion(conflicto["filas"], base),
        "h6_max": config.RXNORM_H6_MAX,
        "cumple": None if not base else conflicto["filas"] / base <= config.RXNORM_H6_MAX,
        "filas_conflicto": conflicto["filas"],
        "filas_con_las_dos_vias_resueltas": base,
        "filas_prod_ai_con_nombre_resuelto": doble_prod_ai["filas"],
        "pares_conflicto": conflicto["pares"],
        "conflictos_por_tipo": por_tipo,
        "no_reproducidos": no_reproducidos,
        "prod_ai_que_no_coincide_con_el_nombre": prod_ai_otro_rxcui,
    }


# ── Efecto ────────────────────────────────────────────────────────────────────

def _version_vigente(ruta):
    from deltalake import DeltaTable
    return DeltaTable(str(ruta), without_files=True).version()


def efecto(rutas, version_antes=None, version_despues=None, version_pa=None, version_drug=None,
           filas_lote=None, memoria_gb=None, version_pa_antes=None, dir_equivalencias=None):
    """Localidad de los cambios, N igual en las dos tablas de oro, cobertura por principio activo,
    H6 con sus conflictos por tipo y localidad entre dos versiones de senales_principio_activo."""
    filas_lote = filas_lote or config.RXNORM_FILAS_LOTE
    memoria_gb = memoria_gb or config.RXNORM_MEMORIA_GB
    ruta_prr = Path(rutas["oro"]) / "senales_prr_ror"
    ruta_pa = Path(rutas["oro"]) / "senales_principio_activo"
    ruta_drug = Path(rutas["plata"]) / "drug_curado"
    if not (ruta_prr / "_delta_log").is_dir():
        raise ErrorDeUso("no existe la tabla Delta oro/senales_prr_ror")

    despues = _version_vigente(ruta_prr) if version_despues is None else version_despues
    antes = version_antes if version_antes is not None else (despues - 1 if despues >= 1 else None)
    prr = leer_senales(ruta_prr, despues, CLAVE_PRR, memoria_gb)
    n_prr = n_de_senales(prr)
    resultado = {"senales_prr_ror": {"version": despues, "resumen": resumen_senales(prr, CLAVE_PRR),
                                     "n": n_prr}}

    if antes is None:
        resultado["localidad_versiones"] = {"estado": "sin_version_anterior"}
    else:
        previa = leer_senales(ruta_prr, antes, CLAVE_PRR, memoria_gb)
        n_previa = n_de_senales(previa)
        resultado["localidad_versiones"] = {
            "versiones": {"antes": antes, "despues": despues},
            "n": {"antes": n_previa["n"], "despues": n_prr["n"], "igual": _n_iguales(n_previa["n"], n_prr["n"])},
            "resumen_antes": resumen_senales(previa, CLAVE_PRR),
            **localidad(previa, prr, CLAVE_PRR, CLAVE_PRR),
        }
        del previa
        _vigilar_memoria(memoria_gb)

    if not (ruta_pa / "_delta_log").is_dir():
        resultado["senales_principio_activo"] = {"estado": "ausente"}
        resultado["n_igual"] = {"estado": "sin_tabla_pa"}
        resultado["localidad_pa"] = {"estado": "sin_tabla_pa"}
        resultado["localidad_pa_versiones"] = {"estado": "sin_tabla_pa"}
    else:
        v_pa = _version_vigente(ruta_pa) if version_pa is None else version_pa
        tabla_pa = leer_senales_pa(ruta_pa, v_pa, memoria_gb)
        n_pa = n_de_senales(tabla_pa)
        resultado["senales_principio_activo"] = {"estado": "medida", "version": v_pa,
                                                 "clave": COLUMNAS_CLAVE_PA,
                                                 "resumen": resumen_senales(tabla_pa, CLAVE_PA), "n": n_pa}
        resultado["n_igual"] = {"estado": "medido", "n_prr_ror": n_prr["n"], "n_principio_activo": n_pa["n"],
                                "igual": _n_iguales(n_prr["n"], n_pa["n"])}
        resultado["localidad_pa"] = localidad(con_clave_unidad(prr, TIPO_SIN_PA), tabla_pa, CLAVE_PA, CLAVE_PA)
        # C3: la tabla por principio activo contra su versión anterior (por defecto, la inmediata).
        antes_pa = version_pa_antes if version_pa_antes is not None else (v_pa - 1 if v_pa >= 1 else None)
        if antes_pa is None:
            resultado["localidad_pa_versiones"] = {"estado": "sin_version_anterior"}
        else:
            previa_pa = leer_senales_pa(ruta_pa, antes_pa, memoria_gb)
            n_previa_pa = n_de_senales(previa_pa)
            resultado["localidad_pa_versiones"] = {
                "estado": "medida",
                "versiones": {"antes": antes_pa, "despues": v_pa},
                "n": {"antes": n_previa_pa["n"], "despues": n_pa["n"],
                      "igual": _n_iguales(n_previa_pa["n"], n_pa["n"])},
                "resumen_antes": resumen_senales(previa_pa, CLAVE_PA),
                "resumen_despues": resultado["senales_principio_activo"]["resumen"],
                **localidad(previa_pa, tabla_pa, CLAVE_PA, CLAVE_PA),
            }
            del previa_pa
        del tabla_pa
        _vigilar_memoria(memoria_gb)

    if (ruta_drug / "_delta_log").is_dir():
        resultado["cobertura"] = cobertura_pa(ruta_drug, version_drug, filas_lote, memoria_gb)
        resultado["cobertura"]["version_drug"] = (_version_vigente(ruta_drug) if version_drug is None
                                                  else version_drug)
        resultado["h6"] = h6_conflictos(ruta_drug, dir_equivalencias, version_drug, filas_lote, memoria_gb)
    else:
        resultado["cobertura"] = {"estado": "sin_tabla"}
        resultado["h6"] = {"estado": "sin_tabla"}
    return resultado


# ── Trazabilidad y salida ─────────────────────────────────────────────────────

def procedencia(ruta, version):
    """Versión leída y sello vigente de una tabla (sin rutas absolutas)."""
    datos = {"version_leida": version if version is not None else _version_vigente(ruta)}
    try:
        s = sello.leer(ruta)
    except Exception as e:  # la procedencia no debe tumbar la medición; se anota el fallo
        return {**datos, "sello": {"error": type(e).__name__}}
    if s is None:
        return {**datos, "sello": None}
    return {**datos, "sello": {"ejecucion": s.get("ejecucion"), "commit": s.get("commit"),
                               "sucio": s.get("sucio"), "version_tabla": s.get("version_tabla"),
                               "trimestres": s.get("trimestres")}}


def escribir_json(datos, salida):
    """Escribe el JSON de forma atómica (temporal y renombrado)."""
    salida = Path(salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    temporal = salida.with_name(f".{salida.name}.tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporal, salida)


def _imprimir_linea_base(r):
    m1, m2, m3, m4 = (r["m1_espacio_final"], r["m2_puntuacion_final"], r["m3_prod_ai"],
                      r["m4_claves_volumen"])
    print(f"Filas PS: {r['filas_ps']:,} de {r['filas_todos_roles']:,}")
    print(f"M1 espacio final: {m1['claves']:,} claves, {m1['filas']:,} filas; "
          f"fusionables {m1['claves_fusionables']:,} claves ({m1['filas_fusionables']:,} filas)")
    print(f"M2 puntuación final: {m2['claves']:,} claves, {m2['filas']:,} filas; "
          f"fusionables {m2['claves_fusionables']:,} claves ({m2['filas_fusionables']:,} filas)")
    print(f"M3 prod_ai: {m3['filas_con_prod_ai']:,} filas ({(m3['proporcion_filas'] or 0):.4%})")
    print(f"M4: {m4['claves']:,} claves; claves por nivel {m4['claves_para_nivel']}")


def _imprimir_efecto(r):
    print(f"senales_prr_ror v{r['senales_prr_ror']['version']}: {r['senales_prr_ror']['resumen']}")
    lv = r["localidad_versiones"]
    if "violaciones" in lv:
        print(f"Localidad entre versiones {lv['versiones']}: violaciones {lv['violaciones']}, "
              f"N igual {lv['n']['igual']}, cambian es_senal {lv['es_senal']['cambian']:,}")
    print(f"N igual en las dos tablas de oro: {r['n_igual']}")
    print(f"Cobertura: {r['cobertura'].get('cobertura', r['cobertura'].get('estado'))}")
    claves = r["cobertura"].get("claves", {})
    if claves.get("estado") == "medida":
        print(f"Cobertura por claves distintas: {claves['cobertura_claves']} "
              f"({claves['claves_cubiertas_del_todo']:,} de {claves['claves_ps']:,})")
    h6 = r["h6"]
    if h6.get("estado") == "medida":
        print(f"H6: {h6['h6']} (máximo {h6['h6_max']}); conflictos {h6['filas_conflicto']:,} filas; "
              f"por tipo {{{', '.join(f'{k}: {v['filas']:,}' for k, v in h6['conflictos_por_tipo'].items())}}}; "
              f"no reproducidos {h6['no_reproducidos']['filas']:,}")
    lp = r["localidad_pa_versiones"]
    if "violaciones" in lp:
        print(f"Localidad entre versiones de senales_principio_activo {lp['versiones']}: "
              f"violaciones {lp['violaciones']}, N igual {lp['n']['igual']}, "
              f"unidades {lp['resumen_antes']['farmacos']:,} -> {lp['resumen_despues']['farmacos']:,}, "
              f"combinaciones {lp['combinaciones']['antes']:,} -> {lp['combinaciones']['despues']:,}")


def main(argv=None, candado=None, rutas=None):
    parser = argparse.ArgumentParser(prog="python src/analisis/medir_normalizacion.py",
                                     description="Medición de la normalización de nombres de fármaco (1.1).")
    ordenes = parser.add_subparsers(dest="orden", required=True)
    lb = ordenes.add_parser("linea_base", help="M1–M4 sobre drug_curado")
    ef = ordenes.add_parser("efecto", help="localidad, N y cobertura")
    for sub in (lb, ef):
        sub.add_argument("--version-drug", type=int, help="versión Delta de plata/drug_curado")
        sub.add_argument("--salida", help="JSON de salida (por defecto, en [rutas] comparaciones)")
    ef.add_argument("--version-antes", type=int, help="versión de senales_prr_ror «antes» (por defecto, la anterior)")
    ef.add_argument("--version-despues", type=int, help="versión de senales_prr_ror «después» (por defecto, la última)")
    ef.add_argument("--version-pa", type=int, help="versión de senales_principio_activo (por defecto, la última)")
    ef.add_argument("--version-pa-antes", type=int,
                    help="versión «antes» de senales_principio_activo (por defecto, la anterior)")
    args = parser.parse_args(argv)

    rutas = rutas or {"plata": config.RUTAS_PLATA, "oro": config.RUTAS_ORO,
                      "comparaciones": config.RUTAS_COMPARACIONES}
    salida = Path(args.salida) if args.salida else (
        Path(rutas["comparaciones"]) / f"{datetime.date.today().isoformat()}_normalizacion_{args.orden}.json")
    ruta_drug = Path(rutas["plata"]) / "drug_curado"

    candado = config.LANZADOR_CANDADO if candado is None else candado
    try:
        fd, quien = lanzador.coger_candado(candado)
    except lanzador.CandadoInseguro as e:
        print(f"Error: candado inseguro: {e}", file=sys.stderr)
        return lanzador.SALIDA_USO
    if fd is None:
        print(f"El lanzador está en marcha ({quien}): la medición espera a que termine.", file=sys.stderr)
        return lanzador.SALIDA_OCUPADO
    inicio = time.monotonic()
    try:
        lanzador.anotar_candado(fd, f"pid={os.getpid()} medir_normalizacion")
        commit, sucio = sello.estado_git(config.RAIZ_REPO)
        datos = {"orden": args.orden, "fecha": datetime.date.today().isoformat(),
                 "codigo": {"commit": commit, "sucio": sucio}, "aviso": AVISO,
                 "parametros": {"filas_lote": config.RXNORM_FILAS_LOTE, "memoria_gb": config.RXNORM_MEMORIA_GB,
                                "niveles": niveles(), "cobertura_min": config.RXNORM_COBERTURA_MIN}}
        if args.orden == "linea_base":
            medida = linea_base(ruta_drug, args.version_drug)
            datos["tablas"] = {"plata/drug_curado": procedencia(ruta_drug, args.version_drug)}
        else:
            medida = efecto(rutas, args.version_antes, args.version_despues, args.version_pa,
                            args.version_drug, version_pa_antes=args.version_pa_antes)
            datos["tablas"] = {"oro/senales_prr_ror": procedencia(Path(rutas["oro"]) / "senales_prr_ror",
                                                                  medida["senales_prr_ror"]["version"])}
            if medida["senales_principio_activo"].get("estado") == "medida":
                datos["tablas"]["oro/senales_principio_activo"] = procedencia(
                    Path(rutas["oro"]) / "senales_principio_activo", medida["senales_principio_activo"]["version"])
            if medida["cobertura"].get("estado") != "sin_tabla":
                datos["tablas"]["plata/drug_curado"] = procedencia(ruta_drug, args.version_drug)
        datos.update(medida)
        datos["pico_memoria_gb"] = round(pico_memoria_gb(), 3)
        datos["segundos"] = round(time.monotonic() - inicio, 1)
        escribir_json(datos, salida)
        (_imprimir_linea_base if args.orden == "linea_base" else _imprimir_efecto)(medida)
        print(f"Pico de memoria: {datos['pico_memoria_gb']:.2f} GB; {datos['segundos']} s. JSON: {salida.name}")
        return 0
    except ErrorDeUso as e:
        print(f"Error: {e}", file=sys.stderr)
        return lanzador.SALIDA_USO
    except TopeSuperado as e:
        print(f"Parada: {e}", file=sys.stderr)
        return SALIDA_TOPE
    finally:
        os.close(fd)


if __name__ == "__main__":
    sys.exit(main())
