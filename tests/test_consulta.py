"""Pruebas de scripts/ciencia/consulta.py (0.14): agregados de solo lectura sobre una tabla Delta de juguete."""
import importlib.util
import pathlib

import pyarrow as pa
import pytest
from deltalake import write_deltalake

RAIZ = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("consulta", RAIZ / "scripts" / "ciencia" / "consulta.py")
consulta = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(consulta)


@pytest.fixture
def capas(tmp_path):
    """Capa oro con una tabla de 3 versiones: v0 con 4 filas, v1 con 6 y v2 con 6 (sobrescrita)."""
    oro = tmp_path / "oro"
    ruta = oro / "senales"
    write_deltalake(str(ruta), pa.table({
        "farmaco": ["A", "A", "B", "C"], "a": [10, 20, 3, 5], "prr": [2.5, 3.5, 1.0, None],
        "es_senal": [True, True, False, False]}))
    write_deltalake(str(ruta), pa.table({
        "farmaco": ["B", "D"], "a": [7, 1], "prr": [4.0, 2.0], "es_senal": [True, False]}), mode="append")
    write_deltalake(str(ruta), pa.table({
        "farmaco": ["A"] * 6, "a": [1] * 6, "prr": [1.0] * 6, "es_senal": [False] * 6}), mode="overwrite")
    return {"bronce": str(tmp_path / "bronce"), "plata": str(tmp_path / "plata"), "oro": str(oro)}


def filas(resultado):
    return resultado.to_pylist()


def test_cuenta_por_grupo_en_una_version(capas):
    ruta = pathlib.Path(capas["oro"]) / "senales"
    resultado = consulta.consultar(ruta, version=1, agrupar=["es_senal"], filas_lote=2)
    assert filas(resultado) == [{"es_senal": False, "filas": 3}, {"es_senal": True, "filas": 3}]


def test_suma_media_minimo_y_maximo_por_lotes(capas):
    ruta = pathlib.Path(capas["oro"]) / "senales"
    [fila] = filas(consulta.consultar(ruta, version=0, medidas=["prr"], filas_lote=1))
    assert fila["filas"] == 4 and fila["prr_count"] == 3  # el nulo no cuenta
    assert fila["prr_sum"] == pytest.approx(7.0) and fila["prr_media"] == pytest.approx(7.0 / 3)
    assert (fila["prr_min"], fila["prr_max"]) == (1.0, 3.5)


def test_filtros_con_tipo_de_la_columna(capas):
    ruta = pathlib.Path(capas["oro"]) / "senales"
    resultado = consulta.consultar(ruta, version=1, agrupar=["farmaco"], filtros=["a >= 5", "farmaco != 'C'"],
                                   medidas=["a"])
    assert [(f["farmaco"], f["filas"], f["a_sum"]) for f in filas(resultado)] == [("A", 2, 30), ("B", 1, 7)]


def test_ultima_version_por_defecto(capas):
    ruta = pathlib.Path(capas["oro"]) / "senales"
    assert filas(consulta.consultar(ruta)) == [{"filas": 6}]


def test_sin_resultados(capas):
    ruta = pathlib.Path(capas["oro"]) / "senales"
    resultado = consulta.consultar(ruta, version=1, agrupar=["farmaco"], filtros=["a > 1000"])
    assert resultado.num_rows == 0 and resultado.column_names == ["farmaco", "filas"]


@pytest.mark.parametrize("filtro", ["a >= x", "__import__('os') == 1", "a ~ 3", "inexistente == 1"])
def test_filtros_que_no_se_entienden(capas, filtro):
    ruta = pathlib.Path(capas["oro"]) / "senales"
    with pytest.raises(consulta.ErrorDeUso):
        consulta.consultar(ruta, version=1, filtros=[filtro])


def test_medidas_solo_numericas_y_columnas_que_existen(capas):
    ruta = pathlib.Path(capas["oro"]) / "senales"
    with pytest.raises(consulta.ErrorDeUso):
        consulta.consultar(ruta, medidas=["farmaco"])
    with pytest.raises(consulta.ErrorDeUso):
        consulta.consultar(ruta, agrupar=["no_existe"])
    with pytest.raises(consulta.ErrorDeUso):
        consulta.consultar(ruta, agrupar=["a"], medidas=["a"])


def test_para_si_hay_demasiados_grupos(capas):
    ruta = pathlib.Path(capas["oro"]) / "senales"
    with pytest.raises(consulta.TopeSuperado):
        consulta.consultar(ruta, version=1, agrupar=["farmaco"], grupos_max=2)


def test_para_si_supera_el_tope_de_memoria(capas):
    ruta = pathlib.Path(capas["oro"]) / "senales"
    with pytest.raises(consulta.TopeSuperado):
        consulta.consultar(ruta, memoria_gb=1e-6)


@pytest.mark.parametrize("tabla", ["oro/../plata/x", "/etc/passwd", "oro", "gris/senales", "oro/no_existe"])
def test_tablas_no_validas(capas, tabla, tmp_path):
    assert consulta.main([tabla], candado=str(tmp_path / "candado" / "x.lock"), rutas=capas) == 2


def test_main_imprime_agregados_y_no_escribe(capas, tmp_path, capsys):
    antes = sorted(p.relative_to(tmp_path) for p in (tmp_path / "oro").rglob("*"))
    codigo = consulta.main(["oro/senales", "--version", "1", "--agrupar", "es_senal", "--suma", "a"],
                           candado=str(tmp_path / "candado" / "x.lock"), rutas=capas)
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "2 grupos; 6 filas en total" in salida
    assert sorted(p.relative_to(tmp_path) for p in (tmp_path / "oro").rglob("*")) == antes


def test_main_esquema(capas, tmp_path, capsys):
    assert consulta.main(["oro/senales", "--esquema"], candado=str(tmp_path / "c" / "x.lock"), rutas=capas) == 0
    salida = capsys.readouterr().out
    assert "versión Delta 2" in salida and "prr: double" in salida


def test_main_con_candado_ocupado(capas, tmp_path):
    candado = str(tmp_path / "c" / "x.lock")
    fd, _ = consulta.lanzador.coger_candado(candado)
    try:
        assert consulta.main(["oro/senales"], candado=candado, rutas=capas) == 75
    finally:
        consulta.os.close(fd)
