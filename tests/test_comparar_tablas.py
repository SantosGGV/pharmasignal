"""Pruebas del comparador de tablas (0.4): por lotes, sin depender del orden y sin Spark."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pytest
from deltalake import write_deltalake

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import comparar_tablas as ct  # noqa: E402

RTOL = 1e-9


def _df():
    return pd.DataFrame({
        "farmaco": ["a", "b", "c", None, "e"],
        "casos": pd.array([1, None, 3, 4, 5], dtype="Int64"),
        "prr": [1.5, 2.25, np.nan, None, 10.0],
        "es_senal": [True, False, None, True, False],
    })


def _foto(tmp_path, df, nombre="t", lote=2):
    ruta = tmp_path / nombre
    write_deltalake(str(ruta), df, mode="overwrite")
    return ct.foto_tabla(ruta, lote)


def _como_fotos(a, d):
    return ({"tablas": {"data/oro/t": a}, "ficheros": {}},
            {"tablas": {"data/oro/t": d}, "ficheros": {}})


def _estado(a, d):
    return ct.comparar_fotos(*_como_fotos(a, d), RTOL)["data/oro/t"]


def test_tablas_iguales(tmp_path):
    assert _estado(_foto(tmp_path, _df(), "a"), _foto(tmp_path, _df(), "b")) == "igual"


def test_no_depende_del_orden_ni_del_tamano_del_lote(tmp_path):
    a = _foto(tmp_path, _df(), "a", lote=1)
    d = _foto(tmp_path, _df().iloc[::-1].reset_index(drop=True), "b", lote=1000)
    assert a["hash_filas"] == d["hash_filas"]
    assert _estado(a, d) == "igual"


def test_entero_con_nulos_da_el_mismo_hash_en_cualquier_lote(tmp_path):
    # Un lote sin nulos y otro con nulos: pandas los convertiría a tipos distintos.
    a = _foto(tmp_path, _df(), "a", lote=1)
    d = _foto(tmp_path, _df(), "b", lote=5)
    assert a["columnas"]["casos"] == d["columnas"]["casos"]


def test_un_valor_cambiado_se_detecta(tmp_path):
    df = _df()
    df.loc[0, "farmaco"] = "z"
    estado = _estado(_foto(tmp_path, _df(), "a"), _foto(tmp_path, df, "b"))
    assert estado.startswith("difiere") and "farmaco" in estado


def test_valores_cambiados_entre_filas_se_detectan(tmp_path):
    # Mismos valores por columna, pero emparejados de otra forma en las filas.
    df = _df()
    df["farmaco"] = ["b", "a", "c", None, "e"]
    a, d = _foto(tmp_path, _df(), "a"), _foto(tmp_path, df, "b")
    assert a["columnas"]["farmaco"] == d["columnas"]["farmaco"]
    assert _estado(a, d).startswith("difiere")


def test_una_fila_de_mas_se_detecta(tmp_path):
    df = pd.concat([_df(), _df().iloc[[0]]], ignore_index=True)
    assert "filas" in _estado(_foto(tmp_path, _df(), "a"), _foto(tmp_path, df, "b"))


def test_cambio_de_esquema_se_detecta(tmp_path):
    df = _df()
    df["casos"] = df["casos"].astype("float64")
    assert "esquema" in _estado(_foto(tmp_path, _df(), "a"), _foto(tmp_path, df, "b"))


def test_float_dentro_de_rtol_se_marca_para_revisar(tmp_path):
    df = _df()
    df.loc[1, "prr"] = 2.25 * (1 + 1e-12)
    estado = _estado(_foto(tmp_path, _df(), "a"), _foto(tmp_path, df, "b"))
    assert estado == "revisar float: prr"


def test_float_fuera_de_rtol_difiere(tmp_path):
    df = _df()
    df.loc[1, "prr"] = 2.3
    assert _estado(_foto(tmp_path, _df(), "a"), _foto(tmp_path, df, "b")).startswith("difiere")


def test_bool_cambiado_con_floats_dentro_de_rtol_difiere(tmp_path):
    # es_senal / ror_significativo cambian a la vez que un float se mueve en el último bit:
    # no puede salir «revisar float», porque cambia una columna que no es float.
    df = _df()
    df.loc[1, "prr"] = 2.25 * (1 + 1e-12)
    df.loc[0, "es_senal"] = not df.loc[0, "es_senal"]
    estado = _estado(_foto(tmp_path, _df(), "a"), _foto(tmp_path, df, "b"))
    assert estado.startswith("difiere")


def test_tabla_que_falta_y_fichero_distinto():
    antes = {"tablas": {"data/oro/t": {}}, "ficheros": {"outputs/v.csv": "1"}}
    despues = {"tablas": {}, "ficheros": {"outputs/v.csv": "2"}}
    estados = ct.comparar_fotos(antes, despues, RTOL)
    assert estados["data/oro/t"].startswith("difiere")
    assert estados["outputs/v.csv"].startswith("difiere")


def test_cruzar_versiones(tmp_path):
    ruta = tmp_path / "t"
    write_deltalake(str(ruta), _df())
    df = _df().iloc[::-1].copy()
    df["prr"] = df["prr"] * (1 + 1e-12)
    write_deltalake(str(ruta), df, mode="overwrite")
    assert ct.cruzar(ruta, 0, 1, RTOL, 100) == []
    df["prr"] = df["prr"] * 1.01
    write_deltalake(str(ruta), df, mode="overwrite")
    assert ct.cruzar(ruta, 0, 2, RTOL, 100) == ["prr: 3 valores fuera de rtol=1e-09"]


def test_orden_comparar_da_1_con_diferencias(tmp_path, capsys):
    a, d = _como_fotos(_foto(tmp_path, _df(), "a"), _foto(tmp_path, _df().iloc[:3], "b"))
    (tmp_path / "a.json").write_text(json.dumps(a))
    (tmp_path / "d.json").write_text(json.dumps(d))
    assert ct.main(["comparar", str(tmp_path / "a.json"), str(tmp_path / "a.json")]) == 0
    assert ct.main(["comparar", str(tmp_path / "a.json"), str(tmp_path / "d.json")]) == 1
    assert "1 distintas" in capsys.readouterr().out


def test_la_foto_no_lleva_rutas_absolutas(tmp_path, monkeypatch):
    from src import config
    base = tmp_path / "base"
    oro = base / "data" / "oro"
    write_deltalake(str(oro / "t"), _df())
    monkeypatch.setattr(config, "BASE", base)
    monkeypatch.setattr(config, "RUTAS_ORO", str(oro))
    monkeypatch.setattr(config, "RUTAS_OUTPUTS", str(base / "outputs"))
    destino, foto = ct.hacer_foto("prueba", ["oro"], 2, tmp_path / "fotos")
    texto = destino.read_text()
    assert str(tmp_path) not in texto
    assert list(foto["tablas"]) == ["data/oro/t"]
    with pytest.raises(FileExistsError):
        ct.hacer_foto("prueba", ["oro"], 2, tmp_path / "fotos")


def test_foto_respeta_el_candado(tmp_path):
    import fcntl
    import os
    candado = tmp_path / "c" / "pipeline.lock"
    candado.parent.mkdir(mode=0o700)
    fd = os.open(candado, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        assert ct.main(["foto", "--etiqueta", "x"], candado=str(candado)) == 75
    finally:
        os.close(fd)


# --- Tipos (revisión de calidad) ----------------------------------------------

def test_fechas_y_horas_se_hashean_en_cualquier_lote(tmp_path):
    import datetime as dt
    df = pd.DataFrame({"fda_dt": [dt.date(2020, 1, 1), None, dt.date(2025, 12, 31)],
                       "ts": pd.to_datetime(["2020-01-01", None, "2021-01-01"], utc=True)})
    a = _foto(tmp_path, df, "a", lote=1)
    d = _foto(tmp_path, df.iloc[::-1].reset_index(drop=True), "b", lote=10)
    assert a["esquema"][0][1].startswith("date32")
    assert _estado(a, d) == "igual"
    otro = df.copy()
    otro.loc[0, "fda_dt"] = dt.date(2020, 1, 2)
    assert _estado(a, _foto(tmp_path, otro, "c")).startswith("difiere")


def test_cero_negativo_es_igual_que_cero(tmp_path):
    a = _foto(tmp_path, pd.DataFrame({"x": [0.0, 1.0]}), "a")
    d = _foto(tmp_path, pd.DataFrame({"x": [-0.0, 1.0]}), "b")
    assert a["hash_filas"] == d["hash_filas"]


def test_tipo_anidado_falla_con_el_nombre_de_la_columna():
    lote = pa.table({"lista": pa.array([[1], [2, 3]])}).to_batches()[0]
    with pytest.raises(ValueError, match="lista"):
        ct.Acumulador(lote.schema).lote(lote)


def test_cruzar_rechaza_tablas_grandes(tmp_path):
    ruta = tmp_path / "t"
    write_deltalake(str(ruta), _df())
    with pytest.raises(ValueError, match="acotar"):
        ct.cruzar(ruta, 0, 0, RTOL, max_filas=4)


def test_cruzar_por_claves_cuenta_lo_que_cambia(tmp_path):
    ruta = tmp_path / "t"
    antes = pd.DataFrame({"farmaco": ["a", "a", "b"], "trimestre": ["2020q1", "2020q2", "2020q1"],
                          "casos": [10, 5, 7], "prr": [1.0, 2.0, 3.0]})
    despues = antes.copy()
    despues.loc[0, "casos"] = 9          # un caso se va a otro trimestre
    despues.loc[1, "casos"] = 6
    write_deltalake(str(ruta), antes)
    write_deltalake(str(ruta), despues, mode="overwrite")
    assert ct.cruzar(ruta, 0, 0, RTOL, 100, claves=["farmaco", "trimestre"]) == []
    assert ct.cruzar(ruta, 0, 1, RTOL, 100, claves=["farmaco", "trimestre"]) == \
        ["casos: 2 filas cambian (suma de diferencias absolutas 2)"]


# --- Empate de la deduplicación (revisión de método) --------------------------

def _demo_bronce(ruta):
    write_deltalake(str(ruta), pd.DataFrame({
        "caseid":      ["1", "1", "2", "2", "3", "3"],
        "caseversion": ["1", "2", "3", "3", "1", "1"],
        "primaryid":   ["11", "12", "23", "23", "31", "31"],
        "trimestre":   ["2025q1", "2025q2", "2025q2", "2025q3", "2021q1", "2021q1"],
        "reporter_country": ["US", "US", "ES", "EU", "US", "US"],
    }))


def test_empates_encuentra_los_casos_con_la_version_maxima_repetida(tmp_path):
    _demo_bronce(tmp_path / "demo")
    e = ct.empates(tmp_path / "demo", ultimo_trimestre_es="2025q2")
    assert (e["caseid"], e["primaryid"]) == (["2", "3"], ["23", "31"])
    assert e["casos"][0] == {"caseid": "2", "primaryid": ["23"], "trimestres": ["2025q2", "2025q3"],
                             "paises": ["ES", "EU"], "cruza_corte_es": True}
    assert e["casos"][1]["trimestres"] == ["2021q1"] and not e["casos"][1]["cruza_corte_es"]
    assert e["por_trimestre"] == {"2021q1": 1, "2025q2": 1, "2025q3": 1}
    assert e["espana"] == ["2"] and e["cruzan_corte_es"] == ["2"]


def test_acotar_encuentra_las_claves_que_cambian(tmp_path):
    ruta = tmp_path / "demo_curado"
    antes = pd.DataFrame({"caseid": [str(i) for i in range(50)], "trimestre": ["2020q1"] * 50,
                          "edad": [float(i) for i in range(50)]})
    write_deltalake(str(ruta), antes)
    despues = antes.iloc[::-1].reset_index(drop=True)
    write_deltalake(str(ruta), despues, mode="overwrite")
    assert ct.acotar(ruta, 0, 1, "caseid", filas_lote=7) == []
    despues.loc[despues["caseid"] == "7", "trimestre"] = "2020q2"   # empate resuelto al revés
    despues = despues[despues["caseid"] != "9"].reset_index(drop=True)  # una fila de menos
    write_deltalake(str(ruta), despues, mode="overwrite")
    assert ct.acotar(ruta, 0, 2, "caseid", filas_lote=7) == ["7", "9"]


def test_orden_acotar_falla_si_algo_cae_fuera_de_los_empates(tmp_path, monkeypatch, capsys):
    from src import config
    base = tmp_path / "base"
    ruta = base / "data" / "plata" / "demo_curado"
    df = pd.DataFrame({"caseid": ["1", "2", "3"], "trimestre": ["2020q1"] * 3})
    write_deltalake(str(ruta), df)
    df.loc[1, "trimestre"] = "2020q2"
    write_deltalake(str(ruta), df, mode="overwrite")
    df.loc[2, "trimestre"] = "2020q2"
    write_deltalake(str(ruta), df, mode="overwrite")
    (tmp_path / "empates.json").write_text(json.dumps({"caseid": ["2"], "primaryid": []}))
    monkeypatch.setattr(config, "BASE", base)
    candado = str(tmp_path / "c" / "pipeline.lock")
    comun = ["acotar", "data/plata/demo_curado", "--antes", "0", "--clave", "caseid",
             "--empates", str(tmp_path / "empates.json")]
    assert ct.main(comun + ["--despues", "1"], candado=candado) == 0
    assert ct.main(comun + ["--despues", "2"], candado=candado) == 1
    assert "1 fuera" in capsys.readouterr().out


# --- Regla de las tablas agregadas por trimestre (0.4) ------------------------

def _agregada():
    return pd.DataFrame({
        "drugname_norm": ["a", "a", "b", "b"],
        "trimestre": ["2020q1", "2020q2", "2020q1", "2020q2"],
        "reportes": [10, 5, 7, 3],
        "total_farmaco_trim": [100, 50, 70, 30],
        "pct_farmaco_trim": [10.0, 10.0, 10.0, 10.0],
    })


EMPATES = {"2020q1": 1, "2020q2": 1}


def test_agregada_igual_cumple():
    assert ct.comprobar_agregada(_agregada(), _agregada(), EMPATES) == []


def test_agregada_un_caso_que_cambia_de_trimestre_cumple():
    d = _agregada()
    d.loc[0, ["reportes", "total_farmaco_trim"]] = [9, 99]
    d.loc[1, ["reportes", "total_farmaco_trim"]] = [6, 51]
    d["pct_farmaco_trim"] = [9.1, 11.8, 10.0, 10.0]   # derivados: no se comprueban
    assert ct.comprobar_agregada(_agregada(), d, EMPATES) == []


def test_agregada_fila_nueva_cuenta_como_cero():
    a = _agregada()
    d = pd.concat([a, pd.DataFrame({"drugname_norm": ["b"], "trimestre": ["2020q3"], "reportes": [1],
                                    "total_farmaco_trim": [1], "pct_farmaco_trim": [100.0]})],
                  ignore_index=True)
    d.loc[3, "reportes"] = 2
    assert ct.comprobar_agregada(a, d, {**EMPATES, "2020q3": 1}) == []
    # Sin empates en 2020q3, esa fila no puede aparecer.
    assert any("superan" in f for f in ct.comprobar_agregada(a, d, EMPATES))


def test_agregada_total_distinto_no_cumple():
    d = _agregada()
    d.loc[0, "reportes"] = 9          # un caso desaparece, no se mueve
    fallos = ct.comprobar_agregada(_agregada(), d, EMPATES)
    assert fallos == ["reportes: 1 grupos con un total distinto (sumando los trimestres)"]


def test_agregada_diferencia_mayor_que_los_empates_no_cumple():
    d = _agregada()
    d.loc[0, "reportes"] = 8
    d.loc[1, "reportes"] = 7          # dos casos se mueven, pero solo hay un empate
    fallos = ct.comprobar_agregada(_agregada(), d, EMPATES)
    assert len(fallos) == 1 and fallos[0].startswith("reportes: 2 filas superan")


def test_agregada_sin_trimestre_falla():
    with pytest.raises(ValueError, match="trimestre"):
        ct.comprobar_agregada(_df(), _df(), EMPATES)


def test_senales_cuenta_combinaciones_senales_y_confirmadas(tmp_path):
    ruta = tmp_path / "senales_prr_ror"
    write_deltalake(str(ruta), pd.DataFrame({"es_senal": [True, True, False, None],
                                             "ror_significativo": [True, False, True, True]}))
    assert ct.cifras_senales(ruta, 0) == {"combinaciones": 4, "senales_prr": 2, "confirmadas": 1}


# --- Columnas nuevas (1.4: ic, ic025 e ic_significativo) ------------------------------

def _con_nuevas(df):
    return df.assign(ic=df["prr"] / 2, ic_significativo=df["prr"] > 1.5)


def _reescribir(ruta, df):
    write_deltalake(str(ruta), df, mode="overwrite", schema_mode="overwrite")


def test_fotos_con_columnas_nuevas_enumera_y_compara_las_comunes(tmp_path):
    a, d = _como_fotos(_foto(tmp_path, _df(), "a"), _foto(tmp_path, _con_nuevas(_df()), "b"))
    # Sin el modo, como hasta la 1.4.
    assert ct.comparar_fotos(a, d, RTOL)["data/oro/t"] == "difiere: esquema"
    estado = ct.comparar_fotos(a, d, RTOL, columnas_nuevas=True)["data/oro/t"]
    assert estado == "revisar columnas nuevas: ic, ic_significativo (comunes iguales una a una)"


def test_fotos_con_columnas_nuevas_y_una_comun_cambiada_difieren(tmp_path):
    cambiado = _con_nuevas(_df())
    cambiado.loc[0, "prr"] *= 1.01
    a, d = _como_fotos(_foto(tmp_path, _df(), "a"), _foto(tmp_path, cambiado, "b"))
    estado = ct.comparar_fotos(a, d, RTOL, columnas_nuevas=True)["data/oro/t"]
    assert estado == "difiere: columnas prr (nuevas: ic, ic_significativo)"


def test_fotos_con_una_columna_perdida_difieren_tambien_en_ese_modo(tmp_path):
    perdida = _con_nuevas(_df()).drop(columns=["prr"])
    a, d = _como_fotos(_foto(tmp_path, _df(), "a"), _foto(tmp_path, perdida, "b"))
    estado = ct.comparar_fotos(a, d, RTOL, columnas_nuevas=True)["data/oro/t"]
    assert estado == "difiere: columnas perdidas: prr"


def test_cruzar_con_columnas_nuevas_compara_fila_a_fila(tmp_path):
    ruta = tmp_path / "t"
    write_deltalake(str(ruta), _df())
    _reescribir(ruta, _con_nuevas(_df()).iloc[::-1])
    assert ct.cruzar(ruta, 0, 1, RTOL, 100) == ["esquema distinto"]
    assert ct.cruzar(ruta, 0, 1, RTOL, 100, columnas_nuevas=True) == []
    assert ct.cruzar(ruta, 0, 1, RTOL, 100, claves=["casos"], columnas_nuevas=True) == []
    assert ct.nuevas_columnas(ruta, 0, 1) == ["ic", "ic_significativo"]
    # Valores intercambiados entre filas: cada columna suma lo mismo, pero el cruce lo ve.
    cruzados = _con_nuevas(_df())
    cruzados.loc[[0, 1], "prr"] = cruzados.loc[[1, 0], "prr"].to_numpy()
    _reescribir(ruta, cruzados)
    assert ct.cruzar(ruta, 0, 2, RTOL, 100, claves=["casos"], columnas_nuevas=True) == \
        ["prr: 2 filas cambian (suma de diferencias absolutas 1.5)"]
    _reescribir(ruta, _con_nuevas(_df()).drop(columns=["prr"]))
    assert ct.cruzar(ruta, 0, 3, RTOL, 100, columnas_nuevas=True) == ["columnas perdidas: prr"]


@pytest.mark.parametrize("cambio,motivo", [
    pytest.param(
        lambda df: df.assign(casos=df["casos"].astype("float64")),
        "columnas que cambian de tipo: casos",
        marks=pytest.mark.xfail(strict=True, reason="cruzar compara tipos de pandas: un entero "
                                "con nulos ya se lee como float64 y el cambio a double no se ve")),
    (lambda df: df[["casos", "farmaco", "prr", "es_senal", "ic", "ic_significativo"]],
     "orden de las columnas comunes"),
    (lambda df: df.iloc[:4], "filas 5"),
])
def test_columnas_nuevas_no_tapa_tipo_orden_ni_filas(tmp_path, cambio, motivo):
    ruta = tmp_path / "t"
    write_deltalake(str(ruta), _df())
    _reescribir(ruta, cambio(_con_nuevas(_df())))
    a, d = _como_fotos(_foto(tmp_path, _df(), "a"), ct.foto_tabla(ruta, 2))
    estado = ct.comparar_fotos(a, d, RTOL, columnas_nuevas=True)["data/oro/t"]
    assert estado.startswith("difiere") and motivo in estado
    assert any(motivo in f for f in ct.cruzar(ruta, 0, 1, RTOL, 100, columnas_nuevas=True))


def test_orden_comparar_con_columnas_nuevas(tmp_path, capsys):
    a, d = _como_fotos(_foto(tmp_path, _df(), "a"), _foto(tmp_path, _con_nuevas(_df()), "b"))
    (tmp_path / "a.json").write_text(json.dumps(a))
    (tmp_path / "d.json").write_text(json.dumps(d))
    # Sigue saliendo con 1: las filas se confirman con «cruzar».
    assert ct.main(["comparar", str(tmp_path / "a.json"), str(tmp_path / "d.json"),
                    "--columnas-nuevas"]) == 1
    salida = capsys.readouterr().out
    assert "ic, ic_significativo" in salida and "1 a revisar" in salida and "0 distintas" in salida
