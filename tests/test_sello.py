"""Pruebas del sello de ejecución (0.4): formato, lectura sin Spark y tabla de ejecuciones."""
import getpass
import json
import socket
import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from deltalake import DeltaTable, write_deltalake

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import sello  # noqa: E402

SHA = "a" * 40


def _ejecucion(tmp_path, **kw):
    script = tmp_path / "src" / "fase" / "script.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.touch()
    datos = dict(ejecucion="20261109-0123abcd", origen="lanzador", commit=SHA, sucio=False,
                 fase="analisis", script=script, base=tmp_path, raiz=tmp_path)
    datos.update(kw)
    return sello.Ejecucion(**datos)


def _escribir(ruta, ej=None, trimestres=None, modo="overwrite", valores=(1, 2)):
    props = ej.commit_properties(trimestres) if ej is not None else None
    write_deltalake(str(ruta), pd.DataFrame({"a": list(valores)}), mode=modo,
                    commit_properties=props)


def _git(raiz, *args):
    subprocess.run(["git", "-C", str(raiz), "-c", "user.name=prueba",
                    "-c", "user.email=prueba@example.invalid", *args],
                   check=True, capture_output=True)


# ── Piezas sueltas ────────────────────────────────────────────────────────────

def test_id_lleva_fecha_sin_hora_y_azar():
    a = sello.nuevo_id(date(2026, 11, 9))
    b = sello.nuevo_id(date(2026, 11, 9))
    assert sello.RE_ID.match(a) and a.startswith("20261109-")
    assert a != b


def test_estado_git_limpio_sucio_y_sin_repo(tmp_path):
    assert sello.estado_git(tmp_path) == (None, None)
    _git(tmp_path, "init", "-q")
    (tmp_path / "f.txt").write_text("1")
    _git(tmp_path, "add", "f.txt")
    _git(tmp_path, "commit", "-q", "-m", "x")
    sha, sucio = sello.estado_git(tmp_path)
    assert sello.RE_COMMIT.match(sha) and sucio is False
    (tmp_path / "f.txt").write_text("2")
    assert sello.estado_git(tmp_path) == (sha, True)


def test_estado_git_cuenta_ficheros_nuevos(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / "f.txt").write_text("1")
    _git(tmp_path, "add", "f.txt")
    _git(tmp_path, "commit", "-q", "-m", "x")
    (tmp_path / "nuevo.py").write_text("")
    assert sello.estado_git(tmp_path)[1] is True


def test_relativa_rechaza_fuera_de_la_base(tmp_path):
    (tmp_path / "base" / "data").mkdir(parents=True)
    assert sello.relativa(tmp_path / "base" / "data", tmp_path / "base") == "data"
    with pytest.raises(ValueError):
        sello.relativa(tmp_path / "otra", tmp_path / "base")


# ── Formato ───────────────────────────────────────────────────────────────────

def test_sello_sin_datos_personales(tmp_path):
    ej = _ejecucion(tmp_path)
    entrada = tmp_path / "data" / "plata" / "t"
    _escribir(entrada, ej, trimestres=["2020q1"])
    ej.anotar(entrada)
    texto = ej.opciones_escritura()["userMetadata"]
    for prohibido in (str(Path.home()), str(tmp_path), getpass.getuser(), socket.gethostname()):
        assert prohibido not in texto
    datos = json.loads(texto)
    assert datos["entradas"] == {"data/plata/t": 0}
    assert datos["script"] == "src/fase/script.py"
    assert all(not k.startswith("/") for k in datos["entradas"])


@pytest.mark.parametrize("cambio", [
    {"ejecucion": "2026-11-09"},
    {"origen": "otro"},
    {"commit": "abc"},
    {"sucio": "no"},
    {"trimestres": ["2020Q1"]},
    # Ruta absoluta de usuario construida por partes, como en test_repo_limpio.py,
    # para que la prueba de rutas personales no la confunda con una real.
    {"entradas": {"/" + "home" + "/" + "x/data": 1}},
    {"entradas": {"data/../secreto": 1}},
    {"entradas": {"data/t": -1}},
    {"script": "/abs/script.py"},
    {"version": 99},
    {"commit": "a" * 40 + "\n"},
    {"ejecucion": "20261109-0123abcd\n"},
    {"fase": "analisis\n"},
    {"trimestres": ["2020q1\n"]},
    {"entradas": {"data/t\n": 1}},
    {"extra": 1},
])
def test_validar_rechaza_sellos_raros(tmp_path, cambio):
    bueno = _ejecucion(tmp_path).sello()
    with pytest.raises(sello.SelloInvalido):
        sello.validar({**bueno, **cambio})


