"""
Pruebas de la sección [rxnorm] de config.toml y de su validación (1.1).

No usan Spark, no leen datos y no tocan la red: comprueban la forma de la
configuración y cómo se resuelven sus rutas.
"""

import copy
import importlib
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

import config  # noqa: E402


def _seccion():
    """Copia de [rxnorm] tal como está en config.toml, para estropearla en cada prueba."""
    return copy.deepcopy(config._cfg["rxnorm"])


def test_la_seccion_real_es_valida():
    config._validar_rxnorm(_seccion())


def test_constantes_expuestas():
    assert config.RXNORM_URL_BASE == "https://rxnav.nlm.nih.gov/REST"
    assert config.RXNORM_PETICIONES_POR_SEGUNDO == 10
    assert config.RXNORM_REINTENTOS == 3
    assert config.RXNORM_TIMEOUT_S == 30
    assert config.RXNORM_ESPERA_REINTENTO_S == 2
    assert config.RXNORM_CLAVE_MAX_CARACTERES == 200
    assert config.RXNORM_MAX_BYTES_RESPUESTA == 5000000
    assert config.RXNORM_HUELLA_HEX == 16
    assert config.RXNORM_FICHERO_MAX_KB == 1000
    assert config.RXNORM_COBERTURA_MIN == 0.95
    assert config.RXNORM_MEMORIA_GB == 6
    assert config.RXNORM_FILAS_LOTE == 1000000
    assert "tablet" in config.RXNORM_PALABRAS_FORMA
    assert "capsule" in config.RXNORM_PALABRAS_FORMA


def test_palabras_forma_son_exactamente_las_del_dictamen():
    # Dictamen previo de la 1.1, sección 7: ampliar o recortar la lista exige un ADR.
    aprobadas = {
        "tablet", "tablets", "capsule", "capsules", "injection", "injectable",
        "solution", "suspension", "syrup", "elixir", "cream", "ointment", "gel",
        "lotion", "patch", "spray", "powder", "granules", "drops", "inhaler",
        "suppository", "film", "lozenge", "implant", "emulsion", "foam",
    }
    assert len(aprobadas) == 26
    assert len(config.RXNORM_PALABRAS_FORMA) == 26
    assert set(config.RXNORM_PALABRAS_FORMA) == aprobadas


def test_palabras_sal_son_exactamente_las_del_anexo_c4():
    # Anexo C4 de la 1.1 (docs/ciencia/2026-12-25_1.1-anexo-c4.md, §4, paso 2): lista
    # cerrada y preregistrada antes de que exista la hoja del censo. Cambiarla exige un ADR.
    iones = {
        "acetate", "besilate", "besylate", "bitartrate", "bromide", "calcium", "chloride",
        "citrate", "dihydrochloride", "dimesylate", "dipotassium", "disodium", "fumarate",
        "gluconate", "hcl", "hemifumarate", "hydrobromide", "hydrochloride", "hyclate",
        "iodide", "lactate", "magnesium", "malate", "maleate", "meglumine", "mesilate",
        "mesylate", "monosodium", "nitrate", "olamine", "pamoate", "phosphate", "potassium",
        "sodium", "succinate", "sulfate", "sulphate", "tartrate", "tosilate", "tosylate",
        "trifenatate", "tromethamine", "xinafoate",
    }
    esteres = {"butyrate", "cypionate", "decanoate", "dipropionate", "enanthate", "furoate",
               "palmitate", "propionate", "undecanoate", "valerate"}
    hidratos = {"anhydrous", "dihydrate", "hemihydrate", "hexahydrate", "hydrate",
                "monohydrate", "sesquihydrate", "trihydrate"}
    assert (len(iones), len(esteres), len(hidratos)) == (43, 10, 8)
    assert len(config.RXNORM_PALABRAS_SAL) == 61
    assert set(config.RXNORM_PALABRAS_SAL) == iones | esteres | hidratos


def test_palabras_sal_dejan_fuera_lo_que_se_revisa_a_mano():
    # Profármacos y ésteres con nombre propio, acetonide y hexacetonide: se revisan (anexo C4).
    fuera = {"etexilate", "fosamil", "disoproxil", "alafenamide", "medoxomil", "mofetil",
             "axetil", "pivoxil", "proxetil", "marboxil", "acetonide", "hexacetonide"}
    assert not fuera & set(config.RXNORM_PALABRAS_SAL)


def test_umbrales_del_censo_c5():
    assert config.RXNORM_CENSO_VOLUMEN_MIN == 0.99
    assert config.RXNORM_H2_COTA_MIN == 0.97


def test_no_hay_clave_de_busqueda_aproximada():
    # El dictamen prohíbe la coincidencia aproximada (D3): ni clave ni constante.
    for clave in config._cfg["rxnorm"]:
        assert "aproxim" not in clave and "fuzzy" not in clave and "search" not in clave
    assert not [n for n in dir(config) if n.startswith("RXNORM_") and "APROX" in n]


