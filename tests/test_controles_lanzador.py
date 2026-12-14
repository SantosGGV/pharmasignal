"""
Pruebas de los controles por trimestre dentro del lanzador (0.6, paso 5), sin Spark.

Cada prueba trabaja en una copia temporal del código (src/ y config.toml), con una
base y un candado propios y datos sintéticos: ni data/raw ni las tablas reales se
tocan. La fase validacion de la copia lleva los controles y un script centinela que
solo deja una marca si llega a ejecutarse.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pyarrow as pa
import pytest
from deltalake import write_deltalake

from src import config, lanzador, sello
from src.curacion import controles_trimestre as ct

RAIZ = Path(__file__).resolve().parents[1]
CABECERAS = config.CONTROLES_CABECERAS
TABLAS = list(CABECERAS)
TRIMESTRES = ["2024q2", "2024q3", "2024q4", "2025q1", "2025q2"]
ULTIMO = TRIMESTRES[-1]
PAISES_BASE = ["US"] * 300 + ["ES"] * 150 + ["DE"] * 120
PAISES_RECODIFICADOS = ["US"] * 300 + ["EU"] * 150 + ["DE"] * 120  # en el último trimestre


def _filas(tabla, t, paises):
    """Una fila por notificación (570), con los campos de la cabecera de config."""
    campos = CABECERAS[tabla].split("$")
    filas = []
    for i, pais in enumerate(paises):
        pid = f"{t[:4]}{t[5]}{i:05d}"
        fila = {c: "x" for c in campos}
        fila.update(primaryid=pid, caseid=pid)
        if tabla == "demo":
            fila.update(age_cod="YR", reporter_country=pais)
        if tabla == "drug":
            fila.update(role_cod="PS")
        filas.append(fila)
    return filas


def _crear_mundo(raiz):
    """Raw, sumas, bronce y plata coherentes entre sí; el último trimestre, con la recodificación."""
    for t in TRIMESTRES:
        paises = PAISES_RECODIFICADOS if t == ULTIMO else PAISES_BASE
        ascii_dir = raiz / "data" / "raw" / f"faers_ascii_{t}" / "ASCII"
        ascii_dir.mkdir(parents=True)
        yy = f"{t[2:4]}Q{t[5]}"
        for tabla in TABLAS:
            filas = _filas(tabla, t, paises)
            campos = CABECERAS[tabla].split("$")
            lineas = [CABECERAS[tabla]] + ["$".join(f[c] for c in campos) for f in filas]
            (ascii_dir / f"{tabla.upper()}{yy}.txt").write_text("\n".join(lineas) + "\n", encoding="utf-8")
        # La lista de eliminados del trimestre (1.0): un id sin DEMO.
        borrados = ascii_dir.parent / "Deleted"
        borrados.mkdir()
        (borrados / f"DELETE{yy}.txt").write_text("1234567\n", encoding="utf-8")
    for tabla in TABLAS:
        todas = [dict(f, trimestre=t) for t in TRIMESTRES
                 for f in _filas(tabla, t, PAISES_RECODIFICADOS if t == ULTIMO else PAISES_BASE)]
        write_deltalake(str(raiz / "data" / "bronce" / tabla), pa.Table.from_pylist(todas))
        if tabla == "demo":
            write_deltalake(str(raiz / "data" / "plata" / "demo_curado"), pa.Table.from_pylist(todas))
    eliminados = [{"caseid": "1234567", "id_original": "1234567", "trimestre_lista": t,
                   "fichero": f"faers_ascii_{t}/Deleted/DELETE{t[2:4]}Q{t[5]}.txt", "linea": 1,
                   "formato": "delete", "valido": True} for t in TRIMESTRES]
    write_deltalake(str(raiz / "data" / "bronce" / "deleted"), pa.Table.from_pylist(eliminados))
    sumas = []
    raw = raiz / "data" / "raw"
    for f in sorted(raw.rglob("*.txt")):
        sumas.append(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.relative_to(raw).as_posix()}")
    (raiz / "data" / "integridad_faers.sha256").write_text("\n".join(sumas) + "\n", encoding="utf-8")


ACEPTADOS = '''
[[controles.aceptados]]
control = "codigo_cambio"
tabla = "demo"
columna = "reporter_country"
codigo = "{codigo}"
trimestres = ["{trimestre}"]
sentido = "{sentido}"
clase = "A"
motivo = "recodificación sintética de la prueba"
evidencia = "datos sintéticos de tests/test_controles_lanzador.py"
referencia = "docs/criterio.md"
'''


@pytest.fixture(scope="module")
def plantilla(tmp_path_factory):
    """El código y los datos sintéticos, listos para copiar a cada prueba."""
    raiz = tmp_path_factory.mktemp("plantilla")
    shutil.copytree(RAIZ / "src", raiz / "src", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (raiz / "src" / "curacion" / "centinela.py").write_text(
        "from pathlib import Path\n"
        "Path(__file__).resolve().parents[2].joinpath('marca_centinela').write_text('corrió')\n"
        "print('el centinela corrió')\n", encoding="utf-8")
    _crear_mundo(raiz)
    return raiz


@pytest.fixture
def copia(plantilla, tmp_path):
    """Una copia de la plantilla con el config.toml ajustado: candado y espacio propios y la fase
    validacion con los controles y el centinela (no con validar_curacion.py, que usa Spark)."""
    raiz = tmp_path / "repo"
    shutil.copytree(plantilla, raiz)
    texto = (RAIZ / "config.toml").read_text(encoding="utf-8")
    cambios = [
        ('candado = "~/.cache/pharmasignal/pipeline.lock"', f'candado = "{tmp_path / "cache" / "pipeline.lock"}"'),
        ("espacio_min_gb = 25", "espacio_min_gb = 0"),
        ('discos_extra = ["/mnt/c"]', "discos_extra = []"),
        ('scripts = ["src/curacion/controles_trimestre.py", "src/curacion/validar_curacion.py"]',
         'scripts = ["src/curacion/controles_trimestre.py", "src/curacion/centinela.py"]'),
    ]
    for antes, despues in cambios:
        assert texto.count(antes) == 1, antes
        texto = texto.replace(antes, despues)
    # Sin las aceptaciones reales de la 0.6: cada prueba añade las suyas con _aceptar().
    entradas = list(re.finditer(r"^\[\[controles\.aceptados\]\]$", texto, re.MULTILINE))
    assert len(entradas) == 27
    texto = texto[:entradas[0].start()]
    (raiz / "config.toml").write_text(texto, encoding="utf-8")
    return raiz


def _aceptar(raiz, *pares):
    """Añade aceptaciones (código, sentido) del último trimestre al config.toml de la copia."""
    ruta = raiz / "config.toml"
    texto = ruta.read_text(encoding="utf-8")
    for codigo, sentido in pares:
        texto += ACEPTADOS.format(codigo=codigo, trimestre=ULTIMO, sentido=sentido)
    ruta.write_text(texto, encoding="utf-8")


def _entorno(raiz):
    e = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != sello.VAR_EJECUCION}
    e["PHARMASIGNAL_BASE"] = str(raiz)
    return e


def _lanzar(raiz):
    return subprocess.run([sys.executable, str(raiz / "src" / "lanzador.py"), "--solo", "validacion"],
                          capture_output=True, text=True, env=_entorno(raiz), cwd=raiz, timeout=300)


def _directo(raiz, *args):
    return subprocess.run([sys.executable, str(raiz / "src" / "curacion" / "controles_trimestre.py"), *args],
                          capture_output=True, text=True, env=_entorno(raiz), cwd=raiz, timeout=300)


def _jsons(raiz):
    return sorted((raiz / "outputs" / "controles").glob("controles_*.json"))


# --- Dentro del lanzador ---------------------------------------------------------------------------

def test_con_la_recodificacion_sin_aceptar_sale_con_65_y_el_centinela_no_corre(copia):
    r = _lanzar(copia)
    assert r.returncode == 65, r.stdout + r.stderr
    assert not (copia / "marca_centinela").exists()
    assert "codigo_cambio" in r.stdout and "cambio en el número de notificaciones" in r.stdout
    assert "código 65" in r.stderr
    assert len(_jsons(copia)) == 1


def test_con_la_recodificacion_aceptada_sale_con_0_y_corre_el_centinela(copia):
    _aceptar(copia, ("ES", "cae"), ("EU", "sube"))
    r = _lanzar(copia)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (copia / "marca_centinela").read_text() == "corrió"
    assert "Resultado: el pipeline sigue." in r.stdout


def test_sin_aceptados_con_los_fallos_aceptados_sale_con_65(copia):
    """F5: con --sin-aceptados, la salida no es 0 aunque los fallos estén aceptados."""
    _aceptar(copia, ("ES", "cae"), ("EU", "sube"))
    r = _directo(copia, "--sin-aceptados")
    assert r.returncode == 65, r.stdout + r.stderr
    nombres = [p.name for p in _jsons(copia)]
    assert len(nombres) == 1 and nombres[0].startswith("controles_manual-") and nombres[0].endswith("_sin-aceptados.json")
    datos = json.loads(_jsons(copia)[0].read_text(encoding="utf-8"))
    assert datos["sin_aceptados"] is True
    assert [h["estado"] for h in datos["hallazgos"]] == ["abierto", "abierto"]


def test_sin_la_opcion_y_con_los_fallos_aceptados_sale_con_0(copia):
    _aceptar(copia, ("ES", "cae"), ("EU", "sube"))
    r = _directo(copia)
    assert r.returncode == 0, r.stdout + r.stderr
    assert re.fullmatch(r"controles_manual-\d{8}-01\.json", _jsons(copia)[0].name)


def test_una_aceptacion_de_sentido_contrario_no_suprime_el_fallo(copia):
    _aceptar(copia, ("ES", "sube"), ("EU", "cae"))
    r = _directo(copia)
    assert r.returncode == 65
    datos = json.loads(_jsons(copia)[0].read_text(encoding="utf-8"))
    assert sum(h["control"] == "aceptacion_sin_uso" for h in datos["hallazgos"]) == 2


def test_con_el_candado_ocupado_sale_con_75(copia, tmp_path):
    fd, quien = lanzador.coger_candado(str(tmp_path / "cache" / "pipeline.lock"))
    assert fd is not None, quien
    try:
        r = _directo(copia)
    finally:
        os.close(fd)
    assert r.returncode == 75, r.stdout + r.stderr
    assert "esperan a que termine" in r.stderr
    assert _jsons(copia) == []


def test_el_json_tiene_todas_las_evaluaciones_las_versiones_y_ninguna_ruta_absoluta(copia, tmp_path):
    _aceptar(copia, ("ES", "cae"), ("EU", "sube"))
    r = _lanzar(copia)
    assert r.returncode == 0, r.stdout + r.stderr
    ident = re.search(r"^Ejecución (\d{8}-[0-9a-f]{8})", r.stdout, re.MULTILINE).group(1)
    ruta = copia / "outputs" / "controles" / f"controles_{ident}.json"
    assert ruta.is_file() and _jsons(copia) == [ruta]
    texto = ruta.read_text(encoding="utf-8")
    datos = json.loads(texto)

    # Sin rutas absolutas ni nada de la carpeta temporal.
    for absoluta in (str(tmp_path), str(copia), str(RAIZ), "/tmp/", "/home/", "/mnt/"):
        assert absoluta not in texto, absoluta

    assert datos["ejecucion"] == ident and datos["origen"] == "lanzador"
    assert datos["codigo_salida"] == 0 and datos["sin_aceptados"] is False
    assert {"commit", "sucio", "fecha", "controles", "sha256_sumas", "pico_memoria_gb"} <= set(datos)
    assert datos["sha256_sumas"] == hashlib.sha256((copia / "data" / "integridad_faers.sha256").read_bytes()).hexdigest()
    assert datos["controles"]["cabeceras"] == CABECERAS
    assert len(datos["controles"]["aceptados"]) == 2

    # Versiones Delta: las mismas antes y después (solo lectura).
    assert set(datos["versiones_delta"]) == {f"bronce/{t}" for t in TABLAS} | {"bronce/deleted", "plata/demo_curado"}
    assert all(v["antes"] == v["despues"] for v in datos["versiones_delta"].values())

    # Todas las evaluaciones, no solo los hallazgos.
    por_control = {}
    for e in datos["evaluaciones"]:
        por_control.setdefault(e["control"], []).append(e)
    assert {"codigo_cambio", "filas_cambio", "nulos_cambio"} <= set(por_control)
    assert len(por_control["filas_cambio"]) == len(TABLAS)  # un trimestre evaluable por tabla
    es = [e for e in por_control["codigo_cambio"] if e["codigo"] == "ES"][0]
    assert (es["n"], es["m"], es["resultado"], es["trimestre"]) == (0, 150, "fallo", ULTIMO)
    assert [a["trimestre"] for a in es["anteriores"]] == TRIMESTRES[:4]
    assert datos["sin_historial"] and {"control", "tabla", "trimestre"} <= set(datos["sin_historial"][0])
    assert datos["resumen_codigos"]

    # Raw: una entrada por fichero, con sus líneas y su sha256.
    ficheros = datos["raw"]["ficheros"]
    assert len(ficheros) == len(TABLAS) * len(TRIMESTRES)
    f0 = ficheros[0]
    assert {"tabla", "trimestre", "ruta", "sha256", "lineas_fisicas", "lineas_blanco", "cr_sueltos",
            "filas_esperadas"} <= set(f0)
    assert not os.path.isabs(f0["ruta"]) and f0["lineas_fisicas"] == 571 and f0["filas_esperadas"] == 570

    # Contadores por control y hallazgos con su estado.
    c = datos["contadores"]["codigo_cambio"]
    assert set(c) == set(ct.CLAVES_CONTADOR) and c["aceptados"] == 2 and c["hallazgos"] == 2
    assert [(h["codigo"], h["estado"], h["clase"]) for h in datos["hallazgos"]] == [
        ("ES", "aceptado", "A"), ("EU", "aceptado", "A")]


def test_la_ejecucion_no_cambia_ningun_fichero_de_datos(copia):
    def huella():
        return {p: hashlib.sha256(p.read_bytes()).hexdigest()
                for carpeta in ("raw", "bronce", "plata") for p in (copia / "data" / carpeta).rglob("*") if p.is_file()}

    antes = huella()
    _lanzar(copia)
    assert huella() == antes


# --- Códigos 2 y 3 sin lanzador, en el propio proceso --------------------------------------------------

def _rutas_vacias(tmp_path):
    rutas = {n: tmp_path / n for n in ("raw", "bronce", "plata")}
    for p in rutas.values():
        p.mkdir()
    sumas = tmp_path / "sumas.sha256"
    sumas.write_text("")
    return {**rutas, "sumas": sumas, "controles": tmp_path / "controles"}


def test_falta_una_entrada_sale_con_2(tmp_path, capsys):
    rutas = _rutas_vacias(tmp_path)
    shutil.rmtree(rutas["bronce"])
    assert ct.main([], candado=str(tmp_path / "c" / "l.lock"), rutas=rutas) == 2
    captura = capsys.readouterr()
    assert "falta la entrada" in captura.err and "bronce" in captura.err
    assert captura.out == "" and not rutas["controles"].exists()


def test_falta_el_fichero_de_sumas_sale_con_2(tmp_path):
    rutas = _rutas_vacias(tmp_path)
    rutas["sumas"].unlink()
    assert ct.main([], candado=str(tmp_path / "c" / "l.lock"), rutas=rutas) == 2


def _con_tope_de_memoria(monkeypatch):
    monkeypatch.setattr(ct, "controlar_raw", lambda *a, **k: {
        "hallazgos": [], "ficheros": [], "trimestres": [], "sumas": {"entradas": 0, "comprobadas": 0}})

    def tope(*a, **k):
        raise ct.TopeMemoriaSuperado("el pico de memoria supera 6 GB")

    monkeypatch.setattr(ct, "controlar_delta", tope)


def test_tope_de_memoria_sale_con_3_y_no_imprime_ni_escribe_nada(tmp_path, monkeypatch, capsys):
    rutas = _rutas_vacias(tmp_path)
    _con_tope_de_memoria(monkeypatch)
    assert ct.main([], candado=str(tmp_path / "c" / "l.lock"), rutas=rutas) == 3
    captura = capsys.readouterr()
    assert captura.out == ""  # una ejecución que aborta no imprime métricas
    assert "memoria" in captura.err
    assert not rutas["controles"].exists()


def test_bajo_el_lanzador_no_se_coge_el_candado(tmp_path, monkeypatch):
    rutas = _rutas_vacias(tmp_path)
    _con_tope_de_memoria(monkeypatch)
    candado = str(tmp_path / "c" / "l.lock")
    fd, _ = lanzador.coger_candado(candado)
    try:
        # Con un id de ejecución válido en el entorno, el candado lo tiene el lanzador: no se pide.
        entorno = {sello.VAR_EJECUCION: "20261207-0123abcd"}
        assert ct.main([], candado=candado, rutas=rutas, entorno=entorno) == 3
        # Sin id, el candado ocupado da 75.
        assert ct.main([], candado=candado, rutas=rutas, entorno={}) == lanzador.SALIDA_OCUPADO
        # Con un id mal formado, se trata como si no hubiera lanzador.
        assert ct.main([], candado=candado, rutas=rutas, entorno={sello.VAR_EJECUCION: "hola"}) == 75
    finally:
        os.close(fd)


def test_el_json_no_se_pisa(tmp_path):
    ct.escribir_json(tmp_path, "controles_x.json", {"a": 1})
    with pytest.raises(FileExistsError):
        ct.escribir_json(tmp_path, "controles_x.json", {"a": 2})
    assert json.loads((tmp_path / "controles_x.json").read_text())["a"] == 1


def test_nombre_del_json():
    assert ct.nombre_json("20261207-0123abcd", False) == "controles_20261207-0123abcd.json"
    assert ct.nombre_json("20261207-0123abcd", True) == "controles_20261207-0123abcd_sin-aceptados.json"
    from datetime import date
    assert ct.nombre_json(None, False, date(2026, 12, 7), 3) == "controles_manual-20261207-03.json"
    assert ct.nombre_json(None, True, date(2026, 12, 7)) == "controles_manual-20261207-01_sin-aceptados.json"


def test_la_configuracion_lleva_los_controles_en_validacion_y_fuera_de_la_referencia():
    validacion = next(f for f in config.LANZADOR_FASES if f["nombre"] == "validacion")
    nombres = [Path(s).name for s in validacion["scripts"]]
    assert nombres == ["controles_trimestre.py", "validar_curacion.py"]
    fuera = {Path(f["script"]).name: f["motivo"] for f in config.REFERENCIA_FUERA}
    assert fuera["controles_trimestre.py"].startswith("no escribe tablas: lee raw, bronce y plata")
    assert "código 65" in fuera["controles_trimestre.py"]


# --- Contadores (clase C encontrada en la primera ejecución real) --------------------------------------

def _rutas(raiz):
    return {"raw": raiz / "data" / "raw", "sumas": raiz / "data" / "integridad_faers.sha256",
            "bronce": raiz / "data" / "bronce", "plata": raiz / "data" / "plata",
            "controles": raiz / "outputs" / "controles"}


def _estropear(raiz):
    """Una salida completa sintética con hallazgos de casi todos los controles de raw y de datos."""
    raw = raiz / "data" / "raw"
    shutil.rmtree(raw / "faers_ascii_2024q4")                       # trimestre_falta, suma_sin_fichero
    (raw / "faers_ascii_2025Q3").mkdir()                             # carpeta_mal_formada
    (raw / "otra_carpeta").mkdir()                                   # carpeta_desconocida
    ascii_dir = raw / "faers_ascii_2025q1" / "ASCII"
    (ascii_dir / "OUTC25Q1.txt").unlink()                            # tabla_falta (y suma_sin_fichero)
    (ascii_dir / "REAC25Q1_otra.txt").write_text("x\n")             # tabla_repetida, fichero_sin_suma
    (ascii_dir / "DEMO25Q2.txt").write_bytes(b"\xef\xbb\xbf" + (ascii_dir / "DEMO25Q1.txt").read_bytes())  # cabecera, suma
    with open(raiz / "data" / "integridad_faers.sha256", "a", encoding="utf-8") as f:
        f.write("sin formato\n")                                     # suma_mal_formada


def test_en_todos_los_controles_evaluados_es_pasan_mas_bajo_suelo_mas_hallazgos(copia):
    _estropear(copia)
    aceptados = [
        {"control": "codigo_cambio", "tabla": "demo", "columna": "reporter_country", "codigo": "ES",
         "trimestres": [ULTIMO, "2026q1"], "sentido": "cae", "clase": "A", "motivo": "m", "evidencia": "e",
         "referencia": "r"},
    ]
    r = ct.ejecutar_controles(_rutas(copia), aceptados, False)
    contadores = r["contadores"]
    controles_con_hallazgos = {h.control for h in r["hallazgos"]}
    # La salida sintética tiene hallazgos de raw, de bronce y plata y de aceptaciones.
    assert {"trimestre_falta", "carpeta_mal_formada", "carpeta_desconocida", "tabla_falta", "tabla_repetida",
            "cabecera", "suma_mal_formada", "suma_sin_fichero", "fichero_sin_suma", "filas_raw_bronce",
            "codigo_cambio", "aceptacion_sin_uso"} <= controles_con_hallazgos
    for control, d in contadores.items():
        # sin_historial no cuenta: son trimestres que no se pueden evaluar, no evaluaciones.
        assert d["evaluados"] == d["pasan"] + d["bajo_suelo"] + d["hallazgos"], (control, d)
        assert d["aceptados"] <= d["hallazgos"], control
        assert all(v >= 0 for v in d.values()), (control, d)
    # Los controles que se medían antes con un contador roto.
    assert contadores["suma_sin_fichero"]["hallazgos"] > 0
    assert contadores["suma_sin_fichero"]["pasan"] > 0
    assert contadores["aceptacion_sin_uso"] == {"evaluados": 2, "pasan": 1, "sin_historial": 0,
                                                "bajo_suelo": 0, "hallazgos": 1, "aceptados": 0}


def test_suma_sin_fichero_cuenta_lo_que_pasa(copia):
    r = ct.ejecutar_controles(_rutas(copia), [], True)
    d = r["contadores"]["suma_sin_fichero"]
    assert d["evaluados"] == (len(TABLAS) + 1) * len(TRIMESTRES)  # una entrada por .txt (las 7 tablas y la lista de eliminados)
    assert (d["pasan"], d["hallazgos"]) == (d["evaluados"], 0)


def test_sin_aceptados_no_evalua_aceptaciones(copia):
    aceptados = [{"control": "codigo_cambio", "tabla": "demo", "columna": "reporter_country", "codigo": "ES",
                  "trimestres": [ULTIMO], "sentido": "cae", "clase": "A", "motivo": "m", "evidencia": "e",
                  "referencia": "r"}]
    r = ct.ejecutar_controles(_rutas(copia), aceptados, True)
    assert r["contadores"]["aceptacion_sin_uso"]["evaluados"] == 0
    assert r["contadores"]["codigo_cambio"]["aceptados"] == 0


def test_sin_lanzador_el_nombre_lleva_un_contador_y_nunca_pisa_nada(copia):
    _aceptar(copia, ("ES", "cae"), ("EU", "sube"))
    assert _directo(copia).returncode == 0
    primero = _jsons(copia)[0]
    contenido = primero.read_bytes()
    assert re.fullmatch(r"controles_manual-\d{8}-01\.json", primero.name)
    assert _directo(copia).returncode == 0
    assert _directo(copia, "--sin-aceptados").returncode == 65
    nombres = [p.name for p in _jsons(copia)]
    assert len(nombres) == 3
    assert [re.fullmatch(r"controles_manual-\d{8}-(\d{2})(_sin-aceptados)?\.json", n).groups() for n in nombres] == [
        ("01", None), ("01", "_sin-aceptados"), ("02", None)]
    assert primero.read_bytes() == contenido
    # Ninguna hora del día en el nombre ni en el JSON.
    datos = json.loads(_jsons(copia)[2].read_text(encoding="utf-8"))
    assert re.fullmatch(r"manual-\d{8}-02", datos["ejecucion"]) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", datos["fecha"])
