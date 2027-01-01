"""Pruebas del script de medida de la 1.4 (scripts/ciencia/medir_1_4.py), sin Spark.

Las tablas son inventadas y siguen las definiciones del dictamen previo de la 1.4: a, b
y c guardadas con +0,5, d = N − a − b − c + 0,5, e IC e IC025 con las casillas reales.
"""
import math
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.ciencia import medir_1_4 as m  # noqa: E402

N = 1_000_000


def _fila(o, n_f, n_r):
    a, b, c = o + 0.5, n_f - o + 0.5, n_r - o + 0.5
    d = N - a - b - c + 0.5
    prr = (a / (a + b)) / (c / (c + d))
    chi2 = N * (a * d - b * c) ** 2 / ((a + b) * (c + d) * (a + c) * (b + d))
    ic = math.log2((o + 0.5) / (n_f * n_r / N + 0.5))
    ic025 = ic - m.delta_oraculo(o)
    return {"a": a, "b": b, "c": c, "d": d, "prr": prr, "chi2": chi2,
            "es_senal": prr >= 2 and o >= 3 and chi2 >= 4, "ic": ic, "ic025": ic025,
            "ic_significativo": ic025 > 0}


def _tabla():
    casos = [(3, 1000, 2000), (3, 3, 3), (4, 500, 800), (8, 100, 5000), (14, 2000, 3000),
             (18, 4000, 2000), (25, 1000, 9000), (200, 20_000, 5000), (50, 10_000, 3000)]
    return pd.DataFrame([_fila(*c) for c in casos])


def _medir(df):
    return m.medir({m.TABLAS[0]: df, m.TABLAS[1]: df.copy()}, 0.0)


@pytest.mark.parametrize("a,delta", [(3, 2.05044), (16, 0.79293), (1000, 0.09082), (100000, 0.00896)])
def test_oraculo_reproduce_la_tabla_del_dictamen(a, delta):
    assert m.delta_oraculo(a) == pytest.approx(delta, abs=1e-5)


def test_oraculo_frente_al_valor_verificado_de_6():
    assert m.delta_oraculo(6) == pytest.approx(1.37598896607, abs=1e-9)


def test_una_tabla_correcta_no_tiene_fallos():
    res = _medir(_tabla())
    assert res["fallos_duros"] == []
    t = res["tablas"][m.TABLAS[0]]
    assert t["h2c"]["filas"] == 9 and t["delta"]["a_maxima"] == 200
    total = res["h3"]["w=0.05"]["con_las_bandas"]["todas"]["total"]
    assert total["total"] == 9
    assert total["las_dos"] + total["solo_prr"] + total["solo_bcpnn"] + total["ninguna"] == 9
    assert total["bcpnn"] == int(_tabla()["ic_significativo"].sum())
    assert total["prr"] == int(_tabla()["es_senal"].sum())


def test_una_marca_cambiada_se_detecta():
    df = _tabla()
    df.loc[0, "ic_significativo"] = not df.loc[0, "ic_significativo"]
    fallos = _medir(df)["fallos_duros"]
    assert any("marca_distinta" in f for f in fallos)


def test_una_e_con_casillas_corregidas_se_detecta():
    # X4: el IC calculado con O y E de las casillas corregidas (contra D4).
    df = _tabla()
    n_f, n_r = df["a"] + df["b"], df["a"] + df["c"]
    ic = [math.log2((a + 0.5) / (f * r / N + 0.5)) for a, f, r in zip(df["a"], n_f, n_r)]
    df["ic025"] += pd.Series(ic) - df["ic"]
    df["ic"] = ic
    df["ic_significativo"] = df["ic025"] > 0
    assert any("x4_filas" in f for f in _medir(df)["fallos_duros"])


def test_una_delta_mala_se_detecta():
    df = _tabla()
    df.loc[7, "ic025"] += 1e-6
    fallos = _medir(df)["fallos_duros"]
    assert any("max_error_tabla_frente_al_oraculo" in f for f in fallos)


def test_un_cero_duro_roto_se_detecta_y_los_margenes_grandes_van_aparte():
    df = _tabla()
    # Una señal PRR con IC− en el estrato ≥ 20 (márgenes pequeños).
    i = df.index[df["a"] == 25.5][0]
    df.loc[i, ["es_senal", "ic_significativo"]] = [True, False]
    res = _medir(df)
    cero = next(c for c in res["ceros_duros"] if c["subtramo"] == ">=20")
    assert cero["margenes_<=1e6"] == 1 and cero["margenes_>1e6"] == 0
    assert ">=20 solo_prr" in res["x3_extremos"]
