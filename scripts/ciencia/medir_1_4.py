"""Medida sobre datos reales del BCPNN de la 1.4 (condición C5 del dictamen previo).

    python scripts/ciencia/medir_1_4.py [--version-prr V] [--version-pa V] [--salida ruta.json]

Sin Spark, con el candado del lanzador y solo de lectura. Lee cada tabla con una
versión Delta fija y escribe un JSON de agregados en [rutas] outputs
(medida_1.4_<id de ejecución>.json), sin rutas locales ni nombres de fármacos.

Mide, según docs/ciencia/2026-12-26_1.4-dictamen-previo.md:

- H2(c) y X4 en senales_prr_ror y senales_principio_activo.
- δ de cada `a` distinta de la tabla, hasta la máxima, frente a un oráculo propio
  en Decimal (serie de la gamma regularizada y Stirling para ln Γ, sin usar el
  cálculo del pipeline) y la propiedad 0 < δ₁₃ − δ < 0,05.
- H3, H4 y S1-S5 solo en senales_prr_ror: cruce del criterio BCPNN con el
  criterio PRR por estrato y subtramo, con las bandas de 0,05 y 0,10 en log2,
  las filas con un margen > 10^6 aparte y la sensibilidad a la ecuación 13 de
  Norén et al. (2013).

Los recuentos se hacen agrupando por las marcas, nunca filtrando por ellas (F6
de la 1.0). Una señal es una hipótesis de trabajo, no una prueba de causalidad.

Códigos de salida: 0 si las comprobaciones duras se cumplen, 1 si alguna falla,
2 de uso, 75 candado ocupado. S1-S5 son predicciones y no cambian el código.
"""

import argparse
import json
import math
import os
import resource
import sys
from decimal import Decimal, localcontext
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from src import config, lanzador, sello  # noqa: E402
from src.analisis import desproporcion  # noqa: E402

TABLAS = ("senales_prr_ror", "senales_principio_activo")
COLUMNAS = ["a", "b", "c", "d", "prr", "chi2", "es_senal", "ic", "ic025", "ic_significativo"]

# Constantes preregistradas (dictamen previo de la 1.4). No son umbrales del pipeline.
ANCHURAS = (0.05, 0.10)          # bandas F3 en log2 (§2.1)
MARGEN_MAX = 10 ** 6             # tope de los márgenes de los ceros duros (§4.3)
TOL_DELTA = 1e-9                 # |δ − oráculo| (§7, requisito 3)
TOL_E = 1e-9                     # error relativo de la E implícita (H2(c))
TOPE_IC025_A3 = 0.7569           # máximo de ic025 con a = 3 (H2(c))
TOPE_DIF_13 = 0.05               # 0 < δ₁₃ − δ < 0,05 (§7, requisito 5)
MAX_DIF_13 = 0.0493              # intervalo de lo que cambia la ecuación 13 (H4)
ALARMA_S5_PCT = 5.0              # S5
# Ceros duros de H3: subtramo y casilla que tiene que estar vacía.
CEROS_DUROS = (("3-4", "solo_bcpnn"), ("5-12", "solo_bcpnn"), ("17-19", "solo_prr"), (">=20", "solo_prr"))
SUBTRAMOS = ("3-4", "5-12", "13-16", "17-19", ">=20")
ESTRATOS = {"3-4": ("3-4",), "5-19": ("5-12", "13-16", "17-19"), ">=20": (">=20",), "total": SUBTRAMOS}
MARGENES = ("<=1e6", ">1e6")
# (es_senal, ic_significativo) → nombre de la casilla.
CASILLAS = {(True, True): "las_dos", (True, False): "solo_prr",
            (False, True): "solo_bcpnn", (False, False): "ninguna"}

# ── Oráculo de δ en Decimal ───────────────────────────────────────────────────

PRECISION = 50
PI = Decimal("3.14159265358979323846264338327950288419716939937510")
# B_2k / (2k (2k − 1)) de la serie de Stirling.
STIRLING = ((1, 12), (-1, 360), (1, 1260), (-1, 1680), (1, 1188), (-691, 360360), (1, 156), (-3617, 122400))


def _ln_gamma(z):
    """ln Γ(z) en Decimal: Stirling con z desplazado hasta 60."""
    resto = Decimal(0)
    while z < 60:
        resto += z.ln()
        z += 1
    total = (z - Decimal("0.5")) * z.ln() - z + (2 * PI).ln() / 2
    potencia = z
    for num, den in STIRLING:
        total += Decimal(num) / Decimal(den) / potencia
        potencia *= z * z
    return total - resto


