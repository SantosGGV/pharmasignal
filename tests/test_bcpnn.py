"""
test_bcpnn.py

Pruebas del IC y su límite inferior IC025 (BCPNN, tarea 1.4) en
src/analisis/desproporcion.py.

Método: Bate et al. (1998), origen del BCPNN y del IC; Norén et al. (2006), los
intervalos de credibilidad más exactos; Norén, Hopstadius y Bate (2013), §3.1,
ecuaciones 11-13, con α1 = α2 = ½:

- O = a real; E = (a + b)(a + c) / N con las casillas reales (dictamen previo de la
  1.4, D4), nunca las corregidas con +0,5.
- IC = log2[(O + ½) / (E + ½)].
- IC025 = log2 G⁻¹(0,025; O + ½, E + ½) = IC − δ(O), con
  δ(O) = log2(O + ½) − log2 G⁻¹(0,025; O + ½, 1) (ADR 0103: δ exacta, no la ecuación 13).
- ic_significativo = IC025 > [senal] ic025_umbral (0).

De dónde salen los valores esperados, sin llamar a la función que se prueba:

- G(s, 1) con s = O + ½ es χ² con 2s = 2·O + 1 grados de libertad, dividida por 2. Los
  cuantiles del 2,5 % de χ² con 3, 7 y 13 grados de libertad son los de las tablas
  publicadas (0,216, 1,690 y 5,009; p. ej., NIST/SEMATECH e-Handbook, 1.3.6.7.4).
- Con O = 0, G(½, 1) es Z²/2 con Z normal: el cuantil es Φ⁻¹(0,5125)² / 2.
- La tabla §4.1 del dictamen previo (δ y δ₁₃ − δ), con tolerancia 1e-4, como pide su C3.
- δ(6), y el IC y el IC025 del par I0± (ALEPH y GIMEL), del oráculo en Decimal del
  generador (tests/referencia/calcular_esperado.py); el revisor de método los verificó
  después con mpmath y scipy (error 0,0 en esperado.json; δ, error máximo 1,4e-13).
- La forma cerrada con erf en Decimal de tests/referencia/calcular_esperado.py, que no
  importa el pipeline (H2(b) del dictamen: error ≤ 1e-9).
- IC de tablas 2x2 a mano: con E = O, IC = 0 exacto, y logaritmos de fracciones.

Tolerancia absoluta (no relativa) en ic e ic025, porque cruzan el cero (dictamen
previo, §2.4).

Una señal es una hipótesis de trabajo, no una prueba de causalidad; IC025 > 0 es un
límite de credibilidad bayesiano, no una confirmación ni una significación frecuentista.
"""

import ast
import importlib.util
import math
from fractions import Fraction
from pathlib import Path
from statistics import NormalDist

import pytest

from src import config

RAIZ = Path(__file__).resolve().parents[1]
MODULO = RAIZ / "src" / "analisis" / "desproporcion.py"
PRR_ROR = RAIZ / "src" / "analisis" / "prr_ror.py"
CALCULO = RAIZ / "tests" / "referencia" / "calcular_esperado.py"

# Tolerancia absoluta de ic, ic025 y δ (dictamen previo de la 1.4, §2.4 y §7).
TOL = 1e-9


def _cargar(nombre, ruta):
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    assert spec is not None and spec.loader is not None, ruta
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


esp = _cargar("calcular_esperado", CALCULO)


def _dp():
    from src.analisis import desproporcion
    return desproporcion


def _delta13(o):
    """Desplazamiento de la ecuación 13 de Norén et al. (2013): solo para comparar."""
    return 3.3 * (o + 0.5) ** -0.5 + 2 * (o + 0.5) ** -1.5


# ── Sin Spark: δ(a) ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("o,chi2_025", [(1, 0.216), (3, 1.690), (6, 5.009)])
def test_delta_con_las_tablas_de_chi_cuadrado(o, chi2_025):
    # G⁻¹(0,025; O + ½, 1) = χ²(0,025; 2·O + 1) / 2. Las tablas dan tres decimales.
    s = o + 0.5
    cuantil = s / 2 ** _dp().delta_ic025(o)
    assert cuantil == pytest.approx(chi2_025 / 2, abs=5e-4 / 2)


