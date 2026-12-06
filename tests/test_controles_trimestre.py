"""
Pruebas de los controles de raw de la 0.6 (src/curacion/controles_trimestre.py).

Todo con datos sintéticos en tmp_path y sin Spark: nunca se lee data/raw. Las
cabeceras esperadas salen de config.toml, no de los .txt reales. Cada control
tiene un caso que salta y otro que no, más los límites de C8 de la parte de raw.
"""

import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import config  # noqa: E402
from src.curacion import controles_trimestre as ct  # noqa: E402

CABECERAS = config.CONTROLES_CABECERAS
TABLAS = list(CABECERAS)


def _sha(datos):
    return hashlib.sha256(datos).hexdigest()


def _crear_trimestre(raiz, trimestre, saltar=(), contenido=None):
    """Crea faers_ascii_<trimestre>/ASCII con las 7 tablas y sus cabeceras de config."""
    ascii_dir = raiz / f"faers_ascii_{trimestre}" / "ASCII"
    ascii_dir.mkdir(parents=True, exist_ok=True)
    yy = f"{trimestre[2:4]}{trimestre[4:].upper()}"
    for tabla in TABLAS:
        if tabla in saltar:
            continue
        datos = contenido(tabla) if contenido else (CABECERAS[tabla] + "\n1$1\n2$2\n").encode()
        (ascii_dir / f"{tabla.upper()}{yy}.txt").write_bytes(datos)
    return ascii_dir


def _escribir_sumas(raiz, destino, extra=(), excluir=()):
    """Fichero de sumas con todos los ficheros de raw (menos los excluidos) y líneas extra."""
    lineas = []
    for f in sorted(raiz.rglob("*")):
        if f.is_file():
            rel = f.relative_to(raiz).as_posix()
            if rel not in excluir:
                lineas.append(f"{_sha(f.read_bytes())}  {rel}")
    lineas += list(extra)
    destino.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return destino


@pytest.fixture
def raw(tmp_path):
    raiz = tmp_path / "raw"
    raiz.mkdir()
    for t in ("2024q4", "2025q1", "2025q2"):
        _crear_trimestre(raiz, t)
    return raiz


def _controles(hallazgos):
    return sorted(h.control for h in hallazgos)


def _escanear(tmp_path, datos, **kw):
    f = tmp_path / "x.txt"
    f.write_bytes(datos)
    return ct.escanear_fichero(f, **kw)


# --- Hallazgo y trimestres ---------------------------------------------------------

def test_hallazgo_valida_sus_enumerados():
    h = ct.Hallazgo("cabecera", "fallo")
    assert (h.sentido, h.estado) == ("ninguno", "abierto")
    with pytest.raises(ValueError):
        ct.Hallazgo("x", "grave")
    with pytest.raises(ValueError):
        ct.Hallazgo("x", "fallo", sentido="baja")
    with pytest.raises(ValueError):
        ct.Hallazgo("x", "fallo", estado="cerrado")
    assert h.a_dict()["control"] == "cabecera"


def test_trimestres_se_ordenan_como_tupla_y_no_como_texto():
    assert ct.clave_trimestre("2025q3") == (2025, 3)
    assert ct.clave_trimestre("2025q4") > ct.clave_trimestre("2025q3")
    hs = [ct.Hallazgo("a", "fallo", trimestre="2025q2"), ct.Hallazgo("a", "fallo", trimestre="2024q4"),
          ct.Hallazgo("a", "fallo")]
    assert [h.trimestre for h in sorted(hs, key=lambda h: h.clave_trimestre)] == ["", "2024q4", "2025q2"]
    for malo in ("2025Q3", "2025q5", "25q3", "2025q3 "):
        with pytest.raises(ValueError):
            ct.clave_trimestre(malo)


# --- Carpetas de raw ---------------------------------------------------------------

def test_raw_correcto_no_da_hallazgos(raw, tmp_path):
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256")
    r = ct.controlar_raw(raw, sumas, CABECERAS)
    assert r["hallazgos"] == []
    assert r["trimestres"] == ["2024q4", "2025q1", "2025q2"]
    assert len(r["ficheros"]) == 21
    assert r["sumas"] == {"entradas": 21, "comprobadas": 21}