def _p_gamma(s, x, ln_gamma_s1):
    """P(s, x) por la serie x^s e^−x / Γ(s + 1) · Σ x^k / ((s + 1)…(s + k))."""
    termino = suma = Decimal(1)
    k = 0
    while True:
        k += 1
        termino *= x / (s + k)
        suma += termino
        if s + k > x and termino < suma * Decimal("1e-40"):
            return (s * x.ln() - x - ln_gamma_s1).exp() * suma


def delta_oraculo(a):
    """δ(a) = log2(a + ½) − log2 G⁻¹(0,025; a + ½, 1), por Newton en Decimal."""
    with localcontext() as ctx:
        ctx.prec = PRECISION
        s = Decimal(int(a)) + Decimal("0.5")
        p = Decimal("0.025")
        ln_gamma_s1 = _ln_gamma(s + 1)
        ln_gamma_s = ln_gamma_s1 - s.ln()
        # Arranque de Wilson-Hilferty; z es el cuantil del 2,5 % de la normal.
        f = float(s)
        base = 1 - 1 / (9 * f) - 1.959963984540054 * math.sqrt(1 / (9 * f))
        x = Decimal(f * base ** 3 if base > 0 else f / 2)
        bajo, alto = Decimal(0), s * 2 + 20
        for _ in range(200):
            error = _p_gamma(s, x, ln_gamma_s1) - p
            if error < 0:
                bajo = x
            else:
                alto = x
            siguiente = x - error / ((s - 1) * x.ln() - x - ln_gamma_s).exp()
            if not bajo < siguiente < alto:
                siguiente = (bajo + alto) / 2
            if abs(siguiente - x) <= x * Decimal("1e-25"):
                return float((s.ln() - siguiente.ln()) / Decimal(2).ln())
            x = siguiente
    raise ArithmeticError(f"el oráculo no converge con a = {a}")


def delta_ecuacion_13(o):
    """Desplazamiento de la ecuación 13 de Norén et al. (2013): solo para la sensibilidad."""
    return 3.3 * (o + 0.5) ** -0.5 + 2 * (o + 0.5) ** -1.5


# ── Medidas ───────────────────────────────────────────────────────────────────

def preparar(df):
    """Añade las magnitudes reales: o (= a − ½), márgenes, N por fila, estrato y margen."""
    d = df.copy()
    d["o"] = d["a"] - 0.5
    d["n_farmaco"] = d["a"] + d["b"] - 1.0
    d["n_reaccion"] = d["a"] + d["c"] - 1.0
    d["n"] = d["a"] + d["b"] + d["c"] + d["d"] - 0.5
    d["subtramo"] = np.select([d["o"] <= 4, d["o"] <= 12, d["o"] <= 16, d["o"] <= 19],
                              list(SUBTRAMOS[:4]), SUBTRAMOS[4])
    grande = (d["n_farmaco"] > MARGEN_MAX) | (d["n_reaccion"] > MARGEN_MAX)
    d["margen"] = np.where(grande, MARGENES[1], MARGENES[0])
    return d


def h2c(d, umbral):
    """H2(c) y X4 de una tabla preparada."""
    marca = d["ic025"] > umbral
    cruce = d.assign(_marca=marca).groupby(["ic_significativo", "_marca"], dropna=False).size()
    distintas = sum(int(n) for (ic, m), n in cruce.items() if pd.isna(ic) or bool(ic) != bool(m))
    e_tabla = d["n_farmaco"] * d["n_reaccion"] / d["n"]
    e_implicita = d["a"] / np.exp2(d["ic"]) - 0.5
    error_e = (e_implicita - e_tabla).abs() / e_tabla
    tope_ic = np.log2(2 * d["o"] + 1)
    con_3 = d.loc[d["o"] == 3, "ic025"]
    max_a3 = float(con_3.max()) if len(con_3) else None
    tope_exacto_a3 = math.log2(7) - delta_oraculo(3)
    return {
        "filas": int(len(d)),
        "marca_distinta_de_ic025_mayor_que_umbral": distintas,
        "ic025_no_menor_que_ic": int((~(d["ic025"] < d["ic"])).sum()),
        "ic_no_finito": int((~np.isfinite(d["ic"])).sum()),
        "ic025_no_finito": int((~np.isfinite(d["ic025"])).sum()),
        "ic_significativo_nulo": int(d["ic_significativo"].isna().sum()),
        "a_real_menor_que_3": int((d["o"] < 3).sum()),
        "a_real_no_entera": int((d["o"] != np.floor(d["o"])).sum()),
        "max_ic025_con_a_3": max_a3,
        "max_ic025_con_a_3_supera_0.7569": bool(max_a3 is not None and max_a3 > TOPE_IC025_A3),
        "tope_exacto_ic025_con_a_3": tope_exacto_a3,
        "ic025_con_a_3_sobre_el_tope_exacto": int((con_3 > tope_exacto_a3).sum()),
        "ic_mayor_que_log2_2a_mas_1": int((d["ic"] > tope_ic).sum()),
        "max_ic_menos_log2_2a_mas_1": float((d["ic"] - tope_ic).max()),
        "x4_max_error_relativo_E": float(error_e.max()),
        "x4_filas_con_error_E_sobre_1e-9": int((~(error_e <= TOL_E)).sum()),
        "n_min": float(d["n"].min()),
        "n_max": float(d["n"].max()),
    }


