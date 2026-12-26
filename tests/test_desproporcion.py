"""
test_desproporcion.py

Pruebas de src/analisis/desproporcion.py, el cálculo común de las dos tablas de
oro (1.1, paso 7): `senales_prr_ror` por grafía y `senales_principio_activo` por
principio activo (dictamen previo de la 1.1, D1 y D2).

Los valores esperados están calculados a mano a partir de la definición
publicada (PRR de Evans et al. 2001; ROR de Rothman et al. 2004) y de
docs/criterio.md: +0,5 en a, b y c; d = N − a − b − c + 0,5 con a, b y c ya
corregidas (d real − 1, fallo conocido); χ² con N. Se escriben con las casillas
corregidas literales, sin llamar a la función que se prueba.

Las pruebas de la función usan Spark en local (un núcleo); las de la forma de
prr_ror.py no.

Una señal es una hipótesis de trabajo, no una prueba de causalidad.
"""

import ast
import math
from fractions import Fraction
from pathlib import Path

import pytest

from src import config

RAIZ = Path(__file__).resolve().parents[1]
MODULO = RAIZ / "src" / "analisis" / "desproporcion.py"
PRR_ROR = RAIZ / "src" / "analisis" / "prr_ror.py"


# ── Sin Spark: forma del código ───────────────────────────────────────────────