def test_carpeta_mal_formada_es_fallo(raw):
    for nombre in ("faers_ascii_2025Q3", "faers_ascii_2025q5", "faers_ascii_2025q3_copia", "faers_ascii_"):
        (raw / nombre).mkdir()
    _, hs = ct.listar_trimestres(raw)
    assert _controles(hs) == ["carpeta_mal_formada"] * 4
    assert all(h.severidad == "fallo" for h in hs)


def test_carpeta_desconocida_es_aviso_y_los_ficheros_sueltos_se_ignoran(raw):
    (raw / "otra_cosa").mkdir()
    (raw / ".gitkeep").write_bytes(b"")
    _, hs = ct.listar_trimestres(raw)
    assert [(h.control, h.severidad, h.codigo) for h in hs] == [("carpeta_desconocida", "aviso", "otra_cosa")]


def test_hueco_entre_trimestres_es_fallo(raw):
    import shutil
    shutil.rmtree(raw / "faers_ascii_2025q1")
    _, hs = ct.listar_trimestres(raw)
    assert [(h.control, h.trimestre, h.severidad) for h in hs] == [("trimestre_falta", "2025q1", "fallo")]


def test_hueco_cruza_el_cambio_de_año(tmp_path):
    raiz = tmp_path / "raw"
    for t in ("2024q3", "2025q2"):
        (raiz / f"faers_ascii_{t}").mkdir(parents=True)
    _, hs = ct.listar_trimestres(raiz)
    assert [h.trimestre for h in hs] == ["2024q4", "2025q1"]


def test_sin_hueco_no_salta(raw):
    _, hs = ct.listar_trimestres(raw)
    assert hs == []


# --- Tablas dentro de cada trimestre -------------------------------------------------

def test_tabla_falta_si_no_hay_fichero(raw):
    (raw / "faers_ascii_2025q1" / "ASCII" / "OUTC25Q1.txt").unlink()
    trimestres, _ = ct.listar_trimestres(raw)
    ficheros, hs = ct.localizar_ficheros(trimestres, TABLAS)
    assert [(h.control, h.tabla, h.trimestre) for h in hs] == [("tabla_falta", "outc", "2025q1")]
    assert len(ficheros) == 20


def test_tabla_repetida_si_hay_mas_de_un_fichero(raw):
    ascii_dir = raw / "faers_ascii_2025q1" / "ASCII"
    (ascii_dir / "DEMO25Q1_copia.txt").write_bytes(b"x\n")
    trimestres, _ = ct.listar_trimestres(raw)
    _, hs = ct.localizar_ficheros(trimestres, TABLAS)
    assert [(h.control, h.tabla) for h in hs] == [("tabla_repetida", "demo")]
    assert sorted(hs[0].valor) == ["DEMO25Q1.txt", "DEMO25Q1_copia.txt"]


def test_ascii_en_minusculas_da_tabla_falta_en_las_siete(tmp_path):
    raiz = tmp_path / "raw"
    ascii_dir = _crear_trimestre(raiz, "2025q4")
    ascii_dir.rename(ascii_dir.parent / "ascii")
    trimestres, _ = ct.listar_trimestres(raiz)
    ficheros, hs = ct.localizar_ficheros(trimestres, TABLAS)
    assert ficheros == []
    assert _controles(hs) == ["tabla_falta"] * 7


def test_fichero_con_nombre_en_minusculas_da_tabla_falta(raw):
    ascii_dir = raw / "faers_ascii_2025q2" / "ASCII"
    (ascii_dir / "DEMO25Q2.txt").rename(ascii_dir / "demo25q4.txt")
    trimestres, _ = ct.listar_trimestres(raw)
    _, hs = ct.localizar_ficheros(trimestres, TABLAS)
    assert [(h.control, h.tabla, h.trimestre) for h in hs] == [("tabla_falta", "demo", "2025q2")]


