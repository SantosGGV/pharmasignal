"""
Pruebas del diccionario de equivalencias de RxNorm (1.1, paso 4).

Sin Spark y sin red: escriben en carpetas temporales. Las claves son ficticias,
para no versionar grafías reales.
"""

import json
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

import config  # noqa: E402
from ingesta.fuentes import equivalencias as eq  # noqa: E402

FILAS = [
    ("clave_a", "drugname_norm", "111", "exacto"),
    ("clave_ñ", "prod_ai_norm", "222", "exacto"),
    ("clave_b", "drugname_norm", "111", "ingrediente"),
]
UNIDADES = {"111": ["zeta", "alfa"], "222": ["beta"]}


def _escribir(destino, filas=FILAS):
    return eq.escribir(destino, filas, UNIDADES, "version_ficticia", "2026-12-16")


def test_huella_conocida():
    assert config.RXNORM_HUELLA_HEX == 16
    assert eq.huella("clave_a") == "f633a0b28f4968dc"
    # UTF-8 y no otra codificación
    assert eq.huella("clave_ñ") == "ee05059fdcceb935"


def test_huella_rechaza_clave_no_valida():
    for mala in ("", None, 5):
        with pytest.raises(ValueError):
            eq.huella(mala)


def test_fichero_segun_primer_caracter():
    assert eq.nombre_fichero("f633a0b28f4968dc") == "equivalencias_f.tsv"


def test_escribe_16_ficheros_unidades_y_meta(tmp_path):
    meta = _escribir(tmp_path)
    nombres = sorted(p.name for p in tmp_path.iterdir())
    esperados = sorted([f"equivalencias_{h}.tsv" for h in "0123456789abcdef"] + ["unidades.tsv", "meta.json"])
    assert nombres == esperados
    assert set(meta["sha256"]) == set(esperados) - {"meta.json"}
    assert (tmp_path / "equivalencias_f.tsv").read_text(encoding="utf-8").splitlines()[0] == "huella\tcampo\trxcui_pa\tmetodo"
    assert (tmp_path / "unidades.tsv").read_text(encoding="utf-8").splitlines()[1] == "111\talfa / zeta"
    # la grafía no aparece en claro en ningún fichero
    assert all(b"clave_" not in p.read_bytes() for p in tmp_path.iterdir())