def test_desde_texto_tolera_basura():
    assert sello.desde_texto(None) is None
    assert sello.desde_texto("{no es json") is None
    assert sello.desde_texto('{"a": 1}') is None


# ── Lectura del sello vigente ─────────────────────────────────────────────────

def test_leer_tabla_con_y_sin_sello(tmp_path):
    ej = _ejecucion(tmp_path)
    con, sin = tmp_path / "con", tmp_path / "sin"
    _escribir(con, ej, trimestres=["2020q2", "2020q1"])
    _escribir(sin)
    leido = sello.leer(con, ejecuciones=tmp_path / "no_hay")
    assert leido["ejecucion"] == ej.ejecucion
    assert leido["trimestres"] == ["2020q1", "2020q2"]
    assert leido["version_tabla"] == 0 and leido["via"] == "log"
    assert sello.leer(sin, ejecuciones=tmp_path / "no_hay") is None


def test_optimize_no_tapa_el_sello(tmp_path):
    ej = _ejecucion(tmp_path)
    t = tmp_path / "t"
    _escribir(t, ej)
    _escribir(t, ej, modo="append", valores=(3,))
    DeltaTable(str(t)).optimize.compact()
    leido = sello.leer(t, ejecuciones=tmp_path / "no_hay")
    assert leido is not None and leido["version_tabla"] == 1


def test_escritura_posterior_sin_sello_lo_tapa(tmp_path):
    t = tmp_path / "t"
    _escribir(t, _ejecucion(tmp_path))
    _escribir(t, modo="append", valores=(3,))
    assert sello.leer(t, ejecuciones=tmp_path / "no_hay") is None


def test_sello_con_json_roto_es_sin_sello(tmp_path):
    from deltalake import CommitProperties
    t = tmp_path / "t"
    write_deltalake(str(t), pd.DataFrame({"a": [1]}),
                    commit_properties=CommitProperties(custom_metadata={"userMetadata": "{roto"}))
    assert sello.leer(t, ejecuciones=tmp_path / "no_hay") is None


def test_si_el_log_pierde_el_commit_responde_la_tabla_de_ejecuciones(tmp_path):
    ej = _ejecucion(tmp_path)
    t = tmp_path / "data" / "oro" / "t"
    _escribir(t, ej)
    sello.anotar_ejecucion(tmp_path / "ejecuciones", ej.ejecucion, "lanzador", SHA, False,
                           "todo", 0, sello.tablas_de_ejecucion(ej.ejecucion, [t.parent], tmp_path),
                           "src/lanzador.py")
    DeltaTable(str(t)).optimize.compact()  # versión 1, sin cambio de datos
    DeltaTable(str(t)).create_checkpoint()
    (t / "_delta_log" / f"{0:020d}.json").unlink()  # lo que haría la limpieza del log
    # deltalake 1.6.2 ya no enseña ningún commit de escritura (ni siquiera el 1).
    assert all(c.get("operation") in sello.OPERACIONES_SIN_DATOS
               for c in DeltaTable(str(t)).history())
    assert DeltaTable(str(t)).to_pandas()["a"].tolist() == [1, 2]
    leido = sello.leer(t, ejecuciones=tmp_path / "ejecuciones", base=tmp_path)
    assert leido["ejecucion"] == ej.ejecucion
    assert leido["version_tabla"] == 0 and leido["via"] == "ejecuciones"
    # Sin tabla de ejecuciones no se inventa nada.
    assert sello.leer(t, ejecuciones=tmp_path / "no_hay", base=tmp_path) is None


# ── Entradas y trimestres ─────────────────────────────────────────────────────

def test_trimestres_son_la_union_de_las_entradas(tmp_path):
    previa = _ejecucion(tmp_path, ejecucion="20261108-00000000")
    a, b = tmp_path / "data" / "a", tmp_path / "data" / "b"
    _escribir(a, previa, trimestres=["2020q1", "2020q2"])
    _escribir(b, previa, trimestres=["2020q2", "2020q3"])
    ej = _ejecucion(tmp_path)
    assert ej.anotar(a) == 0 and ej.anotar(b) == 0
    s = ej.sello()
    assert s["trimestres"] == ["2020q1", "2020q2", "2020q3"]
    assert s["entradas"] == {"data/a": 0, "data/b": 0}


