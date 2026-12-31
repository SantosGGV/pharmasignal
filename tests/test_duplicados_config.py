"""
Pruebas de [curacion.duplicados] y de [rutas] revision en config.toml (1.7).

No usan Spark ni leen datos. Los valores esperados son los del dictamen previo
(docs/ciencia/2026-12-29_1.7-dictamen-previo.md), preregistrados antes de la
primera ejecución con datos.
"""

import copy
import shutil
import subprocess
from pathlib import Path

import pytest

from src import config

RAIZ = Path(__file__).resolve().parents[1]


def _seccion():
    """Copia de la subtabla tal como está en config.toml, para estropearla."""
    return copy.deepcopy(config._cfg["curacion"]["duplicados"])


def test_la_seccion_real_es_valida():
    config._validar_duplicados(_seccion())


def test_toda_clave_tiene_su_constante():
    for clave, valor in _seccion().items():
        assert getattr(config, f"CURACION_DUPLICADOS_{clave.upper()}") == valor, clave


def test_valores_del_dictamen():
    assert _seccion() == {
        "paises_nulos": ["COUNTRY NOT SPECIFIED"],
        "pais_agregado_ue": "EU",
        "paises_eee": config.CURACION_DUPLICADOS_PAISES_EEE,  # se comprueba aparte
        "edad_cod_nulos": ["DEC"],
        "remitente_signos_and": ["&", "+"],
        "remitente_palabras": config.CURACION_DUPLICADOS_REMITENTE_PALABRAS,  # aparte
        "remitentes_nulos": ["UNKNOWN", "UNKNOWN MANUFACTURER"],
        "fecha_dif_max_dias": 0, "fecha_dif_max_dias_relajada": 7,
        "edad_menores_meses": 24,
        "edad_dif_max_meses": 11, "edad_dif_max_meses_menores": 1,
        "edad_dif_max_meses_relajada": 23, "edad_dif_max_meses_menores_relajada": 3,
        "jaccard_farmacos_min": 0.5, "jaccard_reacciones_min": 0.5,
        "solape_farmacos_min_relajada": 0.5, "reacciones_comunes_min_relajada": 1,
        "fallos_max": 0, "fallos_max_relajada": 1,
        "bloque_max_casos": 1000, "bloque_afectados_max_prop": 0.005,
        "desplazamientos_dias": [182, 357],
        "semilla": "20261229",
        "muestra_total": 200, "muestra_estricta": 80, "muestra_relajada": 100, "muestra_casi": 20,
        "casi_fecha_dif_min_dias": 8, "casi_fecha_dif_max_dias": 30,
        "casi_farmacos_comunes_min": 1, "casi_reacciones_comunes_min": 1,
        "orden_inverso_cambio_max": 0.10, "pais_min_casos_evaluables": 5000,
        "precision_cota_superior_min": 0.50, "azar_estricta_max": 0.30,
        "no_se_sabe_max_prop": 0.30, "casi_duplicados_alarma": 3,
        "precision_azar_margen": 0.15,
    }


def test_el_eee_son_la_ue_27_mas_noruega_e_islandia():
    ue = {"AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU",
          "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK"}
    assert len(ue) == 27
    assert len(config.CURACION_DUPLICADOS_PAISES_EEE) == 29
    assert set(config.CURACION_DUPLICADOS_PAISES_EEE) == ue | {"NO", "IS"}


def test_palabras_del_remitente_son_las_del_dictamen():
    esperadas = ("INC LLC LTD LIMITED CO COMPANY CORP CORPORATION PLC AG GMBH SA AB BV BVBA NV "
                 "PTE PVT PRIVATE PHARM PHARMA PHARMACEUTICAL PHARMACEUTICALS "
                 "BIOPHARMACEUTICALS THERAPEUTICS HEALTHCARE LABORATORIES USA").split()
    assert config.CURACION_DUPLICADOS_REMITENTE_PALABRAS == esperadas