def test_delta_con_o_cero_y_la_normal():
    # P(½, x) = erf(√x) = P(|Z| < √(2x)): el cuantil del 2,5 % es Φ⁻¹(0,5125)² / 2.
    cuantil = NormalDist().inv_cdf(0.5 + 0.025 / 2) ** 2 / 2
    assert _dp().delta_ic025(0) == pytest.approx(math.log2(0.5 / cuantil), abs=TOL)


# Tabla §4.1 del dictamen previo: O, δ exacta y δ₁₃ − δ.
TABLA_4_1 = [(1, 3.79723, -0.01413), (2, 2.58864, 0.00443), (3, 2.05044, 0.01892), (4, 1.73676, 0.02839),
             (5, 1.52747, 0.03471), (10, 1.03014, 0.04704), (16, 0.79293, 0.04932), (20, 0.70137, 0.04903),
             (50, 0.42779, 0.04216), (100, 0.29676, 0.03441), (1000, 0.09082, 0.01357),
             (10000, 0.02842, 0.00458), (100000, 0.00896, 0.00148)]


@pytest.mark.parametrize("o,delta,dif13", TABLA_4_1, ids=[str(t[0]) for t in TABLA_4_1])
def test_delta_reproduce_la_tabla_del_dictamen(o, delta, dif13):
    d = _dp().delta_ic025(o)
    assert d == pytest.approx(delta, abs=1e-4)
    assert _delta13(o) - d == pytest.approx(dif13, abs=1e-4)


def test_delta_de_6_frente_al_oraculo():
    # Valor del oráculo en Decimal del generador, verificado después por metodo con mpmath.
    assert _dp().delta_ic025(6) == pytest.approx(1.37598896607, abs=TOL)


# Rejilla de O de 3 a 2.000 (todas hasta 30 y después unas 40 más) frente a la forma
# cerrada con erf en Decimal; y tres puntos mayores (H2(b) y §7, requisito 3).
REJILLA = sorted(set(range(3, 31)) | {round(30 * (2000 / 30) ** (k / 40)) for k in range(41)})


def test_delta_frente_a_la_forma_cerrada_en_la_rejilla():
    dp = _dp()
    errores = {o: abs(dp.delta_ic025(o) - float(esp.delta_ic025(o))) for o in REJILLA}
    assert max(errores.values()) <= TOL, {o: e for o, e in errores.items() if e > TOL}


@pytest.mark.parametrize("o", [5000, 30000, 100000])
def test_delta_frente_a_la_forma_cerrada_con_o_grande(o):
    assert _dp().delta_ic025(o) == pytest.approx(float(esp.delta_ic025(o)), abs=TOL)


def test_la_ecuacion_13_es_conservadora_y_su_error_menor_que_0_05():
    # §7, requisito 5: 0 < δ₁₃(O) − δ(O) < 0,05 para O de 2 a 10^6 (rejilla logarítmica).
    dp = _dp()
    rejilla = sorted({round(2 * (10 ** 6 / 2) ** (k / 60)) for k in range(61)})
    assert rejilla[0] == 2 and rejilla[-1] == 10 ** 6
    for o in rejilla:
        dif = _delta13(o) - dp.delta_ic025(o)
        assert 0 < dif < 0.05, (o, dif)


@pytest.mark.parametrize("o,tope", [(1, -2.212), (2, -0.267), (3, 0.757)])
def test_tope_del_ic025_con_e_nula(o, tope):
    # D6 (dictamen §4.2): con E → 0, IC025 → log2[G⁻¹(0,025; O + ½, 1) / ½]. Con O ≤ 2 no
    # pasa de −0,267, así que el filtro a ≥ 3 no deja fuera ninguna IC025 > 0.
    dp = _dp()
    maximo = math.log2((o + 0.5) / 0.5) - dp.delta_ic025(o)
    assert maximo == pytest.approx(tope, abs=1e-3)
    if o <= 2:
        assert maximo < config.SENAL_IC025_UMBRAL
    else:
        assert maximo <= 0.7569 + 1e-4  # H2(c): máximo de ic025 con a = 3