def test_otros_ficheros_de_ascii_no_cuentan_como_tabla(raw):
    (raw / "faers_ascii_2025q2" / "ASCII" / "ASC_NTS.pdf").write_bytes(b"%PDF")
    trimestres, _ = ct.listar_trimestres(raw)
    _, hs = ct.localizar_ficheros(trimestres, TABLAS)
    assert hs == []


# --- Cabecera (C3) --------------------------------------------------------------------

def _hallazgos_cabecera(linea, tabla="demo", excedida=False):
    return ct.controlar_cabecera(tabla, "2025q1", linea, excedida, CABECERAS[tabla])


def test_cabecera_exacta_no_salta():
    assert _hallazgos_cabecera(CABECERAS["demo"].encode()) == []


def test_cabecera_con_bom_salta():
    hs = _hallazgos_cabecera(b"\xef\xbb\xbf" + CABECERAS["demo"].encode())
    assert [h.control for h in hs] == ["cabecera"]
    assert hs[0].severidad == "fallo"
    assert hs[0].valor.startswith("\\ufeff")


def test_cabecera_con_mayuscula_salta():
    assert len(_hallazgos_cabecera(CABECERAS["demo"].replace("age_cod", "Age_cod").encode())) == 1
    assert len(_hallazgos_cabecera(CABECERAS["demo"].upper().encode())) == 1


def test_cabecera_con_dolar_final_salta():
    assert len(_hallazgos_cabecera((CABECERAS["demo"] + "$").encode())) == 1


def test_cabecera_con_espacio_salta():
    assert len(_hallazgos_cabecera((CABECERAS["demo"] + " ").encode())) == 1
    assert len(_hallazgos_cabecera(CABECERAS["demo"].replace("$", " $", 1).encode())) == 1


def test_cabecera_vacia_o_excedida_salta():
    assert len(_hallazgos_cabecera(b"")) == 1
    assert len(_hallazgos_cabecera(CABECERAS["demo"].encode(), excedida=True)) == 1


def test_cabecera_se_lee_sin_su_terminador(tmp_path):
    esperada = CABECERAS["reac"].encode()
    for terminador in (b"\n", b"\r\n", b"\r"):
        r = _escanear(tmp_path, esperada + terminador + b"1$1$a$b\n")
        assert r["cabecera"] == esperada
        assert not r["cabecera_excedida"]


def test_cabecera_con_bom_se_lee_sin_quitar_el_bom(tmp_path):
    r = _escanear(tmp_path, b"\xef\xbb\xbfprimaryid$caseid\n1$1\n")
    assert r["cabecera"] == b"\xef\xbb\xbfprimaryid$caseid"


def test_cabecera_mas_larga_que_el_tope_queda_excedida(tmp_path):
    r = _escanear(tmp_path, b"a" * 100 + b"\nb\n", tope_cabecera=50, tam_trozo=16)
    assert r["cabecera_excedida"] and len(r["cabecera"]) == 50
    r = _escanear(tmp_path, b"a" * 100, tope_cabecera=50, tam_trozo=16)
    assert r["cabecera_excedida"]
    r = _escanear(tmp_path, b"a" * 50 + b"\nb\n", tope_cabecera=50, tam_trozo=16)
    assert not r["cabecera_excedida"] and r["cabecera"] == b"a" * 50


def test_controlar_raw_detecta_cabecera_con_bom(raw, tmp_path):
    f = raw / "faers_ascii_2025q1" / "ASCII" / "DRUG25Q1.txt"
    f.write_bytes(b"\xef\xbb\xbf" + f.read_bytes())
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256")
    r = ct.controlar_raw(raw, sumas, CABECERAS)
    assert [(h.control, h.tabla, h.trimestre) for h in r["hallazgos"]] == [("cabecera", "drug", "2025q1")]


# --- Líneas (C2a) ---------------------------------------------------------------------

def test_lineas_con_lf_y_sin_blancas(tmp_path):
    r = _escanear(tmp_path, b"h\n1\n2\n3\n")
    assert (r["lineas_fisicas"], r["lineas_blanco"], r["cr_sueltos"], r["filas_esperadas"]) == (4, 0, 0, 3)
    assert r["sha256"] == _sha(b"h\n1\n2\n3\n")


