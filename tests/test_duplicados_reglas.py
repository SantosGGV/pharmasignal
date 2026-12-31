"""
Partes sin Spark de la 1.7 (src/curacion/duplicados_reglas.py): control de azar,
reparto y orden de la muestra, etiquetas ya puestas y parámetros técnicos. Las
reglas en Spark las prueba test_duplicados_pipeline.py, con el lanzador.
"""

import copy
import hashlib

import numpy as np
import pytest

from src import config
from src.curacion import duplicados_reglas as reglas

DESPLAZAMIENTOS = config.CURACION_DUPLICADOS_DESPLAZAMIENTOS_DIAS
VENTANA = config.CURACION_DUPLICADOS_FECHA_DIF_MAX_DIAS_RELAJADA


def _m_uniforme(n, dias, semilla=1):
    """M(d): pares de fechas uniformes a d días, contados sobre los días."""
    rng = np.random.default_rng(semilla)
    cuenta = np.bincount(rng.integers(0, dias, n), minlength=dias).astype(np.int64)
    m = {0: int((cuenta * (cuenta - 1) // 2).sum())}
    for d in reglas.diferencias_con_azar():
        if d:
            m[d] = int((cuenta[:-d] * cuenta[d:]).sum())
    return m


def test_azar_con_fechas_uniformes_da_lambda_uno():
    # El ½ de la misma fecha: sin él, λ saldría cerca de 2 en el día 0.
    m = _m_uniforme(400_000, 40_000)
    assert reglas.proporcion_azar(m, DESPLAZAMIENTOS, 0) == pytest.approx(1, abs=0.03)
    assert reglas.proporcion_azar(m, DESPLAZAMIENTOS, VENTANA) == pytest.approx(1, abs=0.03)


def test_azar_a_mano():
    m = {0: 100, 182: 10, 357: 6, 181: 1, 183: 2, 356: 3, 358: 4}
    # Misma fecha: ½ · (10 + 6) / 2 = 4. A un día: (1 + 2 + 3 + 4) / 4 = 2,5.
    assert reglas.pares_por_azar(m, [182, 357], 1) == pytest.approx(6.5)
    assert reglas.proporcion_azar(m, [182, 357], 1) == pytest.approx(0.065)
    assert reglas.proporcion_azar({}, [182, 357], 1) is None


def test_dias_que_se_cuentan():
    dias = reglas.diferencias_con_azar()
    assert dias == [*range(8), *range(175, 190), *range(350, 365)]


@pytest.mark.parametrize("n1,n2,esperado", [
    (1000, 1000, (80, 100)), (30, 1000, (30, 150)), (1000, 40, (140, 40)),
    (30, 40, (30, 40)), (90, 0, (90, 0)), (0, 500, (0, 180)),
])
def test_reparto_de_cupos(n1, n2, esperado):
    assert reglas.reparto_cupos(n1, n2, 80, 100) == esperado


def test_orden_de_las_fichas_y_huella():
    filas = [{"estrato": e, "caseid": c, "primaryid": c + "1", "caseid_precedente": "9",
              "primaryid_precedente": "91"} for e, c in (("S1", "1"), ("S2", "2"), ("casi", "3"))]
    fichas = reglas.numerar_fichas(filas, "20261229")
    esperado = sorted("123", key=lambda c: hashlib.sha256(f"20261229|ficha|{c}".encode()).hexdigest())
    assert [f["caseid"] for f in fichas] == esperado
    assert [f["ficha"] for f in fichas] == [1, 2, 3]
    assert list(fichas[0]) == list(reglas.COLUMNAS_MUESTRA)
    texto = "".join("\t".join(str(v) for v in f.values()) + "\n" for f in fichas)
    assert reglas.huella_muestra(fichas[::-1]) == hashlib.sha256(texto.encode()).hexdigest()


@pytest.mark.parametrize("texto,esperado", [
    ("", False),
    ("ficha\tetiqueta\tmotivo\tmuestra_sha256\n1\t\t\tabc\n2\t\t\tabc\n", False),
    ("ficha\tetiqueta\tmotivo\tmuestra_sha256\n1\t\t\tabc\n2\tduplicado\ta\tabc\n", True),
    ("\ufeffficha\tetiqueta\n1\tno_se_sabe\n", True),
    ("1\tduplicado\n", True),
])
def test_hay_etiquetas(tmp_path, texto, esperado):
    ruta = tmp_path / "etiquetas.tsv"
    ruta.write_text(texto, encoding="utf-8")
    assert reglas.hay_etiquetas(ruta) is esperado


def test_sin_fichero_no_hay_etiquetas(tmp_path):
    assert reglas.hay_etiquetas(tmp_path / "etiquetas.tsv") is False


def test_los_supuestos_de_las_dos_pasadas(monkeypatch):
    reglas.comprobar_supuestos()
    monkeypatch.setattr(config, "CURACION_DUPLICADOS_FALLOS_MAX_RELAJADA", 2)
    with pytest.raises(ValueError):
        reglas.comprobar_supuestos()


def test_parametros_tecnicos():
    sec = config._cfg["curacion"]["duplicados_tecnico"]
    dup = config._cfg["curacion"]["duplicados"]
    config._validar_duplicados_tecnico(sec, dup)
    for clave, valor in (("tramo_edad_meses", 23), ("casi_lote", 0), ("memoria_driver", "12"),
                         ("particiones_shuffle", True)):
        mala = copy.deepcopy(sec)
        mala[clave] = valor
        with pytest.raises(ValueError):
            config._validar_duplicados_tecnico(mala, dup)
