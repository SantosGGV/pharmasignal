"""
Alcance de la prueba de referencia (0.5): qué scripts del lanzador se ejecutan
sobre la muestra y cuáles quedan fuera, con su motivo. Es rápida y no usa Spark.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

import pandas as pd
import pytest
from deltalake import DeltaTable

from src import config, sello

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import comparar_tablas as ct  # noqa: E402

FASES = {f["nombre"]: f for f in config.LANZADOR_FASES}
SCRIPTS_FASES = {s for f in config.LANZADOR_FASES for s in f["scripts"]}


def _plan():
    """Scripts que ejecutaría la prueba, por fase y en el orden del lanzador."""
    fuera = {f["script"] for f in config.REFERENCIA_FUERA}
    plan = {}
    for f in config.LANZADOR_FASES:
        scripts = [os.path.basename(s) for s in f["scripts"] if s not in fuera]
        if scripts:
            plan[f["nombre"]] = scripts
    return plan


def test_cada_script_de_fuera_existe_y_pertenece_a_una_fase():
    assert config.REFERENCIA_FUERA
    for f in config.REFERENCIA_FUERA:
        assert os.path.isfile(f["script"]), f["script"]
        assert f["script"] in SCRIPTS_FASES, f["script"]
        assert f["motivo"].strip()


def test_no_hay_scripts_repetidos_en_fuera():
    scripts = [f["script"] for f in config.REFERENCIA_FUERA]
    assert len(scripts) == len(set(scripts))


def test_validacion_y_control_son_fases_aparte():
    assert FASES["validacion"]["scripts"] == [str(config.RAIZ_REPO / "src/curacion/validar_curacion.py")]
    assert FASES["control"]["scripts"] == [str(config.RAIZ_REPO / "src/analisis/validar_senales.py")]


def test_el_plan_que_queda():
    assert _plan() == {
        "ingesta": ["ingesta_faers.py"],
        "curacion": [
            "curar_demo.py", "curar_drug.py", "curar_reac.py", "curar_outc.py",
            "curar_indi.py", "curar_ther.py", "curar_rpsr.py", "curar_geografia.py",
        ],
        "analisis": ["prr_ror.py"],
    }


def test_valores_de_la_seccion_referencia():
    assert config.REFERENCIA_MUESTRA == str(config.RAIZ_REPO / "tests/referencia/muestra")
    assert config.REFERENCIA_MEMORIA_MIN_GB == 18
    assert config.REFERENCIA_RTOL == 1e-9


# --- Extremo a extremo (0.5, paso 6) -------------------------------------------------
# Pasan ingesta, curación y prr_ror.py por el lanzador sobre la muestra sintética, en una
# base temporal, y comparan las tablas Delta con tests/referencia/esperado.json. Lanzan
# Spark: solo corren con --referencia. Los datos son sintéticos: lo que se comprueba son
# las cifras de la muestra, no que el criterio sea válido ni que una señal sea causal.

RAIZ = Path(__file__).resolve().parents[1]
ORACULO = RAIZ / "tests" / "referencia" / "calculo_independiente.py"
ESPERADO = RAIZ / "tests" / "referencia" / "esperado.json"
HUELLA = RAIZ / "tests" / "referencia" / "huella.json"

BRONCE = ["demo", "drug", "indi", "outc", "reac", "rpsr", "ther"]
PLATA = ["demo_curado", "drug_curado", "reac_curado", "outc_curado", "indi_curado",
         "ther_curado", "rpsr_curado", "demo_geo"]
ORO = ["senales_prr_ror"]
CAPAS = [("ingesta", config.RUTAS_BRONCE, BRONCE), ("curacion", config.RUTAS_PLATA, PLATA),
         ("analisis", config.RUTAS_ORO, ORO)]
TRIMESTRES_MUESTRA = ["2025q2", "2025q3"]
# Lo que se compara con el esperado (el resto de su contenido son textos y umbrales, que
# comprueba test_referencia.py contra config.toml).
CLAVES_ESPERADO = ("d_corregida", "bronce", "plata", "oro", "fallos_fijados")
CABECERA_CIFRAS = "Cifras de la muestra distintas del esperado (los datos son sintéticos)"

referencia = pytest.mark.referencia


def _cargar_oraculo():
    spec = importlib.util.spec_from_file_location("calculo_independiente", ORACULO)
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _tabla(ref, ruta_capa, nombre):
    """Ruta de una tabla de la base temporal a partir de la ruta de su capa en la config."""
    return ref.base / Path(ruta_capa).relative_to(config.BASE) / nombre


def _todas(ref):
    """[(capa, fase, tabla, ruta)] de las 16 tablas que tiene que escribir la ejecución."""
    return [(Path(ruta_capa).name, fase, t, _tabla(ref, ruta_capa, t))
            for fase, ruta_capa, tablas in CAPAS for t in tablas]


def leer_delta(ruta):
    """Una tabla Delta como DataFrame, sin Spark. Los enteros, anulables, y los textos,
    como objetos con None, que es lo que espera el cálculo independiente."""
    import pyarrow as pa
    tabla = DeltaTable(str(ruta)).to_pyarrow_table()
    df = tabla.to_pandas(types_mapper={pa.int32(): pd.Int64Dtype(), pa.int64(): pd.Int64Dtype()}.get)
    for c in df.columns:
        if df[c].dtype == object or pd.api.types.is_string_dtype(df[c]):
            df[c] = df[c].astype(object).where(df[c].notna(), None)
    return df


def cifras_obtenidas(ref):
    """Las cifras de las tablas de la base temporal con la forma de esperado.json.

    Reutiliza los resúmenes del cálculo independiente (`_dist`, `_resumen_plata` y
    `_fallos`), que solo agregan: el cálculo de las cifras es el del pipeline. Dos
    cosas no están en las tablas y se sacan de ellas: N, de los reportes con un par
    en plata (PS en drug_curado y alguna reacción), y `d_corregida`, de cuánto se
    separa d de N − a − b − c con las casillas reales.
    """
    ind = _cargar_oraculo()
    bronce = {t: leer_delta(_tabla(ref, config.RUTAS_BRONCE, t)) for t in BRONCE}
    plata = {t: leer_delta(_tabla(ref, config.RUTAS_PLATA, t)) for t in PLATA}
    drug, reac = plata["drug_curado"], plata["reac_curado"]
    n = len(set(drug.loc[drug["rol"] == "PS", "primaryid"]) & set(reac["primaryid"]))
    filas = [{k: (bool(v) if k in ("es_senal", "ror_significativo") else v if isinstance(v, str) else float(v))
              for k, v in f.items()}
             for f in DeltaTable(str(_tabla(ref, config.RUTAS_ORO, "senales_prr_ror")))
             .to_pyarrow_table().to_pylist()]
    desvio = {round(f["d"] - (n - (f["a"] - 0.5) - (f["b"] - 0.5) - (f["c"] - 0.5)), 6) for f in filas}
    d_corregida = {frozenset({0.5}): True, frozenset({-1.0}): False}.get(frozenset(desvio))
    return {
        "d_corregida": d_corregida,
        "bronce": {t: {"filas": len(df), "por_trimestre": ind._dist(df["trimestre"])}
                   for t, df in bronce.items()},
        "plata": ind._resumen_plata(plata),
        "oro": {"senales_prr_ror": {
            "n": n, "combinaciones": len(filas),
            "senales": sum(f["es_senal"] for f in filas),
            "ror_significativas": sum(f["ror_significativo"] for f in filas),
            "senal_y_ror": sum(f["es_senal"] and f["ror_significativo"] for f in filas),
            "filas": filas}},
        "fallos_fijados": ind._fallos(plata, n, filas, {"d_corregida": d_corregida}),
    }


@pytest.fixture(scope="module")
def exito(referencia):
    """La ejecución terminó bien; si no, el resto de pruebas no tiene nada que comparar."""
    if referencia.rc != 0:
        pytest.fail(f"La ejecución de referencia terminó con código {referencia.rc}: no hay "
                    "tablas que comparar. Mira test_ejecucion_termina_bien.", pytrace=False)
    return referencia


@pytest.fixture(scope="module")
def cifras(exito):
    """(diferencias, obtenido proyectado, esperado proyectado) de las cifras de la muestra."""
    ind = _cargar_oraculo()
    esperado = json.loads(ESPERADO.read_text(encoding="utf-8"))
    obtenido = ind.proyectar(cifras_obtenidas(exito))
    esperado = ind.proyectar({k: esperado[k] for k in CLAVES_ESPERADO})
    (exito.base / "obtenido.json").write_text(
        json.dumps(obtenido, ensure_ascii=False, indent=1, sort_keys=True, default=str), encoding="utf-8")
    return ind.diferencias(obtenido, esperado, config.REFERENCIA_RTOL), obtenido, esperado


def _pares(proyectado):
    return set(proyectado["oro"]["senales_prr_ror"]["filas"])


@referencia
def test_ejecucion_termina_bien(referencia):
    assert referencia.rc == 0, (
        f"El lanzador terminó con código {referencia.rc}. Cola de la salida y del log:\n"
        + referencia.cola())
    assert referencia.id_ejecucion, "el lanzador no dijo el id de la ejecución"


@referencia
def test_se_escriben_exactamente_las_tablas_esperadas(exito):
    for _, ruta_capa, tablas in CAPAS:
        carpeta = exito.base / Path(ruta_capa).relative_to(config.BASE)
        presentes = {p.name for p in carpeta.iterdir()}
        delta = {p.name for p in carpeta.iterdir() if (p / "_delta_log").is_dir()}
        assert presentes == set(tablas), (
            f"{carpeta.name}: sobran {sorted(presentes - set(tablas))} o faltan "
            f"{sorted(set(tablas) - presentes)}")
        assert delta == set(tablas), f"{carpeta.name}: no son todas tablas Delta"
    assert (exito.ejecuciones / "_delta_log").is_dir(), "no se ha escrito la tabla de ejecuciones"


@referencia
def test_el_sello_de_cada_tabla(exito):
    sellos = {}
    for capa, fase, t, ruta in _todas(exito):
        s = sello.leer(ruta, ejecuciones=exito.ejecuciones, base=exito.base)
        assert s is not None, f"{capa}/{t}: sin sello"
        sellos[f"{capa}/{t}"] = s
        assert s["ejecucion"] == exito.id_ejecucion, f"{capa}/{t}: otra ejecución ({s['ejecucion']})"
        assert s["origen"] == "lanzador", f"{capa}/{t}: origen {s['origen']}"
        assert s["fase"] == fase, f"{capa}/{t}: fase {s['fase']}, esperada {fase}"
        assert s["trimestres"] == TRIMESTRES_MUESTRA, f"{capa}/{t}: trimestres {s['trimestres']}"
    assert len({(s["commit"], s["sucio"]) for s in sellos.values()}) == 1, "commit o estado git distintos"


@referencia
def test_la_ejecucion_queda_anotada_en_la_base_temporal(exito):
    filas = DeltaTable(str(exito.ejecuciones)).to_pyarrow_table().to_pylist()
    assert filas, "la tabla de ejecuciones está vacía"
    assert {f["ejecucion"] for f in filas} == {exito.id_ejecucion}
    assert {f["origen"] for f in filas} == {"lanzador"}
    assert {f["orden"] for f in filas} == {"todo"}
    assert {f["codigo_salida"] for f in filas} == {0}
    anotadas = {f["tabla"]: f["version"] for f in filas}
    esperadas = {}
    for _, _, _, ruta in _todas(exito):
        esperadas[sello.relativa(ruta, exito.base)] = sello.leer(
            ruta, ejecuciones=exito.ejecuciones, base=exito.base)["version_tabla"]
    assert anotadas == esperadas, "las tablas o versiones anotadas no son las que se escribieron"


@referencia
def test_la_base_real_queda_intacta(exito):
    assert Path(exito.base).resolve() != Path(config.BASE).resolve()
    assert exito.real_antes == exito.real_despues, (
        "las versiones Delta de la base real han cambiado durante la prueba: "
        f"antes {exito.real_antes}, después {exito.real_despues}")


@referencia
def test_cifras_de_bronce_de_la_muestra(cifras):
    distintas = [d for d in cifras[0] if d.startswith("bronce")]
    assert not distintas, f"{CABECERA_CIFRAS}, bronce: {distintas[:20]}"


@referencia
def test_cifras_de_plata_de_la_muestra(cifras):
    distintas = [d for d in cifras[0] if d.startswith("plata")]
    assert not distintas, f"{CABECERA_CIFRAS}, plata: {distintas[:20]}"


@referencia
def test_mismo_conjunto_de_pares_de_la_muestra(cifras):
    _, obtenido, esperado = cifras
    solo_obtenidos, solo_esperados = _pares(obtenido) - _pares(esperado), _pares(esperado) - _pares(obtenido)
    assert not solo_obtenidos and not solo_esperados, (
        f"Pares de la muestra distintos: solo en las tablas {sorted(solo_obtenidos)}; "
        f"solo en el esperado {sorted(solo_esperados)}")


@referencia
def test_cifras_de_oro_de_la_muestra(cifras):
    diferencias, obtenido, esperado = cifras
    sueltos = {f"oro.senales_prr_ror.filas.{p}" for p in _pares(obtenido) ^ _pares(esperado)}
    distintas = [d for d in diferencias if d.startswith("oro") and d not in sueltos]
    assert not distintas, f"{CABECERA_CIFRAS}, oro: {distintas[:20]}"


@referencia
def test_fallos_fijados_de_la_muestra(cifras):
    distintas = [d for d in cifras[0] if d.startswith("fallos_fijados") or d == "d_corregida"]
    assert not distintas, f"{CABECERA_CIFRAS}, fallos conocidos fijados: {distintas[:20]}"


def foto_de_la_ejecucion(ref):
    """Huella de las 16 tablas con `foto_tabla`, sin `version` ni `sello`, que cambian con
    cada ejecución: lo que se compara son el esquema, las filas y sus hashes."""
    tablas = {}
    for _, _, _, ruta in _todas(ref):
        foto = ct.foto_tabla(ruta, config.COMPARADOR_FILAS_LOTE)
        tablas[sello.relativa(ruta, ref.base)] = {k: v for k, v in foto.items()
                                                  if k not in ("version", "sello")}
    return {"version": ct.VERSION_FOTO, "tablas": tablas, "ficheros": {}}


@referencia
def test_huella_de_la_muestra(exito, huella_nueva, tmp_path_factory):
    foto = foto_de_la_ejecucion(exito)
    texto = json.dumps(foto, ensure_ascii=False, indent=1, sort_keys=True)
    if huella_nueva is not None or not HUELLA.exists():
        # La huella del repositorio no se sobrescribe nunca sola: se escribe fuera.
        destino = huella_nueva or tmp_path_factory.getbasetemp() / f"huella_nueva_{exito.id_ejecucion}.json"
        assert Path(destino).resolve() != HUELLA.resolve()
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8")
        exito.medidas["huella escrita en"] = str(destino)
        pytest.skip(f"huella escrita en {destino}; no se compara con la del repositorio"
                    + ("" if huella_nueva else " (no existe tests/referencia/huella.json)"))
    antes = json.loads(HUELLA.read_text(encoding="utf-8"))
    estados = ct.comparar_fotos(antes, json.loads(texto), config.REFERENCIA_RTOL)
    distintas = {t: e for t, e in estados.items() if e.startswith("difiere")}
    assert not distintas, f"La huella de las cifras de la muestra ha cambiado: {distintas}"
    flotantes = {t: e for t, e in estados.items() if e.startswith("revisar")}
    if flotantes:
        exito.medidas["huella: float dentro de rtol"] = str(flotantes)