def test_trimestres_desconocidos_si_una_entrada_no_tiene_sello(tmp_path):
    a, b = tmp_path / "data" / "a", tmp_path / "data" / "b"
    _escribir(a, _ejecucion(tmp_path, ejecucion="20261108-00000000"), trimestres=["2020q1"])
    _escribir(b)
    ej = _ejecucion(tmp_path)
    ej.anotar(a)
    ej.anotar(b)
    assert ej.sello()["trimestres"] is None


def test_sin_entradas_ni_trimestres_dados_no_hay_trimestres(tmp_path):
    assert _ejecucion(tmp_path).sello()["trimestres"] is None


def test_anotar_apunta_la_version_vigente(tmp_path):
    t = tmp_path / "data" / "t"
    _escribir(t)
    _escribir(t, modo="append", valores=(3,))
    ej = _ejecucion(tmp_path)
    assert ej.anotar(t) == 1
    assert ej.sello()["entradas"] == {"data/t": 1}


class _LectorFalso:
    def __init__(self):
        self.llamadas = []

    def format(self, f):
        self.llamadas.append(("format", f))
        return self

    def option(self, k, v):
        self.llamadas.append(("option", k, v))
        return self

    def load(self, ruta):
        self.llamadas.append(("load", ruta))
        return "df"


class _SparkFalso:
    def __init__(self):
        self.read = _LectorFalso()


def test_leer_delta_fija_la_version_y_la_anota(tmp_path):
    t = tmp_path / "data" / "t"
    _escribir(t)
    _escribir(t, modo="append", valores=(3,))
    ej, spark = _ejecucion(tmp_path), _SparkFalso()
    assert ej.leer_delta(spark, t) == "df"
    assert ("option", "versionAsOf", 1) in spark.read.llamadas
    assert ("load", str(t)) in spark.read.llamadas
    assert ej.sello()["entradas"] == {"data/t": 1}


def test_leer_delta_sin_anotar_fija_la_version_pero_no_es_entrada(tmp_path):
    t = tmp_path / "data" / "tmp"
    _escribir(t)
    ej, spark = _ejecucion(tmp_path), _SparkFalso()
    ej.leer_delta(spark, t, anotar=False)
    assert ("option", "versionAsOf", 0) in spark.read.llamadas
    assert ej.sello()["entradas"] == {}


# ── Ejecución desde el lanzador ───────────────────────────────────────────────