def delta_de_la_tabla(d):
    """δ de cada `a` distinta (ic − ic025 de la tabla y la del pipeline) frente al oráculo."""
    implicita = (d["ic"] - d["ic025"]).groupby(d["o"].astype("int64")).agg(["first", "min", "max"])
    valores = [int(a) for a in implicita.index]
    oraculo = {a: delta_oraculo(a) for a in valores}
    pipeline = {a: desproporcion.delta_ic025(a) for a in valores}
    error_tabla = {a: max(abs(implicita.at[a, "min"] - oraculo[a]), abs(implicita.at[a, "max"] - oraculo[a]))
                   for a in valores}
    dif13 = {a: delta_ecuacion_13(a) - oraculo[a] for a in valores}
    return {
        "valores_distintos_de_a": len(valores),
        "a_maxima": valores[-1],
        "max_error_tabla_frente_al_oraculo": float(max(error_tabla.values())),
        "max_error_pipeline_frente_al_oraculo": float(max(abs(pipeline[a] - oraculo[a]) for a in valores)),
        "mayores_a": [{"a": a, "delta_oraculo": oraculo[a], "delta_pipeline": pipeline[a],
                       "delta_tabla": float(implicita.at[a, "first"]), "error_tabla": float(error_tabla[a])}
                      for a in valores[::-1][:3]],
        "delta13_menos_delta_min": float(min(dif13.values())),
        "delta13_menos_delta_max": float(max(dif13.values())),
        "delta13_menos_delta_fuera_de_0_0.05": int(sum(not 0 < v < TOPE_DIF_13 for v in dif13.values())),
    }


def _agrupar(d, w, umbral):
    """Recuentos por margen, subtramo, banda de cada criterio y las dos marcas."""
    banda_ic = (d["ic025"] - umbral).abs() <= w
    with np.errstate(divide="ignore", invalid="ignore"):
        banda_prr = ((np.log2(d["prr"] / config.SENAL_PRR_MIN).abs() <= w)
                     | (np.log2(d["chi2"] / config.SENAL_CHI2_MIN).abs() <= w))
    return d.assign(banda_ic=banda_ic, banda_prr=banda_prr) \
        .groupby(["margen", "subtramo", "banda_ic", "banda_prr", "es_senal", "ic_significativo"],
                 dropna=False).size().reset_index(name="n")


def _cruce(g):
    """Las cuatro casillas PRR × BCPNN de un trozo de la tabla agrupada."""
    casillas = {nombre: 0 for nombre in CASILLAS.values()}
    casillas["sin_marca"] = 0
    for es, ic, n in zip(g["es_senal"], g["ic_significativo"], g["n"]):
        clave = "sin_marca" if pd.isna(es) or pd.isna(ic) else CASILLAS[(bool(es), bool(ic))]
        casillas[clave] += int(n)
    casillas["total"] = int(g["n"].sum())
    casillas["prr"] = casillas["las_dos"] + casillas["solo_prr"]
    casillas["bcpnn"] = casillas["las_dos"] + casillas["solo_bcpnn"]
    return casillas


def _tramo(g, subtramos, margen=None):
    elegidas = g["subtramo"].isin(subtramos)
    if margen is not None:
        elegidas &= g["margen"] == margen
    return g[elegidas]