def test_determinismo_byte_a_byte(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _escribir(a)
    _escribir(b, filas=list(reversed(FILAS)))
    for p in sorted(a.iterdir()):
        assert p.read_bytes() == (b / p.name).read_bytes(), p.name


def test_ida_y_vuelta(tmp_path):
    _escribir(tmp_path)
    equivalencias, unidades, meta = eq.leer(tmp_path)
    assert equivalencias[(eq.huella("clave_a"), "drugname_norm")] == ("111", "exacto")
    assert len(equivalencias) == 3
    assert unidades == {"111": "alfa / zeta", "222": "beta"}
    assert meta["version_rxnorm"] == "version_ficticia"
    assert eq.verificar(tmp_path) == meta


def test_integridad_detecta_cambio(tmp_path):
    _escribir(tmp_path)
    fichero = tmp_path / "equivalencias_f.tsv"
    fichero.write_bytes(fichero.read_bytes() + b"")
    eq.verificar(tmp_path)
    fichero.write_bytes(fichero.read_bytes().replace(b"111", b"999"))
    with pytest.raises(ValueError, match="sha256"):
        eq.verificar(tmp_path)


def test_integridad_detecta_fichero_ausente(tmp_path):
    _escribir(tmp_path)
    (tmp_path / "equivalencias_3.tsv").unlink()
    with pytest.raises(ValueError, match="Falta"):
        eq.verificar(tmp_path)


def test_limite_de_tamano(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RXNORM_FICHERO_MAX_KB", 1)
    filas = [(f"clave_{i}", "drugname_norm", "1", "exacto") for i in range(500)]
    with pytest.raises(ValueError, match="tope"):
        eq.escribir(tmp_path, filas, {}, "v", "2026-12-16")


def test_limite_de_tamano_al_leer(tmp_path, monkeypatch):
    _escribir(tmp_path)
    monkeypatch.setattr(config, "RXNORM_FICHERO_MAX_KB", 0)
    with pytest.raises(ValueError, match="tope"):
        eq.leer(tmp_path)


def test_fichero_versionado_cumple_el_tope():
    destino = Path(config.RXNORM_EQUIVALENCIAS)
    for p in destino.glob("*.tsv"):
        assert p.stat().st_size <= config.RXNORM_FICHERO_MAX_KB * 1024


def test_colision_es_error(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RXNORM_HUELLA_HEX", 1)
    vistas = {}
    for i in range(100):
        clave = f"clave_{i}"
        h = eq.huella(clave)
        if h in vistas:
            filas = [(vistas[h], "drugname_norm", "1", "exacto"), (clave, "drugname_norm", "2", "exacto")]
            break
        vistas[h] = clave
    with pytest.raises(ValueError, match="Colisión"):
        eq.escribir(tmp_path, filas, {}, "v", "2026-12-16")


def test_misma_clave_con_valores_distintos_es_error(tmp_path):
    filas = [("clave_a", "drugname_norm", "1", "exacto"), ("clave_a", "drugname_norm", "2", "exacto")]
    with pytest.raises(ValueError):
        eq.escribir(tmp_path, filas, {}, "v", "2026-12-16")


@pytest.mark.parametrize(
    "fila",
    [
        ("clave_a", "Campo Malo", "1", "exacto"),
        ("clave_a", "drugname_norm", "abc", "exacto"),
        ("clave_a", "drugname_norm", "", "exacto"),
        ("clave_a", "drugname_norm", "1\t2", "exacto"),
        ("clave_a", "drugname_norm", "1", "con\nsalto"),
        ("clave_a", "drugname_norm", "1", ""),
    ],
)
def test_escritura_rechaza_filas_malformadas(tmp_path, fila):
    with pytest.raises(ValueError):
        eq.escribir(tmp_path, [fila], {}, "v", "2026-12-16")


def test_escritura_rechaza_meta_y_unidades_malformadas(tmp_path):
    with pytest.raises(ValueError):
        eq.escribir(tmp_path, [], {}, "v", "16/12/2026")
    with pytest.raises(ValueError):
        eq.escribir(tmp_path, [], {"x": ["a"]}, "v", "2026-12-16")
    with pytest.raises(ValueError):
        eq.escribir(tmp_path, [], {"1": []}, "v", "2026-12-16")
    with pytest.raises(ValueError):
        eq.escribir(tmp_path, [], {"1": ["a\tb"]}, "v", "2026-12-16")


def _reescribir_con_meta(tmp_path, nombre, contenido):
    """Cambia un fichero y rehace meta.json, para probar la validación de filas."""
    (tmp_path / nombre).write_bytes(contenido)
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    meta["sha256"][nombre] = eq._sha256_bytes(contenido)
    (tmp_path / "meta.json").write_text(json.dumps(meta, sort_keys=True, indent=2) + "\n", encoding="utf-8")


@pytest.mark.parametrize(
    "linea",
    [
        "f633a0b28f4968dc\tdrugname_norm\t111",  # faltan columnas
        "f633a0b28f4968dc\tdrugname_norm\t111\texacto\textra",  # sobran
        "F633A0B28F4968DC\tdrugname_norm\t111\texacto",  # mayúsculas
        "f633a0b2\tdrugname_norm\t111\texacto",  # huella corta
        "f633a0b28f4968dc\tdrugname_norm\tabc\texacto",  # rxcui no numérico
        "0633a0b28f4968dc\tdrugname_norm\t111\texacto",  # fichero equivocado
    ],
)
def test_lectura_rechaza_filas_malformadas(tmp_path, linea):
    _escribir(tmp_path)
    cab = "huella\tcampo\trxcui_pa\tmetodo\n"
    _reescribir_con_meta(tmp_path, "equivalencias_f.tsv", (cab + linea + "\n").encode("utf-8"))
    with pytest.raises(ValueError):
        eq.leer(tmp_path)


def test_lectura_rechaza_cabecera_y_desorden(tmp_path):
    _escribir(tmp_path)
    _reescribir_con_meta(tmp_path, "equivalencias_f.tsv", b"otra\tcabecera\n")
    with pytest.raises(ValueError, match="cabecera"):
        eq.leer(tmp_path)
    cab = "huella\tcampo\trxcui_pa\tmetodo\n"
    dos = "f633a0b28f4968dc\tdrugname_norm\t1\texacto\n"
    antes = "f0000000000000aa\tdrugname_norm\t1\texacto\n"
    _reescribir_con_meta(tmp_path, "equivalencias_f.tsv", (cab + dos + antes).encode("utf-8"))
    with pytest.raises(ValueError, match="desordenadas"):
        eq.leer(tmp_path)


def test_lectura_rechaza_meta_distinto(tmp_path):
    _escribir(tmp_path)
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    meta["extra"] = 1
    (tmp_path / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ValueError, match="meta.json"):
        eq.leer(tmp_path)
    (tmp_path / "meta.json").write_text("no es json", encoding="utf-8")
    with pytest.raises(ValueError, match="ilegible"):
        eq.leer(tmp_path)


def test_diccionario_versionado_es_integro():
    meta = eq.verificar(config.RXNORM_EQUIVALENCIAS)
    assert meta["huella_hex"] == config.RXNORM_HUELLA_HEX


# Revisión de método de la 1.1. Dos RxCUI pueden tener el mismo nombre de unidad: el
# diccionario versionado (RxNorm 07-Dec-2026) tiene «betamethasone» (1514 y 1007039) y
# «meningococcal group B vaccine» (1593128 y 1601401). Decisión: leer() no los rechaza. El
# nombre solo se muestra; la identidad es el RxCUI, que va en la clave de
# oro/senales_principio_activo (src/analisis/desproporcion.py, CLAVE_PA), así que no se
# funden. Rechazarlos invalidaría el diccionario versionado (y con él la curación) por un
# hecho de RxNorm que el análisis ya resuelve.

def test_dos_rxcui_con_el_mismo_nombre_se_aceptan_y_se_conservan(tmp_path):
    unidades = {"111": ["gemelo"], "222": ["gemelo"]}
    eq.escribir(tmp_path, FILAS, unidades, "version_ficticia", "2026-12-16")
    _, leidas, _ = eq.leer(tmp_path)
    assert leidas == {"111": "gemelo", "222": "gemelo"}
    eq.verificar(tmp_path)


def test_el_diccionario_versionado_tiene_los_nombres_repetidos_conocidos():
    """Si cambian, hay que revisar que la clave por RxCUI sigue haciendo falta (y esta lista)."""
    _, unidades, _ = eq.leer(config.RXNORM_EQUIVALENCIAS)
    por_nombre = {}
    for rxcui, nombre in unidades.items():
        por_nombre.setdefault(nombre, set()).add(rxcui)
    repetidos = {n: r for n, r in por_nombre.items() if len(r) > 1}
    assert repetidos == {"betamethasone": {"1514", "1007039"},
                         "meningococcal group B vaccine": {"1593128", "1601401"}}