def test_sin_lanzador_sale_con_2(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        sello.Ejecucion.desde_lanzador(tmp_path / "x.py", entorno={})
    assert e.value.code == sello.SALIDA_SIN_LANZADOR == 2
    assert "lanzador" in capsys.readouterr().err


def test_desde_lanzador_lee_el_entorno(tmp_path):
    script = tmp_path / "src" / "x.py"
    script.parent.mkdir()
    script.touch()
    entorno = {sello.VAR_EJECUCION: "20261109-0123abcd", sello.VAR_COMMIT: SHA,
               sello.VAR_SUCIO: "1", sello.VAR_FASE: "curacion"}
    ej = sello.Ejecucion.desde_lanzador(script, entorno=entorno, base=tmp_path, raiz=tmp_path)
    s = ej.sello()
    assert (s["ejecucion"], s["commit"], s["sucio"], s["fase"], s["origen"]) == \
        ("20261109-0123abcd", SHA, True, "curacion", "lanzador")


def test_manual_tiene_id_propio(tmp_path):
    script = tmp_path / "x.py"
    script.touch()
    ej = sello.Ejecucion.manual(script, raiz=tmp_path, base=tmp_path)
    s = ej.sello()
    assert s["origen"] == "manual" and s["fase"] is None
    assert sello.RE_ID.match(s["ejecucion"]) and s["commit"] is None


# ── Tabla de ejecuciones ──────────────────────────────────────────────────────

def test_tablas_de_ejecucion_y_anotacion(tmp_path):
    ej = _ejecucion(tmp_path)
    otra = _ejecucion(tmp_path, ejecucion="20261108-ffffffff")
    oro = tmp_path / "data" / "oro"
    _escribir(oro / "a", otra)
    _escribir(oro / "a", ej)
    _escribir(oro / "b", ej)
    _escribir(oro / "c")
    escritas = sello.tablas_de_ejecucion(ej.ejecucion, [oro, tmp_path / "no_existe"], tmp_path)
    assert [(t, v) for t, v, _ in escritas] == [("data/oro/a", 1), ("data/oro/b", 0)]

    ruta = tmp_path / "ejecuciones"
    sello.anotar_ejecucion(ruta, ej.ejecucion, "lanzador", SHA, False, "todo", 0,
                           escritas, "src/lanzador.py")
    sello.anotar_ejecucion(ruta, "20261109-99999999", "lanzador", SHA, False,
                           "--solo control", 130, [], "src/lanzador.py")
    df = DeltaTable(str(ruta)).to_pandas()
    assert len(df) == 3
    assert df["tabla"].isna().sum() == 1
    assert set(df["codigo_salida"]) == {0, 130}
    # El commit de la tabla de ejecuciones también lleva sello.
    assert sello.leer(ruta, ejecuciones=tmp_path / "no_hay")["ejecucion"] == "20261109-99999999"


# ── Versión de las equivalencias (1.1, condición D1 del dictamen) ─────────────

def _meta(directorio, version="RxNorm_full_20260101"):
    directorio.mkdir(parents=True, exist_ok=True)
    (directorio / "meta.json").write_text(json.dumps({"version_rxnorm": version}), encoding="utf-8")
    return directorio


def test_sello_sin_equivalencias_no_lleva_la_clave(tmp_path):
    assert "equivalencias" not in _ejecucion(tmp_path).sello()


def test_anotar_equivalencias_pone_version_y_sha_del_meta(tmp_path):
    import hashlib
    ej = _ejecucion(tmp_path)
    d = _meta(tmp_path / "eq")
    eq = ej.anotar_equivalencias(d)
    esperado = hashlib.sha256((d / "meta.json").read_bytes()).hexdigest()
    assert eq == {"version_rxnorm": "RxNorm_full_20260101", "sha256": esperado}
    assert ej.sello()["equivalencias"] == eq
    # Va en el userMetadata del commit y se lee sin Spark.
    tabla = tmp_path / "t"
    _escribir(tabla, ej)
    assert sello.leer(tabla, ejecuciones=tmp_path / "no_hay")["equivalencias"] == eq


@pytest.mark.parametrize("eq", [
    {"version_rxnorm": "x", "sha256": "a" * 63},
    {"version_rxnorm": "x\n", "sha256": "a" * 64},
    {"version_rxnorm": "/" + "home" + "/x", "sha256": "a" * 64},
    {"version_rxnorm": "x"},
    {"version_rxnorm": "x", "sha256": "A" * 64},
    {"version_rxnorm": "x", "sha256": "a" * 64, "ruta": "y"},
    "texto",
])
def test_validar_rechaza_equivalencias_raras(tmp_path, eq):
    with pytest.raises(sello.SelloInvalido):
        sello.validar({**_ejecucion(tmp_path).sello(), "equivalencias": eq})


def test_la_version_de_las_equivalencias_se_hereda_de_la_entrada(tmp_path):
    previa = _ejecucion(tmp_path)
    previa.anotar_equivalencias(_meta(tmp_path / "eq"))
    plata = tmp_path / "data" / "plata" / "drug_curado"
    _escribir(plata, previa, trimestres=["2020q1"])
    sigue = _ejecucion(tmp_path, ejecucion="20261110-0123abcd")
    sigue.anotar(plata)
    assert sigue.sello()["equivalencias"] == previa.sello()["equivalencias"]
    # Una entrada sin la clave no la quita ni la inventa.
    otra = tmp_path / "data" / "plata" / "reac"
    _escribir(otra, _ejecucion(tmp_path, ejecucion="20261111-0123abcd"), trimestres=["2020q1"])
    solo = _ejecucion(tmp_path, ejecucion="20261112-0123abcd")
    solo.anotar(otra)
    assert "equivalencias" not in solo.sello()


def test_dos_versiones_distintas_de_las_equivalencias_en_las_entradas_fallan(tmp_path):
    a = _ejecucion(tmp_path)
    a.anotar_equivalencias(_meta(tmp_path / "eq1", "v1"))
    b = _ejecucion(tmp_path, ejecucion="20261111-0123abcd")
    b.anotar_equivalencias(_meta(tmp_path / "eq2", "v2"))
    ta, tb = tmp_path / "ta", tmp_path / "tb"
    _escribir(ta, a, trimestres=["2020q1"])
    _escribir(tb, b, trimestres=["2020q1"])
    c = _ejecucion(tmp_path, ejecucion="20261112-0123abcd")
    c.anotar(ta)
    with pytest.raises(sello.SelloInvalido):
        c.anotar(tb)