def test_delta_crece_al_bajar_o():
    dp = _dp()
    valores = [dp.delta_ic025(o) for o in range(1, 60)]
    assert all(x > y > 0 for x, y in zip(valores, valores[1:]))


def test_gamma_regularizada_con_valores_conocidos():
    dp = _dp()
    # P(1, x) = 1 − e^−x (serie y fracción continua) y P(½, x) = erf(√x).
    for x in (0.01, 0.5, 1.0, 2.0, 5.0, 30.0):
        assert dp.gamma_inferior_regularizada(1.0, x) == pytest.approx(1 - math.exp(-x), abs=1e-14)
        assert dp.gamma_inferior_regularizada(0.5, x) == pytest.approx(math.erf(math.sqrt(x)), abs=1e-14)
    assert dp.gamma_inferior_regularizada(3.5, 0.0) == 0.0


def test_sin_convergencia_falla_y_no_devuelve_un_valor(monkeypatch):
    # §7, requisito 4: si un cálculo no converge, falla.
    dp = _dp()
    monkeypatch.setattr(dp, "ITER_MAX", 1)
    with pytest.raises(dp.SinConvergencia):
        dp.delta_ic025(20)


@pytest.mark.parametrize("o", [-1, 2.5, True])
def test_delta_solo_con_un_entero_no_negativo(o):
    with pytest.raises(ValueError):
        _dp().delta_ic025(o)


# ── Sin Spark: forma del código ───────────────────────────────────────────────

def test_constantes_del_metodo_con_su_cita():
    dp = _dp()
    assert dp.ALFA_BCPNN == 0.5 and dp.NIVEL_IC025 == 0.025
    texto = MODULO.read_text(encoding="utf-8")
    for cita in ("Bate", "Norén", "2006", "2013", "ADR 0103"):
        assert cita in texto, cita


def test_el_umbral_solo_viene_de_config_y_sin_ecuacion_13():
    texto = MODULO.read_text(encoding="utf-8")
    assert "config.SENAL_IC025_UMBRAL" in texto
    codigo = "\n".join(l.split("#")[0] for l in texto.splitlines())
    # D2 (ADR 0103): las constantes 3,3 y 2 de la ecuación 13 no están en el pipeline.
    assert "3.3" not in codigo and "** -1.5" not in codigo
    # Rendimiento: sin UDF de Python; δ se une con broadcast.
    assert "udf" not in codigo and "pandas_udf" not in codigo
    assert "broadcast(" in texto


def test_columnas_nuevas_al_final_y_las_de_antes_igual():
    dp = _dp()
    antes = ["a", "b", "c", "d", "prr", "ror", "ror_ic_inf", "ror_ic_sup", "chi2", "es_senal",
             "ror_significativo"]
    assert dp.COLUMNAS_MEDIDAS == antes + ["ic", "ic025", "ic_significativo"]