def h3(g):
    """Cruce por subtramo y estrato, por margen y sin separar, con las bandas y fuera de ellas."""
    fuera = g[~g["banda_ic"] & ~g["banda_prr"]]
    salida = {}
    for vista, tabla in (("con_las_bandas", g), ("fuera_de_las_bandas", fuera)):
        salida[vista] = {}
        for margen in (None, *MARGENES):
            tramos = {s: _cruce(_tramo(tabla, (s,), margen)) for s in SUBTRAMOS}
            tramos.update({e: _cruce(_tramo(tabla, ss, margen)) for e, ss in ESTRATOS.items()})
            salida[vista][margen or "todas"] = tramos
    return salida


def ceros_duros(cruces):
    """Casillas de H3 que tienen que estar vacías (con márgenes ≤ 10^6) y, aparte, las demás."""
    con = cruces["con_las_bandas"]
    return [{"subtramo": s, "casilla": c, "margenes_<=1e6": con[MARGENES[0]][s][c],
             "margenes_>1e6": con[MARGENES[1]][s][c]} for s, c in CEROS_DUROS]


def extremos_de_lo_que_rompe(d):
    """Si un cero duro falla (X3): extremos agregados de a y de los márgenes de esas filas."""
    salida = {}
    g = d[d["margen"] == MARGENES[0]].groupby(["subtramo", "es_senal", "ic_significativo"])
    for (subtramo, es, ic), filas in g:
        casilla = CASILLAS[(bool(es), bool(ic))]
        if (subtramo, casilla) in CEROS_DUROS:
            salida[f"{subtramo} {casilla}"] = {
                c: [float(filas[c].min()), float(filas[c].max())]
                for c in ("o", "n_farmaco", "n_reaccion", "ic025", "prr", "chi2")}
    return salida


def h4_bandas(g):
    """Por estrato y criterio: marcadas, en banda, marcadas en banda y su porcentaje (S5)."""
    salida = {}
    for estrato, subtramos in ESTRATOS.items():
        tramo = _tramo(g, subtramos)
        salida[estrato] = {}
        for criterio, marca, banda in (("bcpnn", "ic_significativo", "banda_ic"),
                                       ("prr", "es_senal", "banda_prr")):
            por_marca = tramo.groupby([marca, banda], dropna=False)["n"].sum()
            marcadas = int(sum(n for (m, _), n in por_marca.items() if not pd.isna(m) and m))
            en_banda = int(sum(n for (_, b), n in por_marca.items() if b))
            ambas = int(sum(n for (m, b), n in por_marca.items() if not pd.isna(m) and m and b))
            pct = 100 * ambas / marcadas if marcadas else None
            salida[estrato][criterio] = {
                "filas": int(tramo["n"].sum()), "marcadas": marcadas, "en_banda": en_banda,
                "marcadas_en_banda": ambas, "pct_marcadas_en_banda": pct,
                "alarma_S5": bool(pct is not None and pct > ALARMA_S5_PCT)}
    return salida


def h4_ecuacion_13(d, umbral):
    """Cuántas marcas BCPNN cambian con la ecuación 13 en lugar de la δ exacta."""
    con_13 = (d["ic"] - delta_ecuacion_13(d["o"])) > umbral
    t = d.assign(con_13=con_13)
    salida = {}
    for estrato, subtramos in ESTRATOS.items():
        tramo = t[t["subtramo"].isin(subtramos)]
        por_marca = tramo.groupby(["ic_significativo", "con_13"]).size()
        exactas = int(sum(n for (ic, _), n in por_marca.items() if ic))
        aproximadas = int(sum(n for (_, ap), n in por_marca.items() if ap))
        a_menos = int(por_marca.get((True, False), 0))
        a_mas = int(por_marca.get((False, True), 0))
        cambian = tramo.loc[tramo["ic_significativo"].astype(bool) != tramo["con_13"], "ic025"]
        salida[estrato] = {
            "marcadas_exacta": exactas, "marcadas_ecuacion_13": aproximadas,
            "de_mas_a_menos": a_menos, "de_menos_a_mas": a_mas,
            "pct_de_las_marcadas_que_cambian": 100 * (a_menos + a_mas) / exactas if exactas else None,
            "ic025_min_de_las_que_cambian": float(cambian.min()) if len(cambian) else None,
            "ic025_max_de_las_que_cambian": float(cambian.max()) if len(cambian) else None,
            "cambian_fuera_de_0_0.0493": int((~((cambian > umbral) & (cambian <= MAX_DIF_13))).sum())}
    return salida