def test_la_cache_expande_la_virgulilla():
    assert not config.RXNORM_CACHE.startswith("~")
    assert config.RXNORM_CACHE.endswith("/.cache/pharmasignal/rxnav")


def test_la_url_base_de_rxnav_esta_entre_los_dominios_permitidos():
    from urllib.parse import urlparse
    assert urlparse(config.RXNORM_URL_BASE).hostname in config.AUTONOMIA_DOMINIOS


def test_equivalencias_se_resuelven_contra_la_raiz_del_repo(monkeypatch):
    monkeypatch.delenv("PHARMASIGNAL_EQUIVALENCIAS", raising=False)
    monkeypatch.setenv("PHARMASIGNAL_BASE", "/otra/base")
    try:
        recargado = importlib.reload(config)
        assert recargado.RXNORM_EQUIVALENCIAS == str(RAIZ / "data/diccionarios/rxnorm")
    finally:
        monkeypatch.undo()
        importlib.reload(config)


def test_la_variable_sobreescribe_las_equivalencias(monkeypatch, tmp_path):
    monkeypatch.setenv("PHARMASIGNAL_EQUIVALENCIAS", str(tmp_path))
    try:
        assert importlib.reload(config).RXNORM_EQUIVALENCIAS == str(tmp_path)
    finally:
        monkeypatch.undo()
        importlib.reload(config)


def test_la_variable_vacia_no_sobreescribe(monkeypatch):
    monkeypatch.setenv("PHARMASIGNAL_EQUIVALENCIAS", "")
    try:
        assert importlib.reload(config).RXNORM_EQUIVALENCIAS == str(RAIZ / "data/diccionarios/rxnorm")
    finally:
        monkeypatch.undo()
        importlib.reload(config)


@pytest.mark.parametrize("clave", [
    "url_base", "peticiones_por_segundo", "reintentos", "timeout_s", "max_bytes_respuesta",
    "cache", "equivalencias", "huella_hex", "fichero_max_kb", "cobertura_min",
    "h6_max", "memoria_gb", "filas_lote", "palabras_forma",
    "palabras_sal", "censo_volumen_min", "h2_cota_min",
])
def test_falta_una_clave(clave):
    sec = _seccion()
    del sec[clave]
    with pytest.raises((KeyError, TypeError)):
        config._validar_rxnorm(sec)


@pytest.mark.parametrize("clave, valor", [
    ("url_base", 5),
    ("peticiones_por_segundo", "10"),
    ("peticiones_por_segundo", True),
    ("reintentos", 2.5),
    ("timeout_s", "30"),
    ("max_bytes_respuesta", 1.5e6),
    ("cache", None),
    ("equivalencias", 3),
    ("huella_hex", "16"),
    ("fichero_max_kb", 1000.0),
    ("cobertura_min", 1),
    ("h6_max", 1),
    ("memoria_gb", "6"),
    ("filas_lote", 1e6),
    ("palabras_forma", "tablet"),
    ("palabras_forma", [1, 2]),
    ("palabras_forma", []),
    ("palabras_sal", "sodium"),
    ("palabras_sal", [1, 2]),
    ("palabras_sal", []),
    ("censo_volumen_min", 1),
    ("censo_volumen_min", "0.99"),
    ("h2_cota_min", 1),
    ("h2_cota_min", True),
])
def test_tipo_no_valido(clave, valor):
    sec = _seccion()
    sec[clave] = valor
    with pytest.raises(TypeError):
        config._validar_rxnorm(sec)


@pytest.mark.parametrize("clave, valor", [
    ("peticiones_por_segundo", 0),
    ("timeout_s", -1),
    ("max_bytes_respuesta", 0),
    ("reintentos", -1),
    ("fichero_max_kb", 0),
    ("memoria_gb", 0),
    ("filas_lote", 0),
    ("cobertura_min", 0.0),
    ("cobertura_min", 1.5),
    ("h6_max", 0.0),
    ("h6_max", 1.5),
    ("huella_hex", 4),
    ("huella_hex", 65),
    ("url_base", "http://rxnav.nlm.nih.gov/REST"),
    ("url_base", "https://rxnav.nlm.nih.gov/REST/"),
    ("cache", "  "),
    ("equivalencias", ""),
    ("palabras_forma", ["Tablet"]),
    ("palabras_forma", ["eye drops"]),
    ("palabras_forma", ["tablet", "tablet"]),
    ("palabras_sal", ["Sodium"]),
    ("palabras_sal", ["sodium chloride"]),
    ("palabras_sal", ["sodium", "sodium"]),
    ("censo_volumen_min", 0.0),
    ("censo_volumen_min", 1.5),
    ("h2_cota_min", 0.0),
    ("h2_cota_min", 1.5),
])
def test_valor_fuera_de_rango(clave, valor):
    sec = _seccion()
    sec[clave] = valor
    with pytest.raises(ValueError):
        config._validar_rxnorm(sec)