def test_crlf_cuenta_como_un_terminador(tmp_path):
    r = _escanear(tmp_path, b"h\r\n1\r\n2\r\n")
    assert (r["lineas_fisicas"], r["cr_sueltos"], r["filas_esperadas"]) == (3, 0, 2)


def test_cr_suelto_cuenta_como_terminador_y_se_informa(tmp_path):
    r = _escanear(tmp_path, b"h\n1\r2\n3\n")
    assert (r["lineas_fisicas"], r["cr_sueltos"], r["filas_esperadas"]) == (4, 1, 3)


def test_cr_suelto_seguido_de_crlf(tmp_path):
    r = _escanear(tmp_path, b"h\r\r\n1\n")
    assert (r["lineas_fisicas"], r["cr_sueltos"], r["lineas_blanco"]) == (3, 1, 1)


def test_ultima_linea_sin_terminador_cuenta(tmp_path):
    r = _escanear(tmp_path, b"h\n1\n2")
    assert (r["lineas_fisicas"], r["filas_esperadas"]) == (3, 2)
    r = _escanear(tmp_path, b"h")
    assert (r["lineas_fisicas"], r["filas_esperadas"]) == (1, 0)


def test_fichero_que_termina_en_terminador_no_suma_linea_de_mas(tmp_path):
    assert _escanear(tmp_path, b"h\n1\n")["lineas_fisicas"] == 2
    assert _escanear(tmp_path, b"h\n1\r")["lineas_fisicas"] == 2


def test_fichero_vacio(tmp_path):
    r = _escanear(tmp_path, b"")
    assert (r["lineas_fisicas"], r["lineas_blanco"], r["filas_esperadas"], r["cabecera"]) == (0, 0, 0, b"")
    assert r["sha256"] == _sha(b"")


def test_linea_en_blanco_solo_con_bytes_menores_o_iguales_que_0x20(tmp_path):
    datos = b"h\n1\n\n  \n\t\x0b\x0c \n2\n \x00 \r\n  \r3\n \x21\n"
    r = _escanear(tmp_path, datos)
    # Líneas: h, 1, vacía, espacios, tab/vt/ff, 2, con NUL, espacios con CR suelto, 3 y « !» (no es blanca).
    assert r["lineas_fisicas"] == 10
    assert r["lineas_blanco"] == 5
    assert r["cr_sueltos"] == 1
    assert r["filas_esperadas"] == 4


def test_ultima_linea_sin_terminador_en_blanco(tmp_path):
    r = _escanear(tmp_path, b"h\n1\n   ")
    assert (r["lineas_fisicas"], r["lineas_blanco"], r["filas_esperadas"]) == (3, 1, 1)


def test_crlf_partido_entre_dos_trozos_cuenta_una_vez(tmp_path):
    datos = b"h\r\n1\r\n2\r\n"
    for tam in range(1, len(datos) + 2):
        r = _escanear(tmp_path, datos, tam_trozo=tam)
        assert (r["lineas_fisicas"], r["cr_sueltos"], r["lineas_blanco"]) == (3, 0, 0), tam
        assert r["sha256"] == _sha(datos)


@pytest.mark.parametrize("datos", [
    b"h\n1\r2\r\n\n  \r\n3\r\r4\n \n5",
    b"\r\n\r\n\r",
    b"a\r\rb\r\n\r\n",
    b"h\n" + b"x\r\n" * 50 + b"  \r" + b"y\n" * 7 + b"z",
])
def test_el_tamano_de_trozo_no_cambia_el_resultado(tmp_path, datos):
    referencia = _escanear(tmp_path, datos, tam_trozo=len(datos) + 1)
    for tam in range(1, 12):
        assert _escanear(tmp_path, datos, tam_trozo=tam) == referencia, tam


# --- Sumas (C4 y R10) -----------------------------------------------------------------

