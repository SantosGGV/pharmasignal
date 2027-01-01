"""
Alcance de la prueba de referencia (0.5): qué scripts del lanzador se ejecutan
sobre la muestra y cuáles quedan fuera, con su motivo. Es rápida y no usa Spark.
"""

import importlib.util
import json
import os
import shutil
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
    assert FASES["validacion"]["scripts"] == [str(config.RAIZ_REPO / "src/curacion/controles_trimestre.py"),
                                              str(config.RAIZ_REPO / "src/curacion/validar_curacion.py")]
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

BRONCE_ASCII = ["demo", "drug", "indi", "outc", "reac", "rpsr", "ther"]
BRONCE = BRONCE_ASCII + ["deleted"]  # deleted (1.0): las listas de eliminados de la FDA
PLATA = ["demo_curado", "drug_curado", "reac_curado", "outc_curado", "indi_curado",
         "ther_curado", "rpsr_curado", "demo_geo"]
# 1.1, paso 7: la tabla paralela por principio activo (D1 del dictamen previo de la 1.1).
ORO = ["senales_prr_ror", "senales_principio_activo"]
CAPAS = [("ingesta", config.RUTAS_BRONCE, BRONCE), ("curacion", config.RUTAS_PLATA, PLATA),
         ("analisis", config.RUTAS_ORO, ORO)]
