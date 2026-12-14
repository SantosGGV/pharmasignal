"""
Pruebas de la sección [controles] de config.toml y de su validación (0.6).

No usan Spark ni leen datos: comprueban la forma de la configuración y que sus
valores siguen a lo que ya hacen curar_demo.py e ingesta_faers.py.
"""

import copy
import re
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

import config  # noqa: E402


def _seccion():
    """Copia de [controles] tal como está en config.toml, para estropearla en cada prueba."""
    return copy.deepcopy(config._cfg["controles"])


def test_la_seccion_real_es_valida():
    config._validar_controles(_seccion())


def test_constantes_expuestas():
    assert config.CONTROLES_HISTORIAL_TRIMESTRES == 4
    assert config.CONTROLES_FILAS_FACTOR_MAX == 1.5
    assert config.CONTROLES_NULOS_DIF_MAX == 0.20
    assert config.CONTROLES_CODIGO_MIN_REPORTES == 100
    assert config.CONTROLES_CODIGO_FACTOR_MAX == 3.0
    assert config.CONTROLES_CODIGO_FACTOR_AVISO == 2.0
    assert config.CONTROLES_COLUMNAS_CODIGO == ["demo.reporter_country", "drug.role_cod"]
    assert config.CONTROLES_MEMORIA_GB == 6
    assert config.CONTROLES_FILAS_LOTE == 1000000
    assert config.RUTAS_CONTROLES.endswith("outputs/controles")
    assert config.CONTROLES_SUMAS_RAW.endswith("data/integridad_faers.sha256")
    assert len(config.CONTROLES_ACEPTADOS) == 27


@pytest.mark.parametrize("clave", [
    "historial_trimestres", "filas_factor_max", "nulos_dif_max", "codigo_min_reportes",
    "codigo_factor_max", "codigo_factor_aviso", "memoria_gb", "filas_lote", "sumas_raw",
])
def test_falta_una_clave(clave):
    sec = _seccion()
    del sec[clave]
    with pytest.raises(KeyError):
        config._validar_controles(sec)


@pytest.mark.parametrize("clave,valor", [
    ("historial_trimestres", 4.0),
    ("historial_trimestres", True),
    ("filas_factor_max", "1.5"),
    ("nulos_dif_max", "0.2"),
    ("codigo_min_reportes", 100.5),
    ("sumas_raw", 3),
    ("filas_lote", "1000000"),
])
def test_tipo_no_valido(clave, valor):
    sec = _seccion()
    sec[clave] = valor
    with pytest.raises(TypeError):
        config._validar_controles(sec)


@pytest.mark.parametrize("clave,valor", [
    ("historial_trimestres", 0),
    ("nulos_dif_max", 0.0),
    ("codigo_min_reportes", -1),
    ("memoria_gb", 0),
    ("filas_lote", 0),
    ("filas_factor_max", 1.0),
    ("codigo_factor_max", 0.5),
    ("codigo_factor_aviso", 1.0),
])
def test_umbral_fuera_de_rango(clave, valor):
    sec = _seccion()
    sec[clave] = valor
    with pytest.raises(ValueError):
        config._validar_controles(sec)


def test_el_aviso_no_supera_al_fallo():
    sec = _seccion()
    sec["codigo_factor_aviso"] = sec["codigo_factor_max"] + 1
    with pytest.raises(ValueError):
        config._validar_controles(sec)


@pytest.mark.parametrize("columnas", ["demo.reporter_country", [], [3], ["reporter_country"], ["demo."], ["a.b.c"], ["otra.col"]])
def test_columnas_codigo_no_validas(columnas):
    sec = _seccion()
    sec["columnas_codigo"] = columnas
    with pytest.raises((TypeError, ValueError)):
        config._validar_controles(sec)


def test_age_cod_normalizados_no_valido():
    sec = _seccion()
    sec["age_cod_normalizados"] = []
    with pytest.raises(TypeError):
        config._validar_controles(sec)


def test_cabeceras_sin_una_tabla():
    sec = _seccion()
    del sec["cabeceras"]["rpsr"]
    with pytest.raises(ValueError):
        config._validar_controles(sec)


def test_cabeceras_con_tabla_de_mas():
    sec = _seccion()
    sec["cabeceras"]["otra"] = "PRIMARYID$CASEID"
    with pytest.raises(ValueError):
        config._validar_controles(sec)