def test_sumas_correctas_no_dan_hallazgos(raw, tmp_path):
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256")
    hs, resumen = ct.verificar_sumas(raw, sumas)
    assert hs == [] and resumen == {"entradas": 21, "comprobadas": 21}


def test_suma_distinta(raw, tmp_path):
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256")
    (raw / "faers_ascii_2025q1" / "ASCII" / "DEMO25Q1.txt").write_bytes(b"cambiado\n")
    hs, _ = ct.verificar_sumas(raw, sumas)
    assert [(h.control, h.codigo, h.trimestre) for h in hs] == [
        ("suma_distinta", "faers_ascii_2025q1/ASCII/DEMO25Q1.txt", "2025q1")]
    assert hs[0].valor != hs[0].referencia


def test_suma_sin_fichero_incluye_los_pdf(raw, tmp_path):
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256", extra=[
        f"{'0' * 64}  faers_ascii_2025q1/ASCII/ASC_NTS.pdf",
        f"{'1' * 64}  faers_ascii_2025q1/ASCII/DEMO25Q1_fantasma.txt"])
    hs, _ = ct.verificar_sumas(raw, sumas)
    assert _controles(hs) == ["suma_sin_fichero"] * 2


def test_pdf_con_suma_distinta_tambien_salta(raw, tmp_path):
    pdf = raw / "faers_ascii_2025q1" / "ASCII" / "ASC_NTS.pdf"
    pdf.write_bytes(b"%PDF-1")
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256")
    pdf.write_bytes(b"%PDF-2")
    hs, _ = ct.verificar_sumas(raw, sumas)
    assert _controles(hs) == ["suma_distinta"]


def test_txt_sin_suma_en_ascii_y_en_las_dos_cajas_de_deleted(raw, tmp_path):
    for carpeta in ("Deleted", "DELETED"):
        d = raw / "faers_ascii_2025q2" / carpeta
        d.mkdir()
        (d / "ADR25Q2DeletedCases.txt").write_bytes(b"1\n")
    (raw / "faers_ascii_2025q2" / "ASCII" / "DEMO25Q2_extra.txt").write_bytes(b"x\n")
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256", excluir={
        "faers_ascii_2025q2/Deleted/ADR25Q2DeletedCases.txt",
        "faers_ascii_2025q2/DELETED/ADR25Q2DeletedCases.txt",
        "faers_ascii_2025q2/ASCII/DEMO25Q2_extra.txt"})
    hs, _ = ct.verificar_sumas(raw, sumas)
    assert sorted(h.codigo for h in hs) == [
        "faers_ascii_2025q2/ASCII/DEMO25Q2_extra.txt",
        "faers_ascii_2025q2/DELETED/ADR25Q2DeletedCases.txt",
        "faers_ascii_2025q2/Deleted/ADR25Q2DeletedCases.txt"]
    assert _controles(hs) == ["fichero_sin_suma"] * 3


def test_fichero_distinto_de_txt_sin_suma_no_salta(raw, tmp_path):
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256")
    (raw / "faers_ascii_2025q2" / "Readme.pdf").write_bytes(b"%PDF")
    hs, _ = ct.verificar_sumas(raw, sumas)
    assert hs == []


@pytest.mark.parametrize("linea", [
    f"{'a' * 64}  ../fuera.txt",
    f"{'a' * 64}  faers_ascii_2025q1/../../fuera.txt",
    f"{'a' * 64}  /etc/passwd",
    f"{'a' * 64}  /faers_ascii_2025q1/ASCII/DEMO25Q1.txt",
    f"{'a' * 64}  faers_ascii_2025q1\\ASCII\\DEMO25Q1.txt",
    f"{'a' * 63}  faers_ascii_2025q1/ASCII/DEMO25Q1.txt",
    f"{'g' * 64}  faers_ascii_2025q1/ASCII/DEMO25Q1.txt",
    f"{'a' * 64} faers_ascii_2025q1/ASCII/DEMO25Q1.txt",
    f"{'a' * 64}   faers_ascii_2025q1/ASCII/DEMO25Q1.txt",
    f"{'a' * 64}  ",
    "sin formato",
    "",
])
def test_linea_de_sumas_mal_formada_es_fallo(raw, tmp_path, linea):
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256", extra=[linea])
    hs, _ = ct.verificar_sumas(raw, sumas)
    assert _controles(hs) == ["suma_mal_formada"]
    assert hs[0].severidad == "fallo"