TRIMESTRES_MUESTRA = ["2025q2", "2025q3"]
# Lo que se compara con el esperado (el resto de su contenido son textos y umbrales, que
# comprueba test_referencia.py contra config.toml).
CLAVES_ESPERADO = ("d_corregida", "bronce", "eliminados", "plata", "oro", "fallos_fijados")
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
    """[(capa, fase, tabla, ruta)] de las 18 tablas que tiene que escribir la ejecución."""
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
    def filas_oro(tabla):
        return [{k: (bool(v) if k in ("es_senal", "ror_significativo", "ic_significativo")
                     else v if v is None or isinstance(v, str) else float(v))
                 for k, v in f.items()}
                for f in DeltaTable(str(_tabla(ref, config.RUTAS_ORO, tabla))).to_pyarrow_table().to_pylist()]

    def resumen_oro(filas):
        return {"n": n, "combinaciones": len(filas),
                "senales": sum(f["es_senal"] for f in filas),
                "ror_significativas": sum(f["ror_significativo"] for f in filas),
                "senal_y_ror": sum(f["es_senal"] and f["ror_significativo"] for f in filas),
                # 1.4: señales según criterio BCPNN y su cruce con el PRR (mismo resumen que el esperado).
                **ind.resumen_bcpnn(filas),
                "filas": filas}

    filas = filas_oro("senales_prr_ror")
    filas_pa = filas_oro("senales_principio_activo")
    desvio = {round(f["d"] - (n - (f["a"] - 0.5) - (f["b"] - 0.5) - (f["c"] - 0.5)), 6) for f in filas}
    d_corregida = {frozenset({0.5}): True, frozenset({-1.0}): False}.get(frozenset(desvio))
    deleted = bronce["deleted"]
    lineas = list(zip(deleted["caseid"], deleted["trimestre_lista"]))  # caseid nulo: línea no válida
    # Las líneas vacías que se descartan no llegan a la tabla: su cifra es la del esperado.
    vacias = json.loads(ESPERADO.read_text(encoding="utf-8"))["eliminados"]["lineas_descartadas_vacias"]
    return {
        "d_corregida": d_corregida,
        "bronce": {**{t: {"filas": len(bronce[t]), "por_trimestre": ind._dist(bronce[t]["trimestre"])}
                      for t in BRONCE_ASCII},
                   "deleted": {"filas": len(deleted),
                               "por_trimestre_lista": ind._dist(deleted["trimestre_lista"])}},
        "eliminados": ind._resumen_eliminados(lineas, vacias, bronce["demo"], plata["demo_curado"]),
        "plata": ind._resumen_plata(plata),
        # N de las dos tablas: la de plata (en las tablas, a + b + c + d − 0,5; H4 la mide
        # medir_normalizacion.py). Una N distinta en la tabla por principio activo mueve su d.
        "oro": {"senales_prr_ror": resumen_oro(filas),
                "senales_principio_activo": resumen_oro(filas_pa)},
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
def test_cifras_de_eliminados_de_la_muestra(cifras):
    distintas = [d for d in cifras[0] if d.startswith("eliminados")]
    assert not distintas, f"{CABECERA_CIFRAS}, eliminados: {distintas[:20]}"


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
    """Huella de las 18 tablas con `foto_tabla`, sin `version` ni `sello`, que cambian con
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


# --- Mutaciones reales (0.5, paso 9) --------------------------------------------------
# Cada mutación se aplica a una copia temporal del código (nunca al árbol de trabajo), se
# lanza el pipeline entero sobre la muestra con el lanzador y su candado y se comprueba que
# la referencia lo nota: al menos una cifra del esperado o de la huella tiene que cambiar.
# Una que no cambie nada es la puerta P5 (disparador T2): no se arregla aquí, se avisa.
# Cada una cuesta una ejecución completa (unos 5 min y unos 5 GB), por eso solo corren con
# --referencia-mutaciones.

referencia_mutaciones = pytest.mark.referencia_mutaciones

# Lo que se copia del repositorio: el código que ejecuta el lanzador y la configuración.
COPIA_CODIGO = ("src", "config.toml")
# Código del árbol de trabajo que no puede cambiar (precondición de la tarea).
ARBOL_PIPELINE = ("src/ingesta", "src/curacion", "src/analisis", "src/lanzador.py")
# Rama en la que se exige que ese código sea igual que en main.
RAMA_PRECONDICION = "fase0/0.5-"
# Resolución declarada del LEEME (± 0,5 % de cada umbral): 2,01 y 1,99 con prr_min = 2,0.
RESOLUCION = 0.005
PRR_MIN_MAS = round(config.SENAL_PRR_MIN * (1 + RESOLUCION), 2)
PRR_MIN_MENOS = round(config.SENAL_PRR_MIN * (1 - RESOLUCION), 2)


def _par_mut(letra):
    return f"farmaco {letra} | reaccion {letra}"


# nombre: (fichero de la copia, texto exacto antes, texto después, rutas de cifras que tienen
# que estar entre las que cambian: cada una es el inicio de una ruta de diferencias).
MUTACIONES_REALES = {
    # Umbral de PRR de 2,0 a 2,01 (condición 9 del dictamen previo): LAMBDA (PRR 2,0021)
    # deja de ser señal según el criterio PRR.
    "prr_min_mas": (
        "config.toml",
        f"prr_min = {config.SENAL_PRR_MIN}",
        f"prr_min = {PRR_MIN_MAS}",
        [f"oro.senales_prr_ror.filas.{_par_mut('lambda')}.es_senal"],
    ),
    # Umbral de PRR de 2,0 a 1,99: MU (PRR 1,9977) pasa a ser señal según el criterio PRR.
    "prr_min": (
        "config.toml",
        f"prr_min = {config.SENAL_PRR_MIN}",
        f"prr_min = {PRR_MIN_MENOS}",
        [f"oro.senales_prr_ror.filas.{_par_mut('mu')}.es_senal"],
    ),
    # Se quita el paso de los paréntesis cerrados de la normalización de drugname: «(50 MG)»
    # deja de descartarse y ALFA se parte en variantes. Además N pasa de 1030 a 1032, y eso
    # mueve por sí solo MU y XI (es_senal) y PI (ror_significativo): no son efecto de ALFA.
    "parentesis": (
        "src/curacion/curar_drug.py",
        "regexp_replace(col(\"drugname\"), r'\\s*\\(.*?\\)', '')",
        'col("drugname")',
        [f"oro.senales_prr_ror.filas.{_par_mut('alfa')}"],
    ),
    # d pasa de «d real - 1» (fallo conocido) a «d real + 0,5»: N - a - b - c con +0,5 ya
    # puesto en a, b y c, más 2 en lugar de más 0,5.
    "d_corregida": (
        "src/analisis/desproporcion.py",
        'lit(float(N)) - col("a") - col("b") - col("c") + lit(0.5)',
        'lit(float(N)) - col("a") - col("b") - col("c") + lit(2.0)',
        [f"oro.senales_prr_ror.filas.{_par_mut('mu')}", f"oro.senales_prr_ror.filas.{_par_mut('pi')}",
         "d_corregida"],
    ),
    # 1.4: δ exacta (ADR 0103) cambiada por la ecuación 13 de Norén et al. (2013),
    # δ₁₃ = 3,3·(O + ½)^−½ + 2·(O + ½)^−3/2, como `ic025_ecuacion_13` del modelo en pandas.
    # I0+ (ALEPH) deja de ser señal según criterio BCPNN: δ₁₃(6) − δ(6) = 0,0391 > 0,0093.
    "ic025_aproximado": (
        "src/analisis/desproporcion.py",
        "return math.log2(forma / cuantil_gamma(forma, NIVEL_IC025))",
        "return 3.3 * forma ** -0.5 + 2 * forma ** -1.5",
        [f"oro.senales_prr_ror.filas.{_par_mut('aleph')}.ic_significativo"],
    ),
    # 1.4: O y E con las casillas corregidas (+0,5 en a, b y c) en vez de las reales (D4),
    # como `ic_celdas_corregidas` del modelo: O = a + ½ y E = (a + b + 1)(a + c + 1) / N.
    # I0− (GIMEL) pasa a ser señal según criterio BCPNN.
    "ic_celdas_corregidas": (
        "src/analisis/desproporcion.py",
        '    o = col("a").cast("double")\n'
        '    e = col("n_farmaco").cast("double") * col("n_reaccion").cast("double") / lit(float(N))\n',
        '    o = col("a").cast("double") + lit(0.5)\n'
        '    e = (col("n_farmaco").cast("double") + lit(1.0)) * (col("n_reaccion").cast("double")'
        ' + lit(1.0)) / lit(float(N))\n',
        [f"oro.senales_prr_ror.filas.{_par_mut('gimel')}.ic_significativo"],
    ),
}


def _hashes_arbol(raiz):
    """{ruta relativa: sha256} de config.toml y de todos los ficheros de src/, sin cachés."""
    import hashlib
    raiz = Path(raiz)
    ficheros = [raiz / "config.toml"] + [p for p in sorted((raiz / "src").rglob("*"))
                                         if p.is_file() and "__pycache__" not in p.parts]
    return {p.relative_to(raiz).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in ficheros}


def copiar_codigo(destino):
    """Copia el código y la configuración del repositorio a `destino` (carpeta nueva)."""
    destino = Path(destino)
    shutil.copytree(RAIZ / "src", destino / "src", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(RAIZ / "config.toml", destino / "config.toml")
    return destino


def aplicar_mutacion(copia, fichero, antes, despues):
    """Cambia `antes` por `despues` en un fichero de la copia; exige que `antes` esté una vez."""
    ruta = Path(copia) / fichero
    texto = ruta.read_text(encoding="utf-8")
    assert antes != despues, f"{fichero}: la mutación no cambia nada"
    assert texto.count(antes) == 1, (
        f"{fichero}: el texto a mutar aparece {texto.count(antes)} veces y tendría que ser 1; "
        "la mutación ya no corresponde al código")
    ruta.write_text(texto.replace(antes, despues), encoding="utf-8")


@pytest.mark.parametrize("nombre", list(MUTACIONES_REALES))
def test_cada_mutacion_se_aplica_solo_a_la_copia(nombre, tmp_path):
    """Sin Spark: el texto a mutar está una vez en el código, la copia cambia solo en ese
    fichero y el árbol de trabajo queda igual."""
    antes_arbol = _hashes_arbol(RAIZ)
    fichero, antes, despues, _ = MUTACIONES_REALES[nombre]
    copia = copiar_codigo(tmp_path / "repo")
    assert _hashes_arbol(copia) == antes_arbol
    aplicar_mutacion(copia, fichero, antes, despues)
    distintos = [f for f, h in _hashes_arbol(copia).items() if h != antes_arbol[f]]
    assert distintos == [fichero]
    assert _hashes_arbol(RAIZ) == antes_arbol
    assert not (tmp_path / "repo" / ".git").exists()


@pytest.fixture(scope="module")
def arbol_antes():
    """Fotografía del árbol de trabajo antes de la primera mutación."""
    return _hashes_arbol(RAIZ)


@pytest.fixture(scope="module", params=list(MUTACIONES_REALES))
def mutada(request, arbol_antes, lanzar_referencia, tmp_path_factory):
    """(nombre, ejecución) del pipeline real sobre la muestra con una mutación en la copia."""
    nombre = request.param
    fichero, antes, despues, _ = MUTACIONES_REALES[nombre]
    copia = copiar_codigo(tmp_path_factory.mktemp(f"codigo_{nombre}") / "repo")
    aplicar_mutacion(copia, fichero, antes, despues)
    assert _hashes_arbol(copia) != arbol_antes, "la copia mutada es igual que el árbol de trabajo"
    return nombre, lanzar_referencia(nombre, copia)


def _bajo_ruta(diferencia, ruta):
    """La diferencia es la ruta misma o un campo suyo («ruta.campo» o «ruta[i]»): así
    «… alfa» no casa con un par futuro «… alfa2»."""
    return diferencia == ruta or diferencia.startswith((ruta + ".", ruta + "["))


def _cambios_de_la_muestra(ref):
    """(diferencias con el esperado, tablas de la huella que difieren) de una ejecución."""
    ind = _cargar_oraculo()
    esperado = ind.proyectar({k: json.loads(ESPERADO.read_text(encoding="utf-8"))[k] for k in CLAVES_ESPERADO})
    obtenido = ind.proyectar(cifras_obtenidas(ref))
    diferencias = ind.diferencias(obtenido, esperado, config.REFERENCIA_RTOL)
    estados = ct.comparar_fotos(json.loads(HUELLA.read_text(encoding="utf-8")),
                                foto_de_la_ejecucion(ref), config.REFERENCIA_RTOL)
    return diferencias, sorted(t for t, e in estados.items() if e.startswith("difiere"))


@referencia_mutaciones
def test_la_referencia_detecta_la_mutacion(mutada, arbol_antes):
    nombre, ref = mutada
    assert _hashes_arbol(RAIZ) == arbol_antes, "el árbol de trabajo ha cambiado durante la mutación"
    assert ref.rc == 0, (
        f"Mutación «{nombre}»: el lanzador terminó con código {ref.rc} y no hay cifras de la "
        "muestra que comparar. Cola de la salida y del log:\n" + ref.cola())
    assert ref.real_antes == ref.real_despues, (
        f"Mutación «{nombre}»: la base real de datos ha cambiado; "
        f"antes {ref.real_antes}, después {ref.real_despues}")
    diferencias, tablas = _cambios_de_la_muestra(ref)
    ref.medidas["cifras del esperado que cambian"] = len(diferencias)
    ref.medidas["tablas de la huella que cambian"] = len(tablas)
    ref.medidas["primeras cifras que cambian"] = diferencias[:8]
    (ref.base / "mutacion.json").write_text(json.dumps(
        {"mutacion": nombre, "diferencias": diferencias, "huella": tablas},
        ensure_ascii=False, indent=1), encoding="utf-8")
    assert diferencias or tablas, (
        f"Mutación «{nombre}» SIN DETECTAR: ninguna cifra de la muestra, del esperado ni de la "
        "huella, ha cambiado (disparador T2 de P5: se avisa, no se arregla aquí)")
    esperadas = MUTACIONES_REALES[nombre][3]
    faltan = [r for r in esperadas if not any(_bajo_ruta(d, r) for d in diferencias)]
    assert not faltan, (
        f"Mutación «{nombre}»: se detecta, pero no se mueven las cifras previstas {faltan}; "
        f"cifras de la muestra que sí cambian: {diferencias[:20]}")


@referencia_mutaciones
def test_el_arbol_de_trabajo_sigue_igual(arbol_antes):
    """Las mutaciones solo tocan la copia: ni un fichero de src/ ni config.toml han cambiado."""
    assert _hashes_arbol(RAIZ) == arbol_antes, "el árbol de trabajo ha cambiado durante las mutaciones"


@referencia_mutaciones
def test_el_codigo_del_pipeline_sigue_igual_que_en_main():
    """`git diff main -- src/ingesta src/curacion src/analisis src/lanzador.py` vacío.
    Es una precondición de la 0.5 (la prueba se escribió sin tocar el pipeline): en las
    ramas de otras tareas el código cambia de forma legítima, así que solo se exige aquí."""
    import subprocess  # nosec B404
    git = shutil.which("git")
    assert git is not None, "git no está en el PATH"
    rama = subprocess.run([git, "-C", str(RAIZ), "rev-parse", "--abbrev-ref", "HEAD"],  # nosec B603
                          capture_output=True, text=True, timeout=60).stdout.strip()
    if not rama.startswith(RAMA_PRECONDICION):
        pytest.skip(f"precondición solo de las ramas {RAMA_PRECONDICION}* (rama actual: {rama})")
    base = subprocess.run([git, "-C", str(RAIZ), "rev-parse", "--verify", "--quiet", "main"],  # nosec B603
                          capture_output=True, text=True, timeout=60)
    if base.returncode != 0:
        pytest.skip("no hay rama main con la que comparar el código del pipeline")
    r = subprocess.run([git, "-C", str(RAIZ), "diff", "--name-only", "main", "--", *ARBOL_PIPELINE],  # nosec B603
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr.strip()[-300:]
    assert r.stdout.strip() == "", f"El código del pipeline difiere de main: {r.stdout.split()}"