def test_cabecera_vacia_o_no_texto():
    sec = _seccion()
    sec["cabeceras"]["demo"] = ""
    with pytest.raises(TypeError):
        config._validar_controles(sec)
    sec["cabeceras"]["demo"] = ["PRIMARYID"]
    with pytest.raises(TypeError):
        config._validar_controles(sec)


def _aceptacion():
    return {
        "control": "pais_cambio", "tabla": "demo", "columna": "reporter_country", "codigo": "ES",
        "trimestres": ["2025q3"], "sentido": "cae", "clase": "A",
        "motivo": "recodificación ES a EU", "evidencia": "criterio.md", "referencia": "criterio.md",
    }


def test_aceptacion_completa_es_valida():
    sec = _seccion()
    sec["aceptados"] = [_aceptacion()]
    config._validar_controles(sec)


# El campo «referencia» va con id propio: «referencia» como id activaría el marcador
# de la prueba de referencia de extremo a extremo (0.5) y la prueba se saltaría.
@pytest.mark.parametrize("campo", [
    "control", "tabla", "columna", "codigo", "sentido", "motivo", "evidencia",
    pytest.param("referencia", id="ref_adr"),
])
def test_aceptacion_sin_campo_de_texto(campo):
    sec = _seccion()
    a = _aceptacion()
    del a[campo]
    sec["aceptados"] = [a]
    with pytest.raises(TypeError):
        config._validar_controles(sec)


@pytest.mark.parametrize("sentido", ["baja", "SUBE", "up"])
def test_aceptacion_sentido_no_valido(sentido):
    sec = _seccion()
    a = _aceptacion()
    a["sentido"] = sentido
    sec["aceptados"] = [a]
    with pytest.raises(ValueError):
        config._validar_controles(sec)


@pytest.mark.parametrize("sentido", ["sube", "cae", "ninguno"])
def test_aceptacion_sentidos_validos(sentido):
    sec = _seccion()
    a = _aceptacion()
    a["sentido"] = sentido
    sec["aceptados"] = [a]
    config._validar_controles(sec)


@pytest.mark.parametrize("trimestres", ["2025q3", [], [2025], None])
def test_aceptacion_trimestres_no_explicitos(trimestres):
    sec = _seccion()
    a = _aceptacion()
    a["trimestres"] = trimestres
    sec["aceptados"] = [a]
    with pytest.raises(TypeError):
        config._validar_controles(sec)


@pytest.mark.parametrize("clase", ["E", "a", "", None])
def test_aceptacion_clase_no_valida(clase):
    sec = _seccion()
    a = _aceptacion()
    a["clase"] = clase
    sec["aceptados"] = [a]
    with pytest.raises(ValueError):
        config._validar_controles(sec)


def test_age_cod_normalizados_igual_a_curar_demo():
    """Los códigos de [controles] son los literales col("age_cod") == "…" de curar_demo.py."""
    codigo = (RAIZ / "src" / "curacion" / "curar_demo.py").read_text(encoding="utf-8")
    literales = re.findall(r'col\("age_cod"\)\s*==\s*"([^"]+)"', codigo)
    assert literales, "curar_demo.py ya no compara age_cod con literales"
    assert set(config.CONTROLES_AGE_COD_NORMALIZADOS) == set(literales)


def test_cabeceras_son_las_siete_tablas_de_la_ingesta():
    codigo = (RAIZ / "src" / "ingesta" / "ingesta_faers.py").read_text(encoding="utf-8")
    tablas = re.findall(r'\("(\w+)",\s*"\w+\*\.txt"\)', codigo)
    assert len(tablas) == 7
    assert set(config.CONTROLES_CABECERAS) == set(tablas)


def test_cada_cabecera_empieza_por_primaryid_caseid():
    for tabla, cabecera in config.CONTROLES_CABECERAS.items():
        assert cabecera.startswith("primaryid$caseid$"), tabla