def _razon(x, y):
    return x / y if y else None


def predicciones(d, g):
    """S1-S4 y las discordancias de 5-19: predicciones sobre FAERS, no falsan nada."""
    cruces = h3(g)["con_las_bandas"]["todas"]
    por_a = {}
    tabla = d[d["o"] <= 20].groupby(["o", "es_senal", "ic_significativo"]).size()
    for a in range(3, 21):
        casillas = {nombre: int(tabla.get((float(a), *marcas), 0)) for marcas, nombre in CASILLAS.items()}
        casillas["prr"] = casillas["las_dos"] + casillas["solo_prr"]
        casillas["pct_prr_sin_bcpnn"] = (100 * casillas["solo_prr"] / casillas["prr"]) if casillas["prr"] else None
        por_a[str(a)] = casillas
    pcts = [por_a[str(a)]["pct_prr_sin_bcpnn"] for a in range(3, 13)]
    inversiones = [a for a, (x, y) in enumerate(zip(pcts, pcts[1:]), start=3)
                   if x is not None and y is not None and y > x]
    s1 = _razon(cruces["3-4"]["solo_prr"], cruces["3-4"]["prr"])
    s3 = _razon(cruces[">=20"]["bcpnn"], cruces[">=20"]["prr"])
    total = cruces["total"]
    return {
        "S1_pct_prr_sin_bcpnn_en_3-4": None if s1 is None else 100 * s1,
        "S1_se_cumple": bool(s1 is not None and 0.25 <= s1 <= 0.75),
        "S2_pct_por_a_de_3_a_12": pcts, "S2_inversiones_tras_a": inversiones,
        "S2_se_cumple": bool(None not in pcts and len(inversiones) <= 1 and pcts[-1] < pcts[0]),
        "S3_bcpnn": cruces[">=20"]["bcpnn"], "S3_prr": cruces[">=20"]["prr"],
        "S3_pct_mas_bcpnn_que_prr_en_>=20": None if s3 is None else 100 * (s3 - 1),
        "S3_se_cumple": bool(s3 is not None and s3 >= 1.10),
        "S4_bcpnn": total["bcpnn"], "S4_prr": total["prr"], "S4_se_cumple": total["bcpnn"] < total["prr"],
        "discordancias_5-19": {"solo_prr_en_5-12": cruces["5-12"]["solo_prr"],
                               "solo_bcpnn_en_13-19": cruces["13-16"]["solo_bcpnn"] + cruces["17-19"]["solo_bcpnn"]},
        "cruce_por_a": por_a,
    }


def medir(tablas, umbral):
    """Todas las medidas a partir de {nombre: DataFrame con COLUMNAS}. Sin leer nada."""
    preparadas = {nombre: preparar(df) for nombre, df in tablas.items()}
    res = {"tablas": {nombre: {"h2c": h2c(d, umbral), "delta": delta_de_la_tabla(d)}
                      for nombre, d in preparadas.items()}}
    d = preparadas[TABLAS[0]]
    res["h3"], res["h4_bandas"] = {}, {}
    for w in ANCHURAS:
        g = _agrupar(d, w, umbral)
        res["h3"][f"w={w}"] = h3(g)
        res["h4_bandas"][f"w={w}"] = h4_bandas(g)
    base = _agrupar(d, ANCHURAS[0], umbral)
    res["ceros_duros"] = ceros_duros(res["h3"][f"w={ANCHURAS[0]}"])
    res["x3_extremos"] = extremos_de_lo_que_rompe(d)
    res["h4_ecuacion_13"] = h4_ecuacion_13(d, umbral)
    res["predicciones"] = predicciones(d, base)
    res["fallos_duros"] = fallos_duros(res)
    return res


