"""
Partes sin Spark de la 1.7 (src/curacion/duplicados_reglas.py): control de azar,
reparto y orden de la muestra, cambio con el orden inverso, revisión ya empezada y
parámetros técnicos. Las reglas en Spark las prueba test_duplicados_pipeline.py,
con el lanzador.
"""

import copy
import hashlib

import numpy as np
import pytest

from src import config
from src import sello
from src.analisis import duplicados_revision as revision
from src.curacion import duplicados_reglas as reglas
from src.curacion import medir_duplicados as medir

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
    esperado = sorted("123", key=lambda c: hashlib.sha256(f"20261229|ficha|{c}|9".encode()).hexdigest())
    assert [f["caseid"] for f in fichas] == esperado
    assert [f["ficha"] for f in fichas] == [1, 2, 3]
    assert list(fichas[0]) == list(reglas.COLUMNAS_MUESTRA)
    texto = "".join("\t".join(str(v) for v in f.values()) + "\n" for f in fichas)
    assert reglas.huella_muestra(fichas[::-1]) == hashlib.sha256(texto.encode()).hexdigest()


def test_orden_de_las_fichas_con_un_caso_repetido():
    filas = [{"estrato": "S1", "caseid": c, "primaryid": c + "1", "caseid_precedente": p,
              "primaryid_precedente": p + "1"} for c, p in (("1", "7"), ("1", "8"), ("2", "7"), ("1", "9"))]

    def huella(par):
        return hashlib.sha256(f"20261229|ficha|{par[0]}|{par[1]}".encode()).hexdigest()

    esperado = sorted(((f["caseid"], f["caseid_precedente"]) for f in filas), key=huella)
    # Con esta semilla, las fichas del caso repetido no salen seguidas ni por precedente.
    assert [c for c, _ in esperado] != sorted(c for c, _ in esperado)
    for entrada in (filas, filas[::-1]):
        fichas = reglas.numerar_fichas(entrada, "20261229")
        assert [(f["caseid"], f["caseid_precedente"]) for f in fichas] == esperado


@pytest.mark.parametrize("directo,inverso,n1,n2,publicar", [
    ((100, 200), (100, 200), 0.0, 0.0, False),
    ((100, 200), (110, 180), 0.1, 0.1, False),
    ((100, 200), (111, 200), 0.11, 0.0, True),
    # Un trasvase deja igual la suma y aun así activa el rango.
    ((100, 900), (150, 850), 0.5, 50 / 900, True),
    ((0, 10), (0, 10), 0.0, 0.0, False),
    ((0, 10), (1, 10), None, 0.0, True),
])
def test_cambios_con_el_orden_inverso(directo, inverso, n1, n2, publicar):
    salida = reglas.cambios_orden_inverso(directo, inverso, 0.10)
    assert salida == {"n1": pytest.approx(n1), "n2": pytest.approx(n2), "publicar_rango": publicar}


def test_grupos_que_cuentan_para_el_tope():
    assert set(reglas.GRUPOS_AFECTADOS) - set(reglas.GRUPOS_TOPE) == {"partir_ventana"}


def test_los_nombres_de_la_revision_son_los_mismos():
    for nombre in ("FICHAS_HTML", "ETIQUETAS_TSV", "COPIA_ETIQUETAS"):
        assert getattr(reglas, nombre) == getattr(revision, nombre)


@pytest.mark.parametrize("relativa,texto,para", [
    ("repo/" + reglas.COPIA_ETIQUETAS, "", True),
    ("revision/fichas.html", "<html>", True),
    ("revision/etiquetas.tsv", "ficha\tetiqueta\tmotivo\tmuestra_sha256\n1\t\t\tabc\n", True),
    ("revision/fichas.html", "", False),
    ("revision/etiquetas.tsv", "", False),
    ("revision/resumen_x.json", "{}", False),
])
def test_revision_empezada(tmp_path, relativa, texto, para):
    ruta = tmp_path / relativa
    ruta.parent.mkdir(parents=True)
    ruta.write_text(texto, encoding="utf-8")
    assert reglas.revision_empezada(tmp_path / "revision", tmp_path / "repo") == ([ruta] if para else [])


def test_sin_carpeta_no_hay_revision_empezada(tmp_path):
    assert reglas.revision_empezada(tmp_path / "revision", tmp_path / "repo") == []


@pytest.mark.parametrize("existe", [False, True])
def test_la_carpeta_de_revision_queda_en_0700(tmp_path, existe):
    carpeta = tmp_path / "data" / "_base_1.7"
    if existe:
        carpeta.mkdir(parents=True)
        carpeta.chmod(0o755)
    reglas.preparar_carpeta(carpeta)
    assert carpeta.stat().st_mode & 0o777 == 0o700


class _LlegaASpark(Exception):
    pass


@pytest.fixture
def script(tmp_path, monkeypatch):
    """main() de medir_duplicados sobre carpetas temporales, sin sesión de Spark."""
    def sin_spark():
        raise _LlegaASpark

    carpeta = tmp_path / "data" / "_base_1.7"
    monkeypatch.setattr(config, "RUTAS_REVISION", str(carpeta))
    monkeypatch.setattr(config, "RAIZ_REPO", tmp_path / "repo")
    monkeypatch.setattr(sello.Ejecucion, "desde_lanzador", lambda *_: None)
    monkeypatch.setattr(medir, "crear_spark", sin_spark)
    return tmp_path, carpeta


def test_sin_revision_empezada_el_script_sigue_y_deja_la_carpeta_en_0700(script):
    _, carpeta = script
    with pytest.raises(_LlegaASpark):
        medir.main()
    assert carpeta.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize("relativa", [
    "data/_base_1.7/" + reglas.FICHAS_HTML,
    "data/_base_1.7/" + reglas.ETIQUETAS_TSV,
    "repo/" + reglas.COPIA_ETIQUETAS,
])
def test_con_fichas_o_etiquetas_el_script_para_sin_escribir(script, relativa, capsys):
    raiz, carpeta = script
    ruta = raiz / relativa
    ruta.parent.mkdir(parents=True)
    ruta.write_text("algo\n", encoding="utf-8")
    antes = sorted(raiz.rglob("*"))
    assert medir.main() == medir.SALIDA_ETIQUETAS == 5
    assert ruta.name in capsys.readouterr().err
    assert ruta.read_text(encoding="utf-8") == "algo\n"
    assert set(sorted(raiz.rglob("*"))) - set(antes) <= {carpeta.parent, carpeta}
    assert carpeta.stat().st_mode & 0o777 == 0o700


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