def test_cabeceras_iguales_a_la_muestra_byte_a_byte():
    """Adenda de la 0.6: cada cabecera esperada es la primera línea, sin terminador, de
    los .txt de la muestra sintética (solo la muestra del repo, nunca data/raw)."""
    muestra = Path(config.REFERENCIA_MUESTRA)
    for tabla, esperada in config.CONTROLES_CABECERAS.items():
        ficheros = sorted(muestra.glob(f"faers_ascii_*/ASCII/{tabla.upper()}*.txt"))
        assert len(ficheros) == 2, tabla
        for f in ficheros:
            with open(f, "rb") as fh:
                primera = fh.readline().rstrip(b"\r\n")
            assert primera == esperada.encode("utf-8"), f"{tabla}: {f.parent.parent.name}"


# --- Aceptaciones de la primera ejecución real (docs/ciencia/2026-12-07_0.6-hallazgos.md, §6) ---------

EEE_CON_FALLO = {"AT", "BE", "BG", "CZ", "DE", "DK", "ES", "FI", "FR", "GR", "HR",
                 "HU", "IE", "IT", "NL", "NO", "PL", "PT", "RO", "SE", "SI", "SK"}


def _por_referencia(sufijo):
    return [a for a in config.CONTROLES_ACEPTADOS if f"hallazgos.md, {sufijo}" in a["referencia"]]


def test_hay_27_aceptaciones_y_cubren_52_fallos():
    # La 1.0 retiró la K1 (24 trimestres de HR): 28 aceptaciones y 76 fallos pasan a 27 y 52.
    assert len(config.CONTROLES_ACEPTADOS) == 27
    assert sum(len(a["trimestres"]) for a in config.CONTROLES_ACEPTADOS) == 52
    assert [len(_por_referencia(x)) for x in ("A1", "A2", "B1", "B2", "B3", "K1")] == [23, 1, 1, 1, 1, 0]


def test_las_aceptaciones_de_a1_cubren_exactamente_los_trimestres_recodificados():
    a1 = _por_referencia("A1")
    assert {a["codigo"] for a in a1} == EEE_CON_FALLO | {"EU"}
    for a in a1:
        assert a["trimestres"] == config.GEOGRAFIA_TRIMESTRES_RECODIFICADOS, a["codigo"]
        assert a["clase"] == "A" and a["control"] == "codigo_cambio"
        assert (a["tabla"], a["columna"]) == ("demo", "reporter_country")
        assert a["sentido"] == ("sube" if a["codigo"] == "EU" else "cae")


def test_ninguna_aceptacion_tiene_comodines_ni_repite_su_clave():
    claves = [(a["control"], a["tabla"], a["columna"], a["codigo"], a["sentido"])
              for a in config.CONTROLES_ACEPTADOS]
    assert len(claves) == len(set(claves))
    for a in config.CONTROLES_ACEPTADOS:
        assert len(a["trimestres"]) == len(set(a["trimestres"]))
        assert all(re.fullmatch(r"\d{4}q[1-4]", t) for t in a["trimestres"])
        assert "*" not in a["codigo"]
        assert "5d2d6a8" in a["evidencia"] or "952ece28" in a["evidencia"] or a["clase"] == "A"


def test_hr_ya_no_tiene_aceptacion_y_es_un_codigo_normalizado():
    # La 1.0 convierte HR a años: deja de ser un fallo conocido que aceptar.
    assert not _por_referencia("K1")
    assert not [a for a in config.CONTROLES_ACEPTADOS if a["control"] == "age_cod_sin_normalizar"]
    assert "HR" in config.CONTROLES_AGE_COD_NORMALIZADOS


def test_las_de_clase_b_tienen_un_solo_trimestre():
    for x in ("B1", "B2", "B3"):
        (a,) = _por_referencia(x)
        assert a["clase"] == "B" and len(a["trimestres"]) == 1 and a["sentido"] == "sube"
    assert [_por_referencia(x)[0]["codigo"] for x in ("B1", "B2", "B3")] == ["PR", "RS", "IS"]


def test_todas_las_aceptaciones_citan_el_adr_y_las_de_clase_a_el_criterio():
    for a in config.CONTROLES_ACEPTADOS:
        assert "docs/decisiones/0043-aceptaciones-controles-0-6.md" in a["referencia"], a["codigo"]
        assert "docs/ciencia/2026-12-07_0.6-hallazgos.md" in a["referencia"] or a["clase"] == "A"
        assert ("docs/criterio.md (Fallos conocidos)" in a["referencia"]) == (a["clase"] == "A"), a["codigo"]