def test_prr_ror_cuenta_las_senales_bcpnn_agrupando():
    texto = PRR_ROR.read_text(encoding="utf-8")
    assert "criterio BCPNN" in texto and "config.SENAL_IC025_UMBRAL" in texto
    assert "groupBy" in texto
    # Los recuentos se hacen agrupando, no filtrando por la booleana (F6 de la 1.0).
    assert 'filter(col("ic_significativo")' not in texto
    # Nunca «confirmada» ni «significativa» en lo que la consola dice del criterio BCPNN.
    lineas = [l for l in texto.splitlines() if "BCPNN" in l and "print(" in l]
    assert lineas and not [l for l in lineas if "confirmad" in l.lower() or "significativ" in l.lower()]
    arbol = ast.parse(texto)
    llamadas = [n.func.attr for n in ast.walk(arbol)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
    assert "columnas_bcpnn" not in llamadas  # sale de calcular_senales, no hay una segunda


# ── Con Spark ─────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def spark():
    from pyspark.sql import SparkSession
    ses = (SparkSession.builder
           .appName("PharmaSignal-Tests-BCPNN")
           .master("local[1]")
           .config("spark.driver.memory", "1g")
           .config("spark.sql.shuffle.partitions", "1")
           .config("spark.ui.enabled", "false")
           .getOrCreate())
    ses.sparkContext.setLogLevel("ERROR")
    yield ses


ESQUEMA_DRUG = "primaryid string, rol string, drugname_norm string, principio_activo string, rxcui_pa string"
ESQUEMA_REAC = "primaryid string, pt_norm string"


def _fila(spark, a, b, c, n):
    """La fila de calcular_senales para a reportes (D, R), b (D, otra) y c (otro, R), con N = n."""
    from src.analisis import desproporcion as dp
    drug, reac = [], []
    for i in range(a):
        drug.append((f"a{i}", "PS", "qqf", None, None))
        reac.append((f"a{i}", "qqr"))
    for i in range(b):
        drug.append((f"b{i}", "PS", "qqf", None, None))
        reac.append((f"b{i}", f"otra reaccion {i}"))
    for i in range(c):
        drug.append((f"c{i}", "PS", f"otro farmaco {i}", None, None))
        reac.append((f"c{i}", "qqr"))
    pares = dp.pares_por_caso(spark.createDataFrame(drug, ESQUEMA_DRUG),
                              spark.createDataFrame(reac, ESQUEMA_REAC), dp.CLAVE_PRR)
    [fila] = [r.asDict() for r in dp.calcular_senales(pares, dp.CLAVE_PRR, n).collect()]
    return fila


def _delta(o):
    """δ(O) del oráculo Decimal (forma cerrada con erf), no la del pipeline."""
    return float(esp.delta_ic025(o))


def test_par_i0_aleph(spark):
    # ALEPH: a = 6, b = 26, c = 58, N = 1030. E = 32 · 64 / 1030 = 2048/1030 ≈ 1,98835.
    # IC = log2(6,5 / 2,48835) = 1,3852505769; IC025 = IC − δ(6) = +0,00926161085.
    f = _fila(spark, 6, 26, 58, 1030)
    assert f["ic"] == pytest.approx(math.log2(Fraction(13, 2) / (Fraction(2048, 1030) + Fraction(1, 2))), abs=TOL)
    assert f["ic"] == pytest.approx(1.3852505769, abs=TOL)
    assert f["ic025"] == pytest.approx(0.00926161085, abs=TOL)
    assert f["ic_significativo"] is True
    assert f["es_senal"] is True and f["ror_significativo"] is True


def test_par_i0_gimel(spark):
    # GIMEL: c = 59. E = 32 · 65 / 1030 = 2080/1030. IC = 1,3673495170; IC025 = −0,00863944910.
    f = _fila(spark, 6, 26, 59, 1030)
    assert f["ic"] == pytest.approx(math.log2(Fraction(13, 2) / (Fraction(2080, 1030) + Fraction(1, 2))), abs=TOL)
    assert f["ic"] == pytest.approx(1.3673495170, abs=TOL)
    assert f["ic025"] == pytest.approx(-0.00863944910, abs=TOL)
    assert f["ic_significativo"] is False
    # Mismo es_senal que ALEPH: el par prueba el IC, no el PRR.
    assert f["es_senal"] is True and f["ror_significativo"] is True


def test_b_y_c_a_cero(spark):
    # a = 3, b = 0, c = 0, N = 20. E = 3 · 3 / 20 = 0,45; IC = log2(3,5 / 0,95) = log2(70/19) ≈ 1,8814;
    # IC025 = 1,8814 − δ(3) (2,0504) ≈ −0,169: no. Con el criterio PRR sí es señal (a pequeño, S1).
    f = _fila(spark, 3, 0, 0, 20)
    assert f["ic"] == pytest.approx(math.log2(Fraction(70, 19)), abs=TOL)
    assert f["ic025"] == pytest.approx(math.log2(Fraction(70, 19)) - _delta(3), abs=TOL)
    assert f["ic025"] == pytest.approx(-0.16909, abs=1e-5)
    assert f["ic_significativo"] is False and f["es_senal"] is True


def test_b_a_cero_con_a_4(spark):
    # a = 4, b = 0, c = 3, N = 1030 (como IOTA). E = 4 · 7 / 1030 = 28/1030;
    # IC = log2(4,5 / (28/1030 + 0,5)) = log2(4635/543) ≈ 3,0934; IC025 ≈ 3,0934 − 1,7368 > 0.
    f = _fila(spark, 4, 0, 3, 1030)
    assert f["ic"] == pytest.approx(math.log2(Fraction(9, 2) / (Fraction(28, 1030) + Fraction(1, 2))), abs=TOL)
    assert f["ic025"] == pytest.approx(f["ic"] - _delta(4), abs=TOL)
    assert f["ic_significativo"] is True


def test_sin_asociacion_ic_cero(spark):
    # a = 3, b = 27, c = 27, N = 300: E = 30 · 30 / 300 = 3 = O, así que IC = log2(3,5/3,5) = 0
    # exacto e IC025 = −δ(3).
    f = _fila(spark, 3, 27, 27, 300)
    assert f["ic"] == pytest.approx(0.0, abs=1e-15)
    assert f["ic025"] == pytest.approx(-_delta(3), abs=TOL)
    assert f["ic_significativo"] is False and f["es_senal"] is False


def test_tabla_muy_desequilibrada(spark):
    # a = 3, b = 1000, c = 5, N = 100000: E = 1003 · 8 / 100000 = 0,08024;
    # IC = log2(3,5 / 0,58024) ≈ 2,5926; IC025 ≈ 0,5422 > 0.
    f = _fila(spark, 3, 1000, 5, 100_000)
    ic = math.log2(Fraction(7, 2) / (Fraction(8024, 100_000) + Fraction(1, 2)))
    assert f["ic"] == pytest.approx(ic, abs=TOL)
    assert f["ic025"] == pytest.approx(ic - _delta(3), abs=TOL)
    assert f["ic025"] == pytest.approx(0.5422, abs=1e-4)
    assert f["ic_significativo"] is True


def test_ic_con_casillas_reales_y_no_corregidas(spark):
    # D4: con las corregidas (O = 6,5 y E = 33 · 65 / 1030) ALEPH daría IC ≈ 1,4386.
    f = _fila(spark, 6, 26, 58, 1030)
    corregido = math.log2(7 / (33 * 65 / 1030 + 0.5))
    assert abs(f["ic"] - corregido) > 0.05
    assert f["a"] == 6.5  # la tabla sigue guardando a corregida


def test_columnas_bcpnn_con_varios_valores_de_a(spark):
    # Tabla 2x2 hecha a mano (a, n_farmaco, n_reaccion) con N = 10^6: cada fila coge la δ de su a.
    dp = _dp()
    n = 10 ** 6
    filas = [(3, 10, 20), (6, 100, 1000), (13, 13, 5000), (1000, 50_000, 40_000), (6, 6, 6)]
    tabla = spark.createDataFrame(filas, "a long, n_farmaco long, n_reaccion long")
    salida = sorted((r.asDict() for r in dp.columnas_bcpnn(tabla, n).collect()),
                    key=lambda r: (r["a"], r["n_farmaco"]))
    assert len(salida) == len(filas)
    for r in salida:
        e = Fraction(r["n_farmaco"] * r["n_reaccion"], n)
        ic = math.log2((r["a"] + Fraction(1, 2)) / (e + Fraction(1, 2)))
        assert r["ic"] == pytest.approx(ic, abs=TOL), r
        assert r["ic025"] == pytest.approx(ic - _delta(r["a"]), abs=TOL), r
        assert r["ic_significativo"] is (r["ic025"] > config.SENAL_IC025_UMBRAL)
    assert set(salida[0]) == {"a", "n_farmaco", "n_reaccion", "ic", "ic025", "ic_significativo"}


def test_columnas_bcpnn_con_tabla_vacia(spark):
    dp = _dp()
    tabla = spark.createDataFrame([], "a long, n_farmaco long, n_reaccion long")
    assert dp.columnas_bcpnn(tabla, 1000).collect() == []
