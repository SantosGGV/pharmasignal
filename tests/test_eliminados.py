"""
Pruebas de la lectura de las listas de casos eliminados (tarea 1.0) y de su uso en el
pipeline (src/ingesta/eliminados.py, la ingesta y curar_demo.py).

Todo con datos sintéticos en tmp_path y sin Spark: nunca se lee data/raw. Una lista de
eliminados es una orden de la FDA de retirar casos; no dice nada de causalidad.
"""

import re
from pathlib import Path

import pytest

from src import config
from src.ingesta import eliminados as elim

RAIZ = Path(__file__).resolve().parents[1]


def _lista(raw, trimestre, nombre, datos, carpeta="Deleted"):
    d = raw / f"faers_ascii_{trimestre}" / carpeta
    d.mkdir(parents=True, exist_ok=True)
    (d / nombre).write_bytes(datos)
    return d / nombre


@pytest.fixture
def raw(tmp_path):
    r = tmp_path / "raw"
    r.mkdir()
    return r


# --- Formatos de nombre y carpetas ---------------------------------------------------

@pytest.mark.parametrize("nombre,etiqueta", [
    ("DELETE25Q2.txt", "delete"), ("delete25q2.TXT", "delete"),
    ("25Q2DeletedCases.txt", "deletedcases"), ("ADR25Q3DeletedCases.txt", "adr_deletedcases"),
    ("adr25q3deletedcases.txt", "adr_deletedcases"),
])
def test_los_tres_formatos_de_nombre_sin_distinguir_mayusculas(nombre, etiqueta):
    assert elim.formato_de(nombre) == etiqueta


@pytest.mark.parametrize("nombre", ["DELETE25Q5.txt", "DELETE2025Q2.txt", "ADR25Q2.txt", "DELETE25Q2.csv",
                                    "XDELETE25Q2.txt", "DELETE25Q2.txt.bak", "Readme.pdf"])
def test_nombres_que_no_son_de_ningun_formato(nombre):
    assert elim.formato_de(nombre) is None


def test_las_dos_grafias_de_carpeta_y_tres_formatos(raw):
    _lista(raw, "2020q1", "DELETE20Q1.txt", b"1\n", carpeta="DELETED")
    _lista(raw, "2021q4", "21Q4DeletedCases.txt", b"2\n")
    _lista(raw, "2025q3", "ADR25Q3DeletedCases.txt", b"3\n")
    filas, descartadas, trimestres = elim.leer_eliminados(raw)
    assert trimestres == ["2020q1", "2021q4", "2025q3"] and descartadas == 0
    assert [(f["caseid"], f["trimestre_lista"], f["formato"]) for f in filas] == [
        ("1", "2020q1", "delete"), ("2", "2021q4", "deletedcases"), ("3", "2025q3", "adr_deletedcases")]
    assert filas[0]["fichero"] == "faers_ascii_2020q1/DELETED/DELETE20Q1.txt"  # relativo a raw


def test_un_pdf_en_la_carpeta_no_cuenta_como_fichero(raw):
    _lista(raw, "2025q2", "DELETE25Q2.txt", b"1\n")
    _lista(raw, "2025q2", "Readme.pdf", b"%PDF")
    assert [f["caseid"] for f in elim.leer_eliminados(raw)[0]] == ["1"]


def test_trimestre_sin_fichero_falla(raw):
    _lista(raw, "2025q2", "DELETE25Q2.txt", b"1\n")
    (raw / "faers_ascii_2025q3").mkdir()
    with pytest.raises(elim.ErrorEliminados, match="2025q3"):
        elim.leer_eliminados(raw)


def test_trimestre_con_dos_ficheros_falla(raw):
    _lista(raw, "2025q3", "DELETE25Q3.txt", b"1\n")
    _lista(raw, "2025q3", "ADR25Q3DeletedCases.txt", b"2\n")
    with pytest.raises(elim.ErrorEliminados, match="hay 2"):
        elim.leer_eliminados(raw)


def test_fichero_con_formato_de_nombre_desconocido_falla(raw):
    _lista(raw, "2025q3", "lista.txt", b"1\n")
    with pytest.raises(elim.ErrorEliminados, match="formato"):
        elim.leer_eliminados(raw)


def test_sin_ningun_trimestre_falla(raw):
    with pytest.raises(elim.ErrorEliminados):
        elim.leer_eliminados(raw)


# --- Normalización de ids -----------------------------------------------------------