def test_los_codigos_de_edad_nulos_son_codigos_que_la_curacion_convierte():
    assert set(config.CURACION_DUPLICADOS_EDAD_COD_NULOS) <= set(config.CONTROLES_AGE_COD_NORMALIZADOS)


@pytest.mark.parametrize("clave", sorted(config._cfg["curacion"]["duplicados"]))
def test_falta_una_clave(clave):
    sec = _seccion()
    del sec[clave]
    with pytest.raises(KeyError):
        config._validar_duplicados(sec)


@pytest.mark.parametrize("clave, valor", [
    ("bloque_max_casos", 1000.0),
    ("bloque_max_casos", True),
    ("muestra_estricta", "80"),
    ("jaccard_farmacos_min", 1),
    ("bloque_afectados_max_prop", "0.005"),
    ("semilla", 20261229),
    ("pais_agregado_ue", ["EU"]),
    ("paises_eee", "ES"),
    ("remitente_palabras", []),
    ("remitentes_nulos", [None]),
    ("desplazamientos_dias", 182),
    ("desplazamientos_dias", []),
    ("desplazamientos_dias", [182.0, 357]),
])
def test_tipo_no_valido(clave, valor):
    sec = _seccion()
    sec[clave] = valor
    with pytest.raises(TypeError):
        config._validar_duplicados(sec)


@pytest.mark.parametrize("clave, valor", [
    ("edad_dif_max_meses", -1),
    ("bloque_max_casos", 0),
    ("muestra_casi", 0),
    ("jaccard_farmacos_min", 0.0),
    ("jaccard_reacciones_min", 1.5),
    ("bloque_afectados_max_prop", 0.0),
    ("semilla", " "),
    ("semilla", "2026|1229"),
    ("paises_eee", ["es"]),
    ("paises_eee", ["ESP"]),
    ("paises_eee", ["ES", "ES"]),
    ("paises_eee", ["ES", "EU"]),
    ("remitente_palabras", ["INC."]),
    ("remitente_palabras", ["Inc"]),
    # La relajada tiene que contener a la estricta.
    ("fecha_dif_max_dias", 8),
    ("edad_dif_max_meses", 24),
    ("edad_dif_max_meses_menores", 4),
    ("fallos_max", 2),
    ("solape_farmacos_min_relajada", 0.6),
    ("reacciones_comunes_min_relajada", 2),
    ("fallos_max_relajada", 4),
    ("desplazamientos_dias", [182, 182]),
    ("desplazamientos_dias", [7, 357]),
    ("casi_fecha_dif_min_dias", 7),
    ("casi_fecha_dif_max_dias", 7),
    # El reparto suma el total.
    ("muestra_total", 201),
    ("muestra_relajada", 99),
])
def test_valor_fuera_de_rango(clave, valor):
    sec = _seccion()
    sec[clave] = valor
    with pytest.raises(ValueError):
        config._validar_duplicados(sec)


# --- [rutas] revision -------------------------------------------------------

def test_revision_es_relativa_a_la_base():
    assert config._cfg["rutas"]["revision"] == "data/_base_1.7"
    assert config.RUTAS_REVISION == str(config.BASE / "data/_base_1.7")


@pytest.mark.parametrize("ruta", [
    "/data/_base_1.7", "data/revision", "outputs/_base_1.7", "data/_base_1.7/../plata", "data",
])
def test_revision_fuera_de_las_bases_ignoradas(ruta):
    with pytest.raises(ValueError):
        config._validar_revision(ruta)


def test_revision_tiene_que_ser_texto():
    with pytest.raises(TypeError):
        config._validar_revision(None)


@pytest.mark.skipif(shutil.which("git") is None, reason="no hay git")
def test_revision_ignorada_por_el_gitignore_versionado(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    shutil.copy(RAIZ / ".gitignore", tmp_path / ".gitignore")
    ruta = f"{config._cfg['rutas']['revision']}/etiquetas.csv"
    hecho = subprocess.run(["git", "check-ignore", "-q", "--no-index", ruta], cwd=tmp_path)
    assert hecho.returncode == 0, f"{ruta} no está ignorada"