def fallos_duros(res):
    """Comprobaciones de verificación que no se cumplen (H2(c), X4, δ, ceros de H3 y H4)."""
    fallos = []
    ceros = ("marca_distinta_de_ic025_mayor_que_umbral", "ic025_no_menor_que_ic", "ic_no_finito",
             "ic025_no_finito", "ic_significativo_nulo", "a_real_menor_que_3", "a_real_no_entera",
             "ic025_con_a_3_sobre_el_tope_exacto", "ic_mayor_que_log2_2a_mas_1",
             "x4_filas_con_error_E_sobre_1e-9")
    enes = []
    for nombre, t in res["tablas"].items():
        fallos += [f"{nombre}: {c} = {t['h2c'][c]}" for c in ceros if t["h2c"][c]]
        for c in ("max_error_tabla_frente_al_oraculo", "max_error_pipeline_frente_al_oraculo"):
            if not t["delta"][c] <= TOL_DELTA:
                fallos.append(f"{nombre}: {c} = {t['delta'][c]}")
        if t["delta"]["delta13_menos_delta_fuera_de_0_0.05"]:
            fallos.append(f"{nombre}: δ₁₃ − δ fuera de (0; 0,05)")
        enes += [t["h2c"]["n_min"], t["h2c"]["n_max"]]
    if enes and max(enes) != min(enes):
        fallos.append(f"N no es la misma en todas las filas y tablas: {min(enes)} a {max(enes)}")
    fallos += [f"cero duro de H3 en {c['subtramo']} {c['casilla']}: {c['margenes_<=1e6']}"
               for c in res["ceros_duros"] if c["margenes_<=1e6"]]
    if res["h4_ecuacion_13"]["total"]["de_menos_a_mas"]:
        fallos.append("la ecuación 13 marca filas que la δ exacta no marca")
    if res["h4_ecuacion_13"]["total"]["cambian_fuera_de_0_0.0493"]:
        fallos.append("la ecuación 13 cambia filas con ic025 fuera de (0; 0,0493]")
    return fallos


# ── Orden ─────────────────────────────────────────────────────────────────────

def leer_tabla(nombre, version=None):
    """(DataFrame, datos de trazabilidad) de una tabla de oro con la versión fija."""
    from deltalake import DeltaTable
    ruta = Path(config.RUTAS_ORO) / nombre
    version = DeltaTable(str(ruta), without_files=True).version() if version is None else version
    df = DeltaTable(str(ruta), version=version).to_pyarrow_dataset().to_table(columns=COLUMNAS).to_pandas()
    s = sello.leer(ruta)
    vale = s is not None and s["version_tabla"] == version
    return df, {"version_delta": version,
                "ejecucion": s["ejecucion"] if vale else None,
                "commit": s["commit"] if vale else None,
                "arbol_sucio": s["sucio"] if vale else None}


def main(argv=None, candado=None):
    parser = argparse.ArgumentParser(prog="python scripts/ciencia/medir_1_4.py",
                                     description="Medida agregada del BCPNN (1.4) sobre las tablas de oro.")
    parser.add_argument("--version-prr", type=int, help="versión Delta de senales_prr_ror")
    parser.add_argument("--version-pa", type=int, help="versión Delta de senales_principio_activo")
    parser.add_argument("--salida", help="fichero JSON (por defecto, en [rutas] outputs)")
    args = parser.parse_args(argv)

    candado = config.LANZADOR_CANDADO if candado is None else candado
    try:
        fd, quien = lanzador.coger_candado(candado)
    except lanzador.CandadoInseguro as e:
        print(f"Error: candado inseguro: {e}", file=sys.stderr)
        return lanzador.SALIDA_USO
    if fd is None:
        print(f"El lanzador está en marcha ({quien}): la medida espera a que termine.", file=sys.stderr)
        return lanzador.SALIDA_OCUPADO
    try:
        lanzador.anotar_candado(fd, f"pid={os.getpid()} medir_1_4")
        tablas, traza = {}, {}
        for nombre, version in zip(TABLAS, (args.version_prr, args.version_pa)):
            tablas[nombre], traza[nombre] = leer_tabla(nombre, version)
        commit, sucio = sello.estado_git(REPO)
        res = medir(tablas, config.SENAL_IC025_UMBRAL)
        res["trazabilidad"] = {"tablas": traza, "commit_del_script": commit, "arbol_sucio_del_script": sucio}
        res["pico_memoria_gb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 ** 2, 2)
        ejecucion = traza[TABLAS[0]]["ejecucion"] or f"v{traza[TABLAS[0]]['version_delta']}"
        destino = Path(args.salida) if args.salida else Path(config.RUTAS_OUTPUTS) / f"medida_1.4_{ejecucion}.json"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        os.close(fd)
    print(f"Medida escrita en {destino.name}; pico de memoria {res['pico_memoria_gb']} GB.")
    for fallo in res["fallos_duros"]:
        print(f"FALLA: {fallo}")
    print("Comprobaciones duras: " + ("todas se cumplen" if not res["fallos_duros"]
                                      else f"{len(res['fallos_duros'])} fallos"))
    return 1 if res["fallos_duros"] else 0


if __name__ == "__main__":
    sys.exit(main())