def test_ruta_con_punto_punto_no_se_sigue_fuera_de_raw(raw, tmp_path):
    secreto = tmp_path / "fuera.txt"
    secreto.write_bytes(b"x")
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256", extra=[f"{_sha(b'x')}  ../fuera.txt"])
    hs, resumen = ct.verificar_sumas(raw, sumas)
    assert _controles(hs) == ["suma_mal_formada"]
    assert resumen["comprobadas"] == 21


def test_ruta_repetida_en_sumas(raw, tmp_path):
    rel = "faers_ascii_2025q1/ASCII/DEMO25Q1.txt"
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256", extra=[f"{'0' * 64}  {rel}"])
    hs, _ = ct.verificar_sumas(raw, sumas)
    assert _controles(hs) == ["suma_repetida"]


def test_suma_en_mayusculas_se_acepta(raw, tmp_path):
    rel = "faers_ascii_2025q1/ASCII/DEMO25Q1.txt"
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256", excluir={rel},
                            extra=[f"{_sha((raw / rel).read_bytes()).upper()}  {rel}"])
    hs, _ = ct.verificar_sumas(raw, sumas)
    assert hs == []


def test_la_pasada_por_fichero_aporta_el_sha_de_los_txt_de_ascii(raw, tmp_path, monkeypatch):
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256")
    llamadas = []
    original = ct.sha256_fichero

    def espia(ruta, *a, **k):
        llamadas.append(Path(ruta).name)
        return original(ruta, *a, **k)

    monkeypatch.setattr(ct, "sha256_fichero", espia)
    ct.controlar_raw(raw, sumas, CABECERAS)
    assert llamadas == []


# --- Composición ------------------------------------------------------------------------

def test_controlar_raw_junta_los_hallazgos_y_los_ordena_por_trimestre(raw, tmp_path):
    import shutil
    shutil.rmtree(raw / "faers_ascii_2025q1")
    (raw / "faers_ascii_2024q4" / "ASCII" / "REAC24Q4.txt").unlink()
    (raw / "otra").mkdir()
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256")
    r = ct.controlar_raw(raw, sumas, CABECERAS)
    assert [(h.control, h.trimestre) for h in r["hallazgos"]] == [
        ("carpeta_desconocida", ""), ("tabla_falta", "2024q4"), ("trimestre_falta", "2025q1")]
    assert [h.severidad for h in r["hallazgos"]] == ["aviso", "fallo", "fallo"]


def test_controlar_raw_informa_de_las_filas_por_fichero(raw, tmp_path):
    f = raw / "faers_ascii_2025q2" / "ASCII" / "THER25Q2.txt"
    f.write_bytes((CABECERAS["ther"] + "\n1$1\n\n2$2\r3$3\n   \n4$4").encode())
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256")
    r = ct.controlar_raw(raw, sumas, CABECERAS)
    ther = [x for x in r["ficheros"] if x["tabla"] == "ther" and x["trimestre"] == "2025q2"][0]
    assert (ther["lineas_fisicas"], ther["lineas_blanco"], ther["cr_sueltos"], ther["filas_esperadas"]) == (7, 2, 1, 4)
    assert ther["ruta"] == "faers_ascii_2025q2/ASCII/THER25Q2.txt"
    assert r["hallazgos"] == []


def test_los_controles_no_escriben_en_raw(raw, tmp_path):
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256")
    antes = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in raw.rglob("*") if p.is_file()}
    carpetas = sorted(p for p in raw.rglob("*"))
    ct.controlar_raw(raw, sumas, CABECERAS)
    despues = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in raw.rglob("*") if p.is_file()}
    assert antes == despues
    assert carpetas == sorted(raw.rglob("*"))