def test_prr_ror_no_tiene_una_segunda_implementacion():
    """D1: las dos tablas salen de la misma función; prr_ror.py no calcula medidas."""
    texto = PRR_ROR.read_text(encoding="utf-8")
    arbol = ast.parse(texto)
    llamadas = [n.func.attr for n in ast.walk(arbol)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
    assert llamadas.count("calcular_senales") == 2
    assert llamadas.count("pares_por_caso") == 2
    assert "withColumn" not in llamadas
    assert "lit(0.5)" not in texto and "countDistinct" not in texto


def test_los_umbrales_solo_vienen_de_config():
    """Ni números mágicos de umbral en el módulo: solo config.SENAL_*."""
    texto = MODULO.read_text(encoding="utf-8")
    for nombre in ("SENAL_PRR_MIN", "SENAL_CASOS_MIN", "SENAL_CHI2_MIN", "SENAL_ROR_IC_INF_UMBRAL"):
        assert f"config.{nombre}" in texto, nombre
    codigo = "\n".join(l.split("#")[0] for l in texto.splitlines())
    for magico in (">= 2", ">= 3", ">= 4", "> 1", "lit(2", "lit(3", "lit(4"):
        assert magico not in codigo, magico


def test_la_formula_de_d_esta_una_sola_vez():
    """La mutación real «d_corregida» (tests/test_referencia_pipeline.py) cambia este texto."""
    texto = MODULO.read_text(encoding="utf-8")
    assert texto.count('lit(float(N)) - col("a") - col("b") - col("c") + lit(0.5)') == 1


def test_comprobar_n():
    from src.analisis import desproporcion as dp
    dp.comprobar_n(8_730_721, 8_730_721)
    with pytest.raises(dp.NDistinta):
        dp.comprobar_n(8_730_721, 8_730_720)


# ── Con Spark ─────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def spark():
    from pyspark.sql import SparkSession
    ses = (SparkSession.builder
           .appName("PharmaSignal-Tests-Desproporcion")
           .master("local[1]")
           .config("spark.driver.memory", "1g")
           .config("spark.sql.shuffle.partitions", "1")
           .config("spark.ui.enabled", "false")
           .getOrCreate())
    ses.sparkContext.setLogLevel("ERROR")
    yield ses


ESQUEMA_DRUG = "primaryid string, rol string, drugname_norm string, principio_activo string, rxcui_pa string"
ESQUEMA_REAC = "primaryid string, pt_norm string"


def _escenario(spark, a, b, c, farmaco="qqf", reaccion="qqr"):
    """drug y reac con a reportes (D, R), b reportes (D, otra reacción) y c (otro fármaco, R).

    Cada reporte de b lleva una reacción propia y cada uno de c un fármaco propio,
    así que sus combinaciones tienen a = 1 y no pasan el mínimo de casos.
    """
    drug, reac = [], []
    for i in range(a):
        drug.append((f"a{i}", "PS", farmaco, None, None))
        reac.append((f"a{i}", reaccion))
    for i in range(b):
        drug.append((f"b{i}", "PS", farmaco, None, None))
        reac.append((f"b{i}", f"otra reaccion {i}"))
    for i in range(c):
        drug.append((f"c{i}", "PS", f"otro farmaco {i}", None, None))
        reac.append((f"c{i}", reaccion))
    return spark.createDataFrame(drug, ESQUEMA_DRUG), spark.createDataFrame(reac, ESQUEMA_REAC)


def _filas(spark, a, b, c, n):
    from src.analisis import desproporcion as dp
    drug, reac = _escenario(spark, a, b, c)
    pares = dp.pares_por_caso(drug, reac, dp.CLAVE_PRR)
    return [r.asDict() for r in dp.calcular_senales(pares, dp.CLAVE_PRR, n).collect()]


def _ic(ror, a, b, c, d, signo):
    se = math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
    return math.exp(math.log(ror) + signo * 1.96 * se)


def _comprobar(fila, a, b, c, d, prr, ror, chi2):
    """Compara una fila con sus casillas corregidas y medidas calculadas a mano."""
    for k, v in (("a", a), ("b", b), ("c", c), ("d", d)):
        assert fila[k] == pytest.approx(float(v), rel=1e-12), k
    assert fila["prr"] == pytest.approx(float(prr), rel=1e-12)
    assert fila["ror"] == pytest.approx(float(ror), rel=1e-12)
    assert fila["chi2"] == pytest.approx(float(chi2), rel=1e-12)
    assert fila["ror_ic_inf"] == pytest.approx(_ic(float(ror), *map(float, (a, b, c, d)), -1), rel=1e-12)
    assert fila["ror_ic_sup"] == pytest.approx(_ic(float(ror), *map(float, (a, b, c, d)), +1), rel=1e-12)
    assert fila["ror_ic_inf"] < fila["ror"] < fila["ror_ic_sup"]


def test_tabla_conocida(spark):
    # Reales a = 4, b = 1, c = 2, N = 20 (d real = 13).
    # Corregidas: a = 4,5; b = 1,5; c = 2,5; d = 20 − 4,5 − 1,5 − 2,5 + 0,5 = 12 (d real − 1).
    # PRR = (4,5 / 6) / (2,5 / 14,5) = 0,75 · 5,8 = 4,35
    # ROR = 4,5 · 12 / (1,5 · 2,5) = 54 / 3,75 = 14,4
    # χ² = 20 · (54 − 3,75)² / (6 · 14,5 · 7 · 13,5) = 50501,25 / 8221,5 ≈ 6,1426
    # IC95 inferior = 14,4 · exp(−1,96 · √(247/180)) ≈ 1,4495 > 1
    [f] = _filas(spark, 4, 1, 2, 20)
    assert (f["drugname_norm"], f["pt_norm"]) == ("qqf", "qqr")
    _comprobar(f, Fraction(9, 2), Fraction(3, 2), Fraction(5, 2), 12, Fraction(435, 100), Fraction(144, 10),
               Fraction(5050125, 100) / Fraction(82215, 10))
    assert f["ror_ic_inf"] == pytest.approx(14.4 * math.exp(-1.96 * math.sqrt(247 / 180)), rel=1e-12)
    assert f["es_senal"] is True and f["ror_significativo"] is True


def test_b_cero(spark):
    # Reales a = 3, b = 0, c = 2, N = 20. Corregidas: 3,5; 0,5; 2,5; d = 14.
    # PRR = (3,5 / 4) / (2,5 / 16,5) = 0,875 · 6,6 = 5,775
    # ROR = 3,5 · 14 / (0,5 · 2,5) = 49 / 1,25 = 39,2
    # χ² = 20 · (49 − 1,25)² / (4 · 16,5 · 6 · 14,5) = 45601,25 / 5742 ≈ 7,9417
    [f] = _filas(spark, 3, 0, 2, 20)
    _comprobar(f, Fraction(7, 2), Fraction(1, 2), Fraction(5, 2), 14, Fraction(5775, 1000), Fraction(392, 10),
               Fraction(4560125, 100) / 5742)
    assert f["es_senal"] is True and f["ror_significativo"] is True


def test_c_cero(spark):
    # Reales a = 3, b = 2, c = 0, N = 20. Corregidas: 3,5; 2,5; 0,5; d = 14.
    # PRR = (3,5 / 6) / (0,5 / 14,5) = 50,75 / 3 ≈ 16,9167
    # ROR = 3,5 · 14 / (2,5 · 0,5) = 39,2; χ² = 45601,25 / 5742 (mismo denominador que b = 0)
    [f] = _filas(spark, 3, 2, 0, 20)
    _comprobar(f, Fraction(7, 2), Fraction(5, 2), Fraction(1, 2), 14, Fraction(5075, 300), Fraction(392, 10),
               Fraction(4560125, 100) / 5742)
    assert f["es_senal"] is True


def test_a_pequeno_queda_fuera_y_a_en_el_minimo_entra(spark):
    assert config.SENAL_CASOS_MIN == 3
    assert _filas(spark, 2, 1, 1, 20) == []
    [f] = _filas(spark, 3, 1, 1, 20)
    assert f["a"] == 3.5


def test_tabla_muy_desequilibrada(spark):
    # Reales a = 3, b = 1000, c = 5, N = 100000.
    # Corregidas: 3,5; 1000,5; 5,5; d = 100000 − 3,5 − 1000,5 − 5,5 + 0,5 = 98991.
    # PRR = (3,5 / 1004) / (5,5 / 98996,5) = 346487,75 / 5522 ≈ 62,747
    # ROR = 3,5 · 98991 / (1000,5 · 5,5) = 346468,5 / 5502,75 ≈ 62,963
    # χ² = 100000 · (346468,5 − 5502,75)² / (1004 · 98996,5 · 9 · 99991,5)
    [f] = _filas(spark, 3, 1000, 5, 100_000)
    a, b, c, d = Fraction(7, 2), Fraction(2001, 2), Fraction(11, 2), Fraction(98991)
    chi2 = 100_000 * Fraction(34096575, 100) ** 2 / (1004 * Fraction(1979930, 20) * 9 * Fraction(1999830, 20))
    _comprobar(f, a, b, c, d, Fraction(34648775, 100) / 5522, Fraction(3464685, 10) / Fraction(550275, 100), chi2)
    assert f["es_senal"] is True


def test_sin_asociacion_no_es_senal(spark):
    # Reales a = 3, b = 27, c = 27, N = 300. Corregidas: 3,5; 27,5; 27,5; d = 242.
    # PRR = (3,5 / 31) / (27,5 / 269,5) ≈ 1,1065 < 2: no es señal.
    [f] = _filas(spark, 3, 27, 27, 300)
    assert f["prr"] == pytest.approx((3.5 / 31) / (27.5 / 269.5), rel=1e-12)
    assert f["es_senal"] is False


# ── Las dos tablas: grafía y principio activo (D1, D2, H4 y amenaza 5) ────────

def _muestra_pa(spark):
    """Veinte reportes.

    - q1 a q4 con «qqreaccion uno»: q1 «qqmarca uno», q2 «qqmarca uno tablet», q3
      «qqdesconocido» y q4 con dos filas PS («qqmarca uno» y «qqotro»), todas con el
      principio activo «qqprincipio uno» (RxCUI 101); q4 lleva además un SS con
      «qqprincipio dos» (102).
    - q5 y q6, «qqcolision» sin principio activo; q7 y q8, otras grafías cuyo principio
      activo se llama «qqcolision» (103). Los cuatro con «qqreaccion dos».
    - q9 a q11, «qqbeta» sin principio activo con «qqreaccion tres». q11 trae además un
      rxcui_pa sin principio activo (no debería pasar en drug_curado): la unidad no lo usa.
    - q12 a q20, relleno: un fármaco y una reacción propios.
    """
    pu = "qqprincipio uno"
    drug = [("q1", "PS", "qqmarca uno", pu, "101"), ("q2", "PS", "qqmarca uno tablet", pu, "101"),
            ("q3", "PS", "qqdesconocido", pu, "101"), ("q4", "PS", "qqmarca uno", pu, "101"),
            ("q4", "PS", "qqotro", pu, "101"),
            ("q4", "SS", "qqacompanante", "qqprincipio dos", "102"),
            ("q5", "PS", "qqcolision", None, None), ("q6", "PS", "qqcolision", None, None),
            ("q7", "PS", "qqsiete", "qqcolision", "103"), ("q8", "PS", "qqocho", "qqcolision", "103")]
    reac = [(f"q{i}", "qqreaccion uno") for i in range(1, 5)] + \
           [(f"q{i}", "qqreaccion dos") for i in range(5, 9)]
    for i in range(9, 12):
        drug.append((f"q{i}", "PS", "qqbeta", None, "999" if i == 11 else None))
        reac.append((f"q{i}", "qqreaccion tres"))
    for i in range(12, 21):
        drug.append((f"q{i}", "PS", f"qqrelleno {i}", None, None))
        reac.append((f"q{i}", f"qqreaccion relleno {i}"))
    reac.append(("q1", "qqreaccion uno"))  # reacción repetida en el mismo reporte
    return spark.createDataFrame(drug, ESQUEMA_DRUG), spark.createDataFrame(reac, ESQUEMA_REAC)


@pytest.fixture(scope="module")
def dos_tablas(spark):
    from src.analisis import desproporcion as dp
    drug, reac = _muestra_pa(spark)
    pares_prr = dp.pares_por_caso(drug, reac, dp.CLAVE_PRR)
    pares_pa = dp.pares_por_caso(dp.con_unidad_pa(drug), reac, dp.CLAVE_PA)
    n_prr, n_pa = dp.contar_n(pares_prr), dp.contar_n(pares_pa)
    prr = [r.asDict() for r in dp.calcular_senales(pares_prr, dp.CLAVE_PRR, n_prr).collect()]
    pa = [r.asDict() for r in dp.calcular_senales(pares_pa, dp.CLAVE_PA, n_pa).collect()]
    unidades = {(r["drugname_norm"], r["unidad_tipo"], r["unidad"], r["rxcui_pa"])
                for r in dp.con_unidad_pa(drug).filter("rol = 'PS'").collect()}
    return {"n": (n_prr, n_pa), "prr": prr, "pa": pa, "unidades": unidades}


def test_n_identica_en_las_dos_tablas(dos_tablas):
    assert dos_tablas["n"] == (20, 20)


def test_columnas_de_las_dos_tablas(dos_tablas):
    from src.analisis import desproporcion as dp
    assert list(dos_tablas["prr"][0]) == ["drugname_norm", "pt_norm"] + dp.COLUMNAS_MEDIDAS
    assert dp.CLAVE_PA == ["unidad_tipo", "unidad", "rxcui_pa"]
    assert list(dos_tablas["pa"][0]) == ["unidad_tipo", "unidad", "rxcui_pa", "pt_norm"] + dp.COLUMNAS_MEDIDAS


def test_la_unidad_de_cada_fila_ps(dos_tablas):
    u = dos_tablas["unidades"]
    assert ("qqcolision", "sin_pa", "qqcolision", None) in u
    assert ("qqsiete", "principio_activo", "qqcolision", "103") in u
    assert ("qqmarca uno", "principio_activo", "qqprincipio uno", "101") in u
    # Sin principio activo, la unidad no lleva RxCUI aunque la fila traiga uno.
    assert ("qqbeta", "sin_pa", "qqbeta", None) in u and ("qqbeta", "sin_pa", "qqbeta", "999") not in u


def test_por_grafia_ninguna_de_principio_activo_llega_al_minimo(dos_tablas):
    # «qqmarca uno» con «qqreaccion uno»: q1 y q4, a = 2. Solo queda «qqbeta».
    assert [(f["drugname_norm"], f["pt_norm"]) for f in dos_tablas["prr"]] == [("qqbeta", "qqreaccion tres")]


def test_por_principio_activo_un_reporte_cuenta_una_vez(dos_tablas):
    # «qqprincipio uno» con «qqreaccion uno»: q1 a q4, a = 4 reportes (q4 tiene dos filas PS
    # con ese principio activo y q1 la reacción repetida: contando filas saldría 6).
    # b real = 0, c real = 0, N = 20. Corregidas: 4,5; 0,5; 0,5; d = 20 − 5,5 + 0,5 = 15.
    # PRR = (4,5 / 5) / (0,5 / 15,5) = 0,9 · 31 = 27,9
    # ROR = 4,5 · 15 / (0,5 · 0,5) = 270
    # χ² = 20 · (67,5 − 0,25)² / (5 · 15,5 · 5 · 15,5) = 90451,25 / 6006,25 ≈ 15,0595
    filas = {(f["unidad_tipo"], f["unidad"], f["rxcui_pa"], f["pt_norm"]): f for f in dos_tablas["pa"]}
    f = filas[("principio_activo", "qqprincipio uno", "101", "qqreaccion uno")]
    _comprobar(f, Fraction(9, 2), Fraction(1, 2), Fraction(1, 2), 15, Fraction(279, 10), 270,
               Fraction(9045125, 100) / Fraction(600625, 100))
    assert f["es_senal"] is True and f["ror_significativo"] is True


def test_una_grafia_sin_principio_activo_no_se_funde_con_el_principio_activo_del_mismo_nombre(dos_tablas):
    # D2: «qqcolision» sin principio activo (q5, q6) y el principio activo «qqcolision» (q7, q8)
    # son dos unidades con a = 2 cada una. Fundidas darían a = 4 y una fila más.
    assert not [f for f in dos_tablas["pa"] if f["unidad"] == "qqcolision"]
    assert sorted((f["unidad_tipo"], f["unidad"], str(f["rxcui_pa"])) for f in dos_tablas["pa"]) == [
        ("principio_activo", "qqprincipio uno", "101"), ("sin_pa", "qqbeta", "None")]


def test_una_grafia_sin_principio_activo_da_la_misma_fila_en_las_dos_tablas(dos_tablas):
    [prr] = dos_tablas["prr"]
    [pa] = [f for f in dos_tablas["pa"] if f["unidad_tipo"] == "sin_pa"]
    assert pa["unidad"] == prr["drugname_norm"] == "qqbeta"
    assert pa["rxcui_pa"] is None
    from src.analisis import desproporcion as dp
    assert {k: pa[k] for k in ["pt_norm"] + dp.COLUMNAS_MEDIDAS} == \
        {k: prr[k] for k in ["pt_norm"] + dp.COLUMNAS_MEDIDAS}
    # a = 3, b = 0, c = 0, N = 20: d = 20 − 4,5 + 0,5 = 16
    assert (prr["a"], prr["b"], prr["c"], prr["d"]) == (3.5, 0.5, 0.5, 16.0)


# ── Dos principios activos con el mismo nombre y distinto RxCUI (1.1, revisión de método) ──
# En data/diccionarios/rxnorm/unidades.tsv (RxNorm 07-Dec-2026) «betamethasone» tiene los
# RxCUI 1514 y 1007039, y «meningococcal group B vaccine», 1593128 y 1601401. La unidad
# lleva el RxCUI en la clave: dos RxCUI son dos unidades aunque se llamen igual.

def _muestra_gemelos(spark):
    """Diez reportes.

    - g1 a g3: «qqmarca g1», principio activo «qqgemelo» con RxCUI 11, «qqreaccion g».
    - g4 y g5: «qqmarca g2», principio activo «qqgemelo» con RxCUI 22, «qqreaccion g».
    - g6: «qqmarca g2» (RxCUI 22) con «qqreaccion otra».
    - g7 a g10, relleno: un fármaco y una reacción propios, sin principio activo.
    """
    drug, reac = [], []
    for i in range(1, 4):
        drug.append((f"g{i}", "PS", "qqmarca g1", "qqgemelo", "11"))
        reac.append((f"g{i}", "qqreaccion g"))
    for i in (4, 5):
        drug.append((f"g{i}", "PS", "qqmarca g2", "qqgemelo", "22"))
        reac.append((f"g{i}", "qqreaccion g"))
    drug.append(("g6", "PS", "qqmarca g2", "qqgemelo", "22"))
    reac.append(("g6", "qqreaccion otra"))
    for i in range(7, 11):
        drug.append((f"g{i}", "PS", f"qqrelleno {i}", None, None))
        reac.append((f"g{i}", f"qqreaccion relleno {i}"))
    return spark.createDataFrame(drug, ESQUEMA_DRUG), spark.createDataFrame(reac, ESQUEMA_REAC)


def test_dos_rxcui_con_el_mismo_nombre_son_dos_unidades(spark):
    from src.analisis import desproporcion as dp
    drug, reac = _muestra_gemelos(spark)
    pares = dp.pares_por_caso(dp.con_unidad_pa(drug), reac, dp.CLAVE_PA)
    n = dp.contar_n(pares)
    assert n == 10
    filas = [r.asDict() for r in dp.calcular_senales(pares, dp.CLAVE_PA, n).collect()]
    # RxCUI 11 con «qqreaccion g»: a = 3 (g1 a g3), b = 3 − 3 = 0, c = 5 − 3 = 2 (g4 y g5), N = 10.
    # Corregidas: 3,5; 0,5; 2,5; d = 10 − 6,5 + 0,5 = 4 (d real 5, menos 1).
    # PRR = (3,5 / 4) / (2,5 / 6,5) = 0,875 · 2,6 = 2,275
    # ROR = 3,5 · 4 / (0,5 · 2,5) = 14 / 1,25 = 11,2
    # χ² = 10 · (14 − 1,25)² / (4 · 6,5 · 6 · 4,5) = 1625,625 / 702 ≈ 2,3157 < 4: no es señal.
    # RxCUI 22 con «qqreaccion g»: a = 2, fuera de la tabla.
    # Fundidos por nombre darían a = 5, b = 1 y c = 0: otra fila y señal (PRR 5,5/6,5 / (0,5/4,5) ≈ 7,6).
    [f] = filas
    assert (f["unidad_tipo"], f["unidad"], f["rxcui_pa"], f["pt_norm"]) == \
        ("principio_activo", "qqgemelo", "11", "qqreaccion g")
    _comprobar(f, Fraction(7, 2), Fraction(1, 2), Fraction(5, 2), 4, Fraction(2275, 1000), Fraction(112, 10),
               Fraction(1625625, 1000) / 702)
    assert f["es_senal"] is False