def test_se_recortan_espacio_tabulador_y_cr_y_se_cuentan_las_vacias(raw):
    datos = b" \n1234567\t\n98765432\r\n\n   \n12345678\r\n"
    _lista(raw, "2025q2", "DELETE25Q2.txt", datos)
    filas, descartadas, _ = elim.leer_eliminados(raw)
    assert [f["caseid"] for f in filas] == ["1234567", "98765432", "12345678"]
    assert descartadas == 3
    assert [f["linea"] for f in filas] == [2, 3, 6]  # número de línea del fichero, de 1 en 1
    assert filas[0]["id_original"] == "1234567\t"  # para auditar: lo leído, sin el terminador
    assert filas[1]["id_original"] == "98765432"
    assert all(f["valido"] for f in filas)


def test_sin_ceros_a_la_izquierda_ni_cierre_a_entero(raw):
    _lista(raw, "2025q2", "DELETE25Q2.txt", b"01234567\n1234567\n")
    filas = elim.leer_eliminados(raw)[0]
    assert [f["caseid"] for f in filas] == ["01234567", "1234567"]  # dos ids distintos


def test_un_id_no_valido_no_se_descarta_en_silencio(raw):
    largo = "1" * (config.INGESTA_ELIMINADOS_MAX_CIFRAS + 1)
    _lista(raw, "2025q2", "DELETE25Q2.txt", f"12a45\n{largo}\n-1\n1.5\n1 2\n{'1' * 9}\n".encode())
    filas, descartadas, _ = elim.leer_eliminados(raw)
    assert descartadas == 0 and len(filas) == 6
    assert [f["valido"] for f in filas] == [False, False, False, False, False, True]
    assert [f["caseid"] for f in filas[:5]] == [None] * 5 and filas[5]["caseid"] == "1" * 9
    assert filas[0]["id_original"] == "12a45"


def test_cifras_unicode_y_bytes_no_utf8_no_son_validos(raw):
    _lista(raw, "2025q2", "DELETE25Q2.txt", "١٢٣\n".encode() + b"12\xff\n")
    assert [f["valido"] for f in elim.leer_eliminados(raw)[0]] == [False, False]


def test_la_ultima_linea_sin_fin_de_linea_tambien_cuenta(raw):
    _lista(raw, "2025q2", "DELETE25Q2.txt", b"1\n2")
    assert [f["caseid"] for f in elim.leer_eliminados(raw)[0]] == ["1", "2"]


def test_el_maximo_de_cifras_viene_de_config():
    assert config.INGESTA_ELIMINADOS_MAX_CIFRAS == 9
    assert elim.normalizar_id("1" * 9) == ("1" * 9, True)
    assert elim.normalizar_id("1" * 10) == (None, False)
    assert elim.normalizar_id("1" * 10, max_cifras=10) == ("1" * 10, True)


# --- Código del pipeline (sin Spark) ------------------------------------------------

def _codigo(ruta):
    return (RAIZ / ruta).read_text(encoding="utf-8")


def test_curar_demo_excluye_antes_de_deduplicar_y_desempata_con_orden_total():
    c = _codigo("src/curacion/curar_demo.py")
    assert c.index("left_anti") < c.index("row_number().over(ventana_dedup)")
    orden = re.search(r"ventana_dedup = Window\.partitionBy\(\"caseid\"\)\.orderBy\((.*?)\n\)", c, re.S).group(1)
    assert re.findall(r'col\("(\w+)"\)', orden) == ["caseversion_int", "trimestre", "primaryid", "hash_fila"]
    assert orden.count(".desc()") == 4
    assert "sha2" in c and "256" in c


def test_hr_se_convierte_con_el_divisor_de_config_y_sin_numeros_magicos():
    c = _codigo("src/curacion/curar_demo.py")
    assert 'col("age_cod") == "HR"' in c and "config.CURACION_HORAS_POR_ANIO" in c
    sin_comentarios = re.sub(r"#.*", "", c)
    assert "8760" not in sin_comentarios and "8766" not in sin_comentarios
    assert config.CURACION_HORAS_POR_ANIO == 8760


def test_las_tablas_hijas_se_alinean_por_primaryid_de_demo_curado():
    # A3: la exclusión llega a las hijas porque solo conservan los primaryid de demo_curado.
    for t in ("drug", "reac", "outc", "indi", "ther", "rpsr"):
        c = _codigo(f"src/curacion/curar_{t}.py")
        assert 'select("primaryid").distinct()' in c and 'on="primaryid", how="inner"' in c, t


def test_la_ingesta_escribe_deleted_con_esquema_explicito_y_sin_inferir_tipos():
    c = _codigo("src/ingesta/ingesta_faers.py")
    assert 'guardar_tabla(df_deleted, "deleted")' in c
    assert "ESQUEMA_DELETED" in c and "inferSchema" not in re.sub(r"#.*", "", c)
    for columna in elim.COLUMNAS:
        assert f'StructField("{columna}"' in c
