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


def _crear_trimestre(raiz, trimestre, saltar=(), contenido=None, eliminados=True):
    """Crea faers_ascii_<trimestre>/ASCII con las 7 tablas y sus cabeceras de config y, salvo
    eliminados=False, la lista de eliminados del trimestre (Deleted/DELETE<AA>Q<n>.txt, 1.0)."""
    ascii_dir = raiz / f"faers_ascii_{trimestre}" / "ASCII"
    ascii_dir.mkdir(parents=True, exist_ok=True)
    yy = f"{trimestre[2:4]}{trimestre[4:].upper()}"
    for tabla in TABLAS:
        if tabla in saltar:
            continue
        datos = contenido(tabla) if contenido else (CABECERAS[tabla] + "\n1$1\n2$2\n").encode()
        (ascii_dir / f"{tabla.upper()}{yy}.txt").write_bytes(datos)
    if eliminados:
        borrados = ascii_dir.parent / "Deleted"
        borrados.mkdir(exist_ok=True)
        (borrados / f"DELETE{yy}.txt").write_bytes(b"1234567\n")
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
    assert r["sumas"] == {"entradas": 24, "comprobadas": 24, "lineas": 24, "ficheros_txt": 24}  # 21 de ASCII y 3 de Deleted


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
    assert hs == [] and resumen == {"entradas": 24, "comprobadas": 24, "lineas": 24, "ficheros_txt": 24}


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
        d.mkdir(exist_ok=True)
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
    assert resumen["comprobadas"] == 24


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
    # Solo se lee dos veces lo que no pasa por la pasada de ASCII: las listas de eliminados.
    assert sorted(llamadas) == ["DELETE24Q4.txt", "DELETE25Q1.txt", "DELETE25Q2.txt"]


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


# ==============================================================================
# Línea excedida (arreglo del paso 3)
# ==============================================================================

def test_linea_excedida_deja_de_contar_pero_sigue_con_el_sha(tmp_path):
    datos = b"h\n" + b"x" * 100 + b"\n1\n2\n"
    r = _escanear(tmp_path, datos, tam_trozo=4, tope_linea=10)
    assert r["linea_excedida"] is True
    assert r["sha256"] == _sha(datos)
    assert (r["lineas_fisicas"], r["lineas_blanco"], r["cr_sueltos"], r["filas_esperadas"]) == (None,) * 4


def test_linea_dentro_del_tope_no_se_excede(tmp_path):
    r = _escanear(tmp_path, b"h\n" + b"x" * 9 + b"\n1\n", tam_trozo=4, tope_linea=10)
    assert r["linea_excedida"] is False
    assert r["lineas_fisicas"] == 3


def test_linea_excedida_sin_terminador_al_final(tmp_path):
    datos = b"h\n" + b"x" * 100
    r = _escanear(tmp_path, datos, tam_trozo=4, tope_linea=10)
    assert r["linea_excedida"] is True and r["sha256"] == _sha(datos)


def test_controlar_raw_da_fallo_linea_excedida(raw, tmp_path):
    f = raw / "faers_ascii_2025q1" / "ASCII" / "DRUG25Q1.txt"
    f.write_bytes((CABECERAS["drug"] + "\n").encode() + b"x" * 1000 + b"\n")
    sumas = _escribir_sumas(raw, tmp_path / "sumas.sha256")
    r = ct.controlar_raw(raw, sumas, CABECERAS, tam_trozo=64, tope_linea=400)
    assert [(h.control, h.tabla, h.trimestre) for h in r["hallazgos"]] == [("linea_excedida", "drug", "2025q1")]
    drug = [x for x in r["ficheros"] if x["tabla"] == "drug" and x["trimestre"] == "2025q1"][0]
    assert drug["filas_esperadas"] is None


# ==============================================================================
# Bronce y plata (paso 4): tablas Delta diminutas, sin Spark
# ==============================================================================

import ast  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402

import pyarrow as pa  # noqa: E402
from deltalake import write_deltalake  # noqa: E402

T6 = ["2024q1", "2024q2", "2024q3", "2024q4", "2025q1", "2025q2"]
ULTIMO = T6[-1]
PAISES_BASE = ["US"] * 300 + ["ES"] * 150 + ["DE"] * 120  # 570 notificaciones por trimestre
ESQ_DEMO = pa.schema([("primaryid", pa.string()), ("caseid", pa.string()), ("age_cod", pa.string()),
                      ("age", pa.string()), ("reporter_country", pa.string()), ("trimestre", pa.string())])
ESQ_DELETED = pa.schema([("caseid", pa.string()), ("id_original", pa.string()), ("trimestre_lista", pa.string()),
                         ("fichero", pa.string()), ("linea", pa.int32()), ("formato", pa.string()),
                         ("valido", pa.bool_())])
ESQ_DRUG = pa.schema([("primaryid", pa.string()), ("caseid", pa.string()), ("role_cod", pa.string()),
                      ("drugname", pa.string()), ("trimestre", pa.string())])


def _pid(t, i):
    return f"{t[:4]}{t[5]}{i:05d}"


def _parametros(**kw):
    p = ct.Parametros.de_config()
    p.ultimo_trimestre_es = ULTIMO
    for k, v in kw.items():
        setattr(p, k, v)
    return p


def _lista_eliminados(filas):
    """Filas de bronce/deleted a partir de (caseid, trimestre_lista); un caseid None es una línea no válida."""
    return [{"caseid": c, "id_original": c or "x", "trimestre_lista": tl, "fichero": f"faers_ascii_{tl}/Deleted/x.txt",
             "linea": i, "formato": "delete", "valido": c is not None} for i, (c, tl) in enumerate(filas, start=1)]


def _mundo(tmp_path, trimestres=T6, paises=None, roles=None, edades=None, demo_extra=None, drug_extra=None,
           eliminados=None, plata_extra=None):
    """Bronce (demo, drug, deleted) y plata (demo_curado) con una notificación de fármaco por DEMO.

    paises, roles y edades: {trimestre: lista de valores}; sin ellos, los de PAISES_BASE,
    «PS» y «YR». demo_extra y drug_extra: {trimestre: filas sueltas} que se añaden tal cual.
    eliminados: lista de (caseid, trimestre_lista) de la tabla deleted (por defecto, una por
    trimestre, sin DEMO); plata_extra: filas sueltas de demo_curado.
    """
    paises, roles, edades = paises or {}, roles or {}, edades or {}
    demo_extra, drug_extra = demo_extra or {}, drug_extra or {}
    demo, drug, plata = [], [], []
    for t in trimestres:
        pais_t = paises.get(t, PAISES_BASE)
        for i, pais in enumerate(pais_t):
            pid = _pid(t, i)
            edad = edades.get(t, ["YR"] * len(pais_t))[i]
            fila = {"primaryid": pid, "caseid": pid, "age_cod": edad, "reporter_country": pais, "trimestre": t}
            demo.append(fila)
            plata.append(fila)
            rol = roles.get(t, ["PS"] * len(pais_t))[i]
            drug.append({"primaryid": pid, "caseid": pid, "role_cod": rol, "drugname": "x", "trimestre": t})
        demo += demo_extra.get(t, [])
        drug += drug_extra.get(t, [])
    bronce, plata_dir = tmp_path / "bronce", tmp_path / "plata"
    write_deltalake(str(bronce / "demo"), pa.Table.from_pylist(demo, ESQ_DEMO))
    write_deltalake(str(bronce / "drug"), pa.Table.from_pylist(drug, ESQ_DRUG))
    write_deltalake(str(plata_dir / "demo_curado"), pa.Table.from_pylist(plata + (plata_extra or []), ESQ_DEMO))
    if eliminados is None:
        eliminados = [("1234567", trimestres[0])]
    write_deltalake(str(bronce / "deleted"), pa.Table.from_pylist(_lista_eliminados(eliminados), ESQ_DELETED))
    return bronce, plata_dir


def _controlar(tmp_path, params=None, mundo=None, **kw):
    bronce, plata = mundo or _mundo(tmp_path)
    return ct.controlar_delta(bronce, plata, params or _parametros(), tablas=["demo", "drug"], **kw)


def _por_control(r, control, severidad=None):
    return [h for h in r["hallazgos"]
            if h.control == control and (severidad is None or h.severidad == severidad)]


def _resumen(hs):
    return sorted((h.control, h.tabla, h.columna, h.codigo, h.trimestre, h.sentido, h.severidad) for h in hs)


def test_mundo_estable_no_da_hallazgos_pero_deja_todas_las_evaluaciones(tmp_path):
    r = _controlar(tmp_path)
    assert r["hallazgos"] == []
    codigos = [e for e in r["evaluaciones"] if e["control"] == "codigo_cambio"]
    # 2 trimestres evaluables por 3 países y 1 rol en demo.reporter_country / drug.role_cod
    assert len(codigos) == 2 * 3 + 2 * 1
    ev = [e for e in codigos if e["codigo"] == "ES" and e["trimestre"] == ULTIMO][0]
    assert (ev["n"], ev["m"], ev["delta"], ev["resultado"]) == (150, 150, 0, "pasa")
    assert [a["n"] for a in ev["anteriores"]] == [150] * 4
    assert [a["trimestre"] for a in ev["anteriores"]] == T6[1:5]
    assert ev["razon"] == 1.0
    c = r["contadores"]["codigo_cambio"]
    assert c["evaluados"] == 8 and c["pasan"] == 8 and c["hallazgos"] == 0
    # Los 4 primeros trimestres de cada tabla.columna no tienen historial.
    assert c["sin_historial"] == 4 * 2
    assert len(r["sin_historial"]) >= 8


def test_es_a_eu_total_da_dos_fallos_con_su_sentido(tmp_path):
    paises = {ULTIMO: ["US"] * 300 + ["EU"] * 150 + ["DE"] * 120}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, paises=paises))
    assert _resumen(_por_control(r, "codigo_cambio")) == [
        ("codigo_cambio", "demo", "reporter_country", "ES", ULTIMO, "cae", "fallo"),
        ("codigo_cambio", "demo", "reporter_country", "EU", ULTIMO, "sube", "fallo")]
    es = [h for h in r["hallazgos"] if h.codigo == "ES"][0]
    assert (es.valor, es.referencia, es.umbral) == (0, 150, 3.0)
    # R8: lo que sube es lo que baja; el cambio no es de volumen total.
    res = [x for x in r["resumen_codigos"]
           if x["columna"] == "reporter_country" and x["trimestre"] == ULTIMO][0]
    assert (res["suma_subidas"], res["suma_bajadas"]) == (150, -150)
    assert r["hallazgos"][0].estado == "abierto"


def test_recodificacion_cualquiera_xx_a_yy(tmp_path):
    paises = {ULTIMO: ["US"] * 300 + ["YY"] * 150 + ["DE"] * 120}
    mundo = _mundo(tmp_path, paises={t: ["US"] * 300 + ["XX"] * 150 + ["DE"] * 120 for t in T6} | paises)
    r = _controlar(tmp_path, mundo=mundo)
    assert {(h.codigo, h.sentido) for h in _por_control(r, "codigo_cambio", "fallo")} == {("XX", "cae"), ("YY", "sube")}


def test_codigo_que_desaparece_se_evalua_como_cero(tmp_path):
    paises = {ULTIMO: ["ES"] * 150 + ["DE"] * 120}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, paises=paises))
    h = _por_control(r, "codigo_cambio", "fallo")
    assert [(x.codigo, x.sentido, x.valor, x.referencia) for x in h] == [("US", "cae", 0, 300)]


def test_codigo_ausente_en_los_anteriores_vale_cero_en_la_mediana(tmp_path):
    # EU solo existe en el último trimestre: n = 150 y mediana de [0, 0, 0, 0].
    paises = {ULTIMO: ["US"] * 300 + ["EU"] * 150 + ["DE"] * 120}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, paises=paises))
    ev = [e for e in r["evaluaciones"] if e["codigo"] == "EU"][0]
    assert (ev["n"], ev["m"]) == (150, 0) and [a["n"] for a in ev["anteriores"]] == [0] * 4


def test_recodificacion_a_nulo_y_nulos_cambio(tmp_path):
    paises = {ULTIMO: ["US"] * 300 + [None] * 150 + ["DE"] * 120}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, paises=paises))
    assert _resumen(_por_control(r, "codigo_cambio")) == [
        ("codigo_cambio", "demo", "reporter_country", "(nulo)", ULTIMO, "sube", "fallo"),
        ("codigo_cambio", "demo", "reporter_country", "ES", ULTIMO, "cae", "fallo")]
    nulos = _por_control(r, "nulos_cambio")
    assert [(h.columna, h.severidad, h.sentido) for h in nulos] == [("reporter_country", "aviso", "sube")]
    assert nulos[0].valor == pytest.approx(150 / 570)


def test_texto_vacio_o_de_espacios_es_otra_categoria_que_el_nulo(tmp_path):
    paises = {ULTIMO: ["US"] * 300 + ["", " ", "\t"] * 50 + ["DE"] * 120}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, paises=paises))
    sube = [h for h in _por_control(r, "codigo_cambio", "fallo") if h.sentido == "sube"]
    assert [(h.codigo, h.valor) for h in sube] == [("(vacío)", 150)]


def test_los_valores_van_tal_cual_sin_recortar_ni_pasar_a_mayusculas(tmp_path):
    base = {t: ["US"] * 300 + ["ES"] * 150 + ["DE"] * 120 for t in T6}
    paises = base | {ULTIMO: ["US"] * 300 + ["es"] * 75 + [" ES"] * 75 + ["DE"] * 120}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, paises=paises))
    # ES cae a 0 (fallo): «es» y « ES» son códigos distintos, de 75 y bajo el suelo.
    assert [(h.codigo, h.sentido) for h in _por_control(r, "codigo_cambio", "fallo")] == [("ES", "cae")]
    assert {e["codigo"] for e in r["evaluaciones"] if e["trimestre"] == ULTIMO} >= {"es", " ES", "ES"}


def test_caida_parcial_del_50_por_ciento_no_salta_ni_como_aviso(tmp_path):
    paises = {ULTIMO: ["US"] * 300 + ["ES"] * 75 + ["XX"] * 75 + ["DE"] * 120}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, paises=paises))
    assert _por_control(r, "codigo_cambio") == []
    es = [e for e in r["evaluaciones"] if e["codigo"] == "ES" and e["trimestre"] == ULTIMO][0]
    assert es["resultado"] == "pasa" and es["razon"] == pytest.approx(76 / 151)
    xx = [e for e in r["evaluaciones"] if e["codigo"] == "XX" and e["trimestre"] == ULTIMO][0]
    assert xx["resultado"] == "bajo_suelo"


def test_caida_parcial_del_60_por_ciento_da_aviso_y_no_fallo(tmp_path):
    paises = {ULTIMO: ["US"] * 300 + ["ES"] * 60 + ["XX"] * 90 + ["DE"] * 120}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, paises=paises))
    assert _resumen(_por_control(r, "codigo_cambio")) == [
        ("codigo_cambio", "demo", "reporter_country", "ES", ULTIMO, "cae", "aviso")]
    assert _por_control(r, "codigo_cambio")[0].umbral == 2.0


def test_pais_por_debajo_del_suelo_no_salta(tmp_path):
    base = {t: ["US"] * 300 + ["PT"] * 30 + ["DE"] * 120 for t in T6}
    paises = base | {ULTIMO: ["US"] * 300 + ["DE"] * 120}  # PT pasa de 30 a 0
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, paises=paises))
    assert _por_control(r, "codigo_cambio") == []
    assert [e["resultado"] for e in r["evaluaciones"] if e["codigo"] == "PT" and e["trimestre"] == ULTIMO] == ["bajo_suelo"]
    assert r["contadores"]["codigo_cambio"]["bajo_suelo"] == 2  # PT en los dos trimestres evaluables


def test_el_suelo_es_inclusivo(tmp_path):
    for n, esperado in ((99, "bajo_suelo"), (100, "fallo")):
        sub = tmp_path / str(n)
        paises = {ULTIMO: ["US"] * 300 + ["PT"] * n + ["DE"] * 120}
        r = _controlar(sub, mundo=_mundo(sub, paises=paises))
        assert [e["resultado"] for e in r["evaluaciones"] if e["codigo"] == "PT" and e["trimestre"] == ULTIMO] == [esperado]


def test_role_cod_recodificado_salta(tmp_path):
    roles = {ULTIMO: ["SS"] * 570}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, roles=roles))
    assert _resumen(_por_control(r, "codigo_cambio")) == [
        ("codigo_cambio", "drug", "role_cod", "PS", ULTIMO, "cae", "fallo"),
        ("codigo_cambio", "drug", "role_cod", "SS", ULTIMO, "sube", "fallo")]


def test_el_cambio_de_codigos_de_columnas_no_listadas_no_se_vigila(tmp_path):
    r = _controlar(tmp_path, params=_parametros(columnas_codigo=["demo.reporter_country"]),
                   mundo=_mundo(tmp_path, roles={ULTIMO: ["SS"] * 570}))
    assert _por_control(r, "codigo_cambio") == []


# --- Bordes exactos, con métricas hechas a mano (analizar_metricas es puro) ---------------

def _metricas_codigos(por_trimestre, filas=None, tabla="demo", columna="reporter_country"):
    """Métricas mínimas: {trimestre: {código: n}} de una columna."""
    filas = filas or {t: sum(c.values()) for t, c in por_trimestre.items()}
    return {"bronce": {tabla: {"filas": filas, "nulos": {t: {} for t in filas},
                               "codigos": {columna: por_trimestre}}},
            "plata_age_cod": {}}


def _analizar(medidas, **kw):
    return ct.analizar_metricas(medidas, kw.pop("filas_raw", None), kw.pop("params", _parametros()), **kw)


def _serie(anteriores, actual, codigo="ZZ", relleno=1000):
    """Cuatro trimestres anteriores con el mismo n de un código y un quinto con el actual."""
    ts = T6[:5]
    por = {t: {"RE": relleno, codigo: anteriores} for t in ts[:4]}
    por[ts[4]] = {"RE": relleno, codigo: actual}
    return _metricas_codigos(por)


@pytest.mark.parametrize("m,n,esperado", [
    (99, 299, ("aviso", "sube")),    # r = 3 exacto: no llega a fallo (estricto), pero pasa el aviso de 2
    (99, 300, ("fallo", "sube")),
    (299, 99, ("aviso", "cae")),     # r = 1/3 exacto
    (299, 98, ("fallo", "cae")),
    (99, 199, None),                 # r = 2 exacto: tampoco da aviso
    (99, 200, ("aviso", "sube")),
    (199, 99, None),                 # r = 1/2 exacto
    (199, 98, ("aviso", "cae")),
])
def test_bordes_exactos_del_factor(m, n, esperado):
    r = _analizar(_serie(m, n))
    hs = [h for h in r["hallazgos"] if h.control == "codigo_cambio"]
    if esperado is None:
        assert hs == []
    else:
        assert [(h.severidad, h.sentido) for h in hs] == [esperado]


def test_borde_del_suelo_con_el_maximo_de_n_y_m():
    # n = 99 y m = 100: max = 100, se evalúa (y la razón 100/101 pasa); n = 99 y m = 99: bajo el suelo.
    r = _analizar(_serie(100, 99))
    assert [e["resultado"] for e in r["evaluaciones"] if e["codigo"] == "ZZ"] == ["pasa"]
    r = _analizar(_serie(99, 99))
    assert [e["resultado"] for e in r["evaluaciones"] if e["codigo"] == "ZZ"] == ["bajo_suelo"]


def _metricas_nulos(p_antes, p_ahora, filas=100):
    ts = T6[:5]
    nulos = {t: {"c": p_antes} for t in ts[:4]}
    nulos[ts[4]] = {"c": p_ahora}
    return {"bronce": {"demo": {"filas": {t: filas for t in ts}, "nulos": nulos, "codigos": {}}},
            "plata_age_cod": {}}


def test_borde_de_los_nulos_diferencia_igual_a_d_no_salta():
    assert [h for h in _analizar(_metricas_nulos(0, 20))["hallazgos"] if h.control == "nulos_cambio"] == []
    hs = [h for h in _analizar(_metricas_nulos(0, 21))["hallazgos"] if h.control == "nulos_cambio"]
    assert [(h.sentido, h.severidad) for h in hs] == [("sube", "aviso")]
    # y por debajo, con el mismo borde
    assert [h for h in _analizar(_metricas_nulos(30, 10))["hallazgos"] if h.control == "nulos_cambio"] == []
    assert len([h for h in _analizar(_metricas_nulos(30, 9))["hallazgos"] if h.control == "nulos_cambio"]) == 1


def test_borde_de_las_filas_razon_igual_al_factor_no_salta():
    def filas(n):
        ts = T6[:5]
        d = {t: 99 for t in ts[:4]}
        d[ts[4]] = n
        return {"bronce": {"demo": {"filas": d, "nulos": {t: {} for t in ts}, "codigos": {}}}, "plata_age_cod": {}}
    # r = (n + 1) / 100: con g = 1,5, n = 149 da exactamente 1,5 y no salta; n = 150 sí.
    assert [h for h in _analizar(filas(149))["hallazgos"] if h.control == "filas_cambio"] == []
    hs = [h for h in _analizar(filas(150))["hallazgos"] if h.control == "filas_cambio"]
    assert [(h.severidad, h.sentido) for h in hs] == [("aviso", "sube")]
    # 1/g: (n + 1) / 100 = 2/3 con n = 66,67 no es entero; n = 66 da 0,67 > 2/3 y n = 65 da 0,66 < 2/3.
    assert [h for h in _analizar(filas(66))["hallazgos"] if h.control == "filas_cambio"] == []
    assert len([h for h in _analizar(filas(65))["hallazgos"] if h.control == "filas_cambio"]) == 1


def test_mediana_con_k_par_es_la_media_de_los_dos_centrales():
    por = {T6[0]: {"RE": 1000, "ZZ": 100}, T6[1]: {"RE": 1000, "ZZ": 100},
           T6[2]: {"RE": 1000, "ZZ": 0}, T6[3]: {"RE": 1000, "ZZ": 0}, T6[4]: {"RE": 1000, "ZZ": 300}}
    r = _analizar(_metricas_codigos(por))
    ev = [e for e in r["evaluaciones"] if e["codigo"] == "ZZ"][0]
    assert ev["m"] == 50  # mediana de [100, 100, 0, 0] = (0 + 100) / 2
    assert [h.sentido for h in r["hallazgos"] if h.control == "codigo_cambio"] == ["sube"]


def test_sin_historial_no_hay_hallazgos_relativos():
    por = {t: {"RE": 1000, "ZZ": 5000 if i == 3 else 0} for i, t in enumerate(T6[:4])}
    r = _analizar(_metricas_codigos(por))
    assert r["hallazgos"] == []
    assert r["evaluaciones"] == []
    assert len(r["sin_historial"]) >= 4
    assert r["contadores"]["codigo_cambio"]["sin_historial"] == 4


def test_los_trimestres_se_ordenan_como_tupla_en_las_reglas():
    # Los trimestres válidos (aaaaqn) ordenan igual como texto que como tupla: aquí solo se
    # comprueba el orden cronológico (2024q4 antes de 2025q1). C2g, como tupla y no como texto,
    # lo cubre test_trimestres_se_ordenan_como_tupla_y_no_como_texto.
    por = {"2025q1": {"RE": 1000, "ZZ": 500}}
    por.update({t: {"RE": 1000, "ZZ": 0} for t in ("2024q1", "2024q2", "2024q3", "2024q4")})
    r = _analizar(_metricas_codigos(por))
    assert [h.trimestre for h in r["hallazgos"] if h.control == "codigo_cambio"] == ["2025q1"]


def test_trimestre_con_formato_no_valido_es_fallo():
    medidas = _metricas_codigos({"2025Q1": {"RE": 5}})
    hs = _analizar(medidas)["hallazgos"]
    assert [(h.control, h.codigo) for h in hs if h.control == "trimestre_no_valido"] == [("trimestre_no_valido", "2025Q1")]


# --- Claves ----------------------------------------------------------------------------------

def test_primaryid_repetido_nulo_y_huerfano(tmp_path):
    otro = _pid(T6[0], 0)  # existe en el DEMO de 2024q1, pero no en el de 2025q2
    demo_extra = {ULTIMO: [
        {"primaryid": _pid(ULTIMO, 0), "caseid": "c", "age_cod": "YR", "reporter_country": "US", "trimestre": ULTIMO},
        {"primaryid": None, "caseid": "c", "age_cod": "YR", "reporter_country": "US", "trimestre": ULTIMO}]}
    drug_extra = {ULTIMO: [
        {"primaryid": "999999999", "caseid": "c", "role_cod": "PS", "drugname": "x", "trimestre": ULTIMO},
        {"primaryid": otro, "caseid": "c", "role_cod": "PS", "drugname": "x", "trimestre": ULTIMO},
        {"primaryid": None, "caseid": "c", "role_cod": "PS", "drugname": "x", "trimestre": ULTIMO}]}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, demo_extra=demo_extra, drug_extra=drug_extra))
    claves = _por_control(r, "primaryid_demo")
    assert sorted((h.codigo, h.valor, h.trimestre) for h in claves) == [("nulo", 1, ULTIMO), ("repetido", 1, ULTIMO)]
    huerfanos = _por_control(r, "huerfanos")
    assert [(h.tabla, h.trimestre, h.valor, h.severidad) for h in huerfanos] == [("drug", ULTIMO, 3, "fallo")]
    assert all(h.estado == "abierto" for h in claves + huerfanos)


def test_mismo_primaryid_en_dos_trimestres_no_es_repetido(tmp_path):
    fila = {"primaryid": "777", "caseid": "c", "age_cod": "YR", "reporter_country": "US"}
    demo_extra = {T6[0]: [dict(fila, trimestre=T6[0])], T6[1]: [dict(fila, trimestre=T6[1])]}
    drug_extra = {T6[0]: [{"primaryid": "777", "caseid": "c", "role_cod": "PS", "drugname": "x", "trimestre": T6[0]}]}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, demo_extra=demo_extra, drug_extra=drug_extra))
    assert _por_control(r, "primaryid_demo") == [] and _por_control(r, "huerfanos") == []
    assert r["contadores"]["primaryid_demo"]["pasan"] == 12  # dos comprobaciones por trimestre
    assert r["contadores"]["huerfanos"]["evaluados"] == 6


# --- age_cod y trimestres sin clasificar ----------------------------------------------------

def test_age_cod_minusculas_y_espacios_saltan_pero_yr_y_hr_no(tmp_path):
    # Desde la 1.0 HR es un código normalizado (curar_demo.py lo convierte a años).
    edades = ["YR"] * 564 + ["HR"] * 3 + ["yr", " YR", None]
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, edades={T6[4]: edades}))
    hs = _por_control(r, "age_cod_sin_normalizar")
    assert sorted((h.codigo, h.valor, h.trimestre, h.severidad) for h in hs) == [
        (" YR", 1, T6[4], "fallo"), ("yr", 1, T6[4], "fallo")]
    assert all(h.tabla == "demo" and h.columna == "age_cod" and h.sentido == "ninguno" for h in hs)


def test_age_cod_normalizados_y_nulo_no_saltan(tmp_path):
    edades = ["YR", "DEC", "MON", "WK", "DY", None] * 95
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, edades={T6[0]: edades}))
    assert _por_control(r, "age_cod_sin_normalizar") == []


def test_trimestre_futuro_sin_clasificar(tmp_path):
    trimestres = T6 + ["2025q3", "2026q1"]
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, trimestres=trimestres))
    hs = _por_control(r, "trimestre_sin_clasificar")
    assert [(h.trimestre, h.severidad) for h in hs] == [("2026q1", "fallo")]
    assert r["contadores"]["trimestre_sin_clasificar"]["evaluados"] == 2  # 2025q3 (clasificado) y 2026q1


def test_trimestre_de_raw_sin_clasificar_aunque_no_este_en_bronce(tmp_path):
    r = _controlar(tmp_path, trimestres_raw=T6 + ["2026q2"])
    assert [h.trimestre for h in _por_control(r, "trimestre_sin_clasificar")] == ["2026q2"]


def test_sin_trimestres_nuevos_no_hay_nada_sin_clasificar(tmp_path):
    assert _por_control(_controlar(tmp_path), "trimestre_sin_clasificar") == []


# --- raw frente a bronce -------------------------------------------------------------------------

def _filas_raw(r):
    return {(tabla, t): n for tabla, m in r["medidas"]["bronce"].items() for t, n in m["filas"].items()}


def test_filas_raw_igual_a_bronce_no_salta(tmp_path):
    mundo = _mundo(tmp_path)
    filas = _filas_raw(_controlar(tmp_path, mundo=mundo))
    r = _controlar(tmp_path, mundo=mundo, filas_raw=filas)
    assert _por_control(r, "filas_raw_bronce") == []
    assert r["contadores"]["filas_raw_bronce"] == {"evaluados": 12, "pasan": 12, "sin_historial": 0,
                                                   "bajo_suelo": 0, "hallazgos": 0, "aceptados": 0}


def test_filas_raw_distintas_de_bronce_salta(tmp_path):
    mundo = _mundo(tmp_path)
    filas = _filas_raw(_controlar(tmp_path, mundo=mundo))
    filas[("drug", T6[2])] += 1
    r = _controlar(tmp_path, mundo=mundo, filas_raw=filas)
    hs = _por_control(r, "filas_raw_bronce")
    assert [(h.tabla, h.trimestre, h.codigo, h.valor, h.referencia, h.severidad)
            for h in hs] == [("drug", T6[2], "distinto", 570, 571, "fallo")]


def test_combinacion_que_solo_existe_en_un_lado_es_fallo(tmp_path):
    mundo = _mundo(tmp_path)
    filas = _filas_raw(_controlar(tmp_path, mundo=mundo))
    del filas[("demo", T6[0])]
    filas[("demo", "2026q3")] = 10
    r = _controlar(tmp_path, mundo=mundo, filas_raw=filas)
    assert sorted((h.trimestre, h.codigo) for h in _por_control(r, "filas_raw_bronce")) == [
        (T6[0], "solo_bronce"), ("2026q3", "solo_raw")]


def test_raw_sin_filas_por_linea_excedida_no_compara(tmp_path):
    mundo = _mundo(tmp_path)
    filas = _filas_raw(_controlar(tmp_path, mundo=mundo))
    filas[("demo", T6[0])] = None
    assert _por_control(_controlar(tmp_path, mundo=mundo, filas_raw=filas), "filas_raw_bronce") == []


def test_filas_cambio_es_un_aviso(tmp_path):
    paises = {ULTIMO: ["US"] * 300 + ["ES"] * 150 + ["DE"] * 120 + ["US"] * 700}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, paises=paises))
    hs = _por_control(r, "filas_cambio")
    assert {(h.tabla, h.severidad, h.sentido) for h in hs} == {("demo", "aviso", "sube"), ("drug", "aviso", "sube")}


# --- Aceptaciones (C6) -------------------------------------------------------------------------------

def _acept(codigo="ES", sentido="cae", trimestres=(ULTIMO,), **kw):
    a = {"control": "codigo_cambio", "tabla": "demo", "columna": "reporter_country", "codigo": codigo,
         "trimestres": list(trimestres), "sentido": sentido, "clase": "A",
         "motivo": "recodificación de la FDA", "evidencia": "diagnóstico del paso 3",
         "referencia": "docs/criterio.md"}
    a.update(kw)
    return a


def _es_a_eu(tmp_path):
    return _mundo(tmp_path, paises={ULTIMO: ["US"] * 300 + ["EU"] * 150 + ["DE"] * 120})


def test_aceptacion_exacta_deja_el_hallazgo_aceptado_con_su_clase(tmp_path):
    aceptados = [_acept("ES", "cae"), _acept("EU", "sube")]
    r = _controlar(tmp_path, mundo=_es_a_eu(tmp_path), aceptados=aceptados)
    hs = _por_control(r, "codigo_cambio")
    assert [(h.estado, h.clase, h.referencia_aceptacion) for h in hs] == [("aceptado", "A", "docs/criterio.md")] * 2
    assert _por_control(r, "aceptacion_sin_uso") == []
    assert r["contadores"]["codigo_cambio"]["aceptados"] == 2


def test_aceptacion_de_otro_trimestre_o_de_otro_sentido_no_casa(tmp_path):
    aceptados = [_acept("ES", "cae", trimestres=[T6[4]]), _acept("EU", "cae")]
    r = _controlar(tmp_path, mundo=_es_a_eu(tmp_path), aceptados=aceptados)
    assert [h.estado for h in _por_control(r, "codigo_cambio")] == ["abierto", "abierto"]
    sin_uso = _por_control(r, "aceptacion_sin_uso")
    assert sorted((h.codigo, h.trimestre) for h in sin_uso) == [("ES", T6[4]), ("EU", ULTIMO)]
    assert all(h.severidad == "aviso" for h in sin_uso)


def test_aceptacion_con_otro_codigo_o_columna_no_casa(tmp_path):
    aceptados = [_acept("ES", "cae", columna="role_cod"), _acept("DE", "cae"), _acept("EU", "sube", tabla="drug")]
    r = _controlar(tmp_path, mundo=_es_a_eu(tmp_path), aceptados=aceptados)
    assert [h.estado for h in _por_control(r, "codigo_cambio")] == ["abierto", "abierto"]
    assert len(_por_control(r, "aceptacion_sin_uso")) == 3


def test_una_aceptacion_con_varios_trimestres_avisa_de_los_que_no_usa(tmp_path):
    aceptados = [_acept("ES", "cae", trimestres=[T6[4], ULTIMO]), _acept("EU", "sube")]
    r = _controlar(tmp_path, mundo=_es_a_eu(tmp_path), aceptados=aceptados)
    assert [h.estado for h in _por_control(r, "codigo_cambio")] == ["aceptado", "aceptado"]
    assert [(h.codigo, h.trimestre) for h in _por_control(r, "aceptacion_sin_uso")] == [("ES", T6[4])]


def test_las_aceptaciones_solo_cubren_fallos(tmp_path):
    paises = {ULTIMO: ["US"] * 300 + ["ES"] * 60 + ["XX"] * 90 + ["DE"] * 120}  # ES cae 60 %: aviso
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, paises=paises), aceptados=[_acept("ES", "cae")])
    assert [(h.severidad, h.estado) for h in _por_control(r, "codigo_cambio")] == [("aviso", "abierto")]
    assert len(_por_control(r, "aceptacion_sin_uso")) == 1


def test_modo_sin_aceptados_las_ignora_todas(tmp_path):
    aceptados = [_acept("ES", "cae"), _acept("EU", "sube"), _acept("ZZ", "cae")]
    r = _controlar(tmp_path, mundo=_es_a_eu(tmp_path), aceptados=aceptados, sin_aceptados=True)
    assert [h.estado for h in _por_control(r, "codigo_cambio")] == ["abierto", "abierto"]
    assert _por_control(r, "aceptacion_sin_uso") == []
    assert r["contadores"]["codigo_cambio"]["aceptados"] == 0


def test_aceptar_una_vez_no_acepta_otro_hallazgo_del_mismo_trimestre(tmp_path):
    r = _controlar(tmp_path, mundo=_es_a_eu(tmp_path), aceptados=[_acept("ES", "cae")])
    estados = {h.codigo: h.estado for h in _por_control(r, "codigo_cambio")}
    assert estados == {"ES": "aceptado", "EU": "abierto"}


def test_aplicar_aceptaciones_no_toca_un_hallazgo_ya_aceptado_ni_avisos():
    fallo = ct.Hallazgo("age_cod_sin_normalizar", "fallo", tabla="demo", columna="age_cod", codigo="HR",
                        trimestre="2025q1", valor=3)
    aviso = ct.Hallazgo("nulos_cambio", "aviso", tabla="demo", columna="age_cod", codigo="HR", trimestre="2025q1")
    a = _acept("HR", "ninguno", trimestres=["2025q1", "2025q2"], control="age_cod_sin_normalizar", columna="age_cod")
    r = ct.aplicar_aceptaciones([fallo, aviso], [a])
    assert fallo.estado == "aceptado" and aviso.estado == "abierto"
    assert [(h.control, h.trimestre) for h in r if h.control == "aceptacion_sin_uso"] == [("aceptacion_sin_uso", "2025q2")]


# --- Solo lectura, memoria, textos y código --------------------------------------------------------------

def test_las_versiones_delta_antes_y_despues_son_iguales_y_no_se_escribe(tmp_path):
    mundo = _mundo(tmp_path)
    antes = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in tmp_path.rglob("*") if p.is_file()}
    r = _controlar(tmp_path, mundo=mundo)
    despues = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in tmp_path.rglob("*") if p.is_file()}
    assert antes == despues
    assert set(r["versiones"]) == {"bronce/demo", "bronce/drug", "bronce/deleted", "plata/demo_curado"}
    assert all(v["antes"] == v["despues"] == 0 for v in r["versiones"].values())


def test_la_version_se_fija_al_empezar(tmp_path):
    bronce, plata = _mundo(tmp_path)
    r = _controlar(tmp_path, mundo=(bronce, plata))
    assert r["versiones"]["bronce/demo"]["antes"] == 0
    write_deltalake(str(bronce / "demo"), pa.Table.from_pylist([], ESQ_DEMO), mode="append")
    assert ct.version_delta(bronce / "demo") == 1


def test_tabla_inexistente_o_sin_columnas_da_error_propio(tmp_path):
    with pytest.raises(ct.ErrorControles):
        ct.controlar_delta(tmp_path / "no", tmp_path / "no", _parametros(), tablas=["demo"])
    bronce, plata = _mundo(tmp_path)
    write_deltalake(str(bronce / "demo"), pa.table({"primaryid": ["1"], "trimestre": ["2025q1"]}), mode="overwrite",
                    schema_mode="overwrite")
    with pytest.raises(ct.ErrorControles):
        ct.controlar_delta(bronce, plata, _parametros(), tablas=["demo", "drug"])


def test_tope_de_memoria_lanza_la_excepcion_propia(tmp_path, monkeypatch):
    mundo = _mundo(tmp_path)
    monkeypatch.setattr(ct, "pico_memoria_gb", lambda: 99.0)
    with pytest.raises(ct.TopeMemoriaSuperado):
        _controlar(tmp_path, mundo=mundo)
    assert issubclass(ct.TopeMemoriaSuperado, ct.ErrorControles)


def test_lotes_pequenos_dan_las_mismas_metricas(tmp_path):
    mundo = _mundo(tmp_path)
    grande = ct.medir_delta(*mundo, ["demo", "drug"], _parametros())
    pequeno = ct.medir_delta(*mundo, ["demo", "drug"], _parametros(filas_lote=7))
    assert grande["bronce"] == pequeno["bronce"] and grande["plata_age_cod"] == pequeno["plata_age_cod"]


def test_el_modulo_no_contiene_los_literales_de_los_paises():
    arbol = ast.parse((Path(ct.__file__)).read_text(encoding="utf-8"))
    literales = [n.value for n in ast.walk(arbol) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    assert "ES" not in literales and "EU" not in literales


def test_los_textos_no_hablan_de_senales_ni_de_incidencia_ni_de_casos(tmp_path):
    paises = {ULTIMO: ["US"] * 300 + [None] * 100 + ["EU"] * 50 + ["DE"] * 120}
    edades = {T6[4]: ["ZZ"] * 570}
    drug_extra = {ULTIMO: [{"primaryid": "9", "caseid": "c", "role_cod": "PS", "drugname": "x", "trimestre": ULTIMO}]}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, paises=paises, edades=edades, drug_extra=drug_extra),
                   filas_raw={("demo", T6[0]): 1}, aceptados=[_acept("QQ", "cae")], trimestres_raw=["2026q4"])
    controles = {h.control for h in r["hallazgos"]}
    assert {"codigo_cambio", "age_cod_sin_normalizar", "huerfanos", "filas_raw_bronce",
            "aceptacion_sin_uso", "trimestre_sin_clasificar"} <= controles
    prohibidas = re.compile(r"se[ñn]al|incidencia|\bcasos?\b", re.IGNORECASE)
    for h in r["hallazgos"]:
        texto = ct.texto_hallazgo(h)
        assert texto and not prohibidas.search(texto), texto
    ejemplo = [h for h in r["hallazgos"] if h.control == "codigo_cambio"][0]
    assert ct.texto_hallazgo(ejemplo).startswith("cambio en el número de notificaciones con el código")


def test_las_cadenas_de_los_datos_se_escapan_y_se_cortan():
    assert ct.limpiar_texto("a\x00b\u202ec\n") == "a\\x00b\\u202ec\\n"
    assert ct.limpiar_texto("café ñ") == "café ñ"  # lo imprimible queda como está
    largo = ct.limpiar_texto("x" * 500)
    assert len(largo) == ct.MAX_ETIQUETA and re.fullmatch(r"x+…#[0-9a-f]{8}", largo)
    h = ct.Hallazgo("codigo_cambio", "fallo", tabla="demo", columna="c", codigo="a\x07" + "z" * 200, valor=1, referencia=2)
    texto = ct.texto_hallazgo(h)
    assert "\x07" not in texto and "\\x07" in texto and len(texto) < 400


def test_clave_valor_categorias():
    assert ct.clave_valor(None) == "(nulo)"
    assert [ct.clave_valor(v) for v in ("", " ", "\t\x00 ")] == ["(vacío)"] * 3
    assert [ct.clave_valor(v) for v in (" es", "ES ", "yr")] == [" es", "ES ", "yr"]


def test_la_salida_completa_cuenta_evaluados_pasan_y_el_resto(tmp_path):
    r = _controlar(tmp_path, mundo=_es_a_eu(tmp_path))
    c = r["contadores"]["codigo_cambio"]
    assert set(c) == set(ct.CLAVES_CONTADOR)
    assert c["evaluados"] == c["pasan"] + c["bajo_suelo"] + c["hallazgos"]
    assert c["hallazgos"] == 2


def test_dos_valores_distintos_nunca_dan_la_misma_etiqueta():
    valores = ["ES", "ES\x00", "ES\\x00", "ES ", " ES", "es", "ES\u202e", "ES\u200b", "E\x00S", "ES\n",
               "ES\r", "ES\t", "\\", "\\\\", "\x00", "\\x00", "\U0001F600", "x" * 100, "x" * 100 + "y",
               "x" * 59 + "y", "x" * 59 + "z", "x" * 61, "x" * 62]
    etiquetas = [ct.etiqueta_codigo(v) for v in valores]
    assert len(set(etiquetas)) == len(valores)
    assert all(len(e) <= ct.MAX_ETIQUETA for e in etiquetas)


def test_el_corte_no_hace_colisionar_valores_que_solo_difieren_despues_del_limite():
    a, b = "A" * 80 + "1", "A" * 80 + "2"
    assert ct.etiqueta_codigo(a) != ct.etiqueta_codigo(b)
    assert ct.etiqueta_codigo(a) == ct.etiqueta_codigo(a)


def test_los_codigos_normales_y_las_28_aceptaciones_no_cambian_de_etiqueta():
    for a in config.CONTROLES_ACEPTADOS:
        assert ct.etiqueta_codigo(a["codigo"]) == a["codigo"], a["codigo"]
    assert ct.etiqueta_codigo("COUNTRY NOT SPECIFIED") == "COUNTRY NOT SPECIFIED"


def test_una_aceptacion_de_es_no_cubre_es_con_un_caracter_no_imprimible():
    fallo = ct.Hallazgo("codigo_cambio", "fallo", tabla="demo", columna="reporter_country",
                        codigo=ct.etiqueta_codigo("ES\x00"), trimestre="2025q3", sentido="cae", valor=0, referencia=9)
    a = {"control": "codigo_cambio", "tabla": "demo", "columna": "reporter_country", "codigo": "ES",
         "trimestres": ["2025q3"], "sentido": "cae", "clase": "A", "motivo": "m", "evidencia": "e", "referencia": "r"}
    r = ct.aplicar_aceptaciones([fallo], [a])
    assert fallo.estado == "abierto"
    assert [h.control for h in r] == ["codigo_cambio", "aceptacion_sin_uso"]


def test_los_codigos_con_caracteres_no_imprimibles_dan_hallazgos_distintos(tmp_path):
    base = {t: ["US"] * 300 + ["ES"] * 150 + ["DE"] * 120 for t in T6}
    paises = {**base, ULTIMO: ["US"] * 300 + ["ES\x00"] * 75 + ["ES\u200b"] * 75 + ["DE"] * 120}
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, paises=paises), aceptados=[
        {"control": "codigo_cambio", "tabla": "demo", "columna": "reporter_country", "codigo": "ES",
         "trimestres": [ULTIMO], "sentido": "cae", "clase": "A", "motivo": "m", "evidencia": "e", "referencia": "r"}])
    etiquetas = {e["codigo"] for e in r["evaluaciones"] if e["control"] == "codigo_cambio" and e["trimestre"] == ULTIMO}
    assert {"ES", "ES\\x00", "ES\\u200b"} <= etiquetas


# --- Casos eliminados y edad sin unidad (1.0) ------------------------------------------------

def _fila_demo(caseid, trimestre, **kw):
    return {"primaryid": f"p{caseid}{trimestre}", "caseid": caseid, "age_cod": "YR", "age": None,
            "reporter_country": "US", "trimestre": trimestre, **kw}


def _sumas_de(raw, tmp_path):
    return _escribir_sumas(raw, tmp_path / "sumas.sha256")


def test_deleted_fichero_por_trimestre_pasa_con_un_fichero_por_trimestre(raw, tmp_path):
    r = ct.controlar_raw(raw, _sumas_de(raw, tmp_path), CABECERAS)
    assert _controles(r["hallazgos"]) == []
    assert r["evaluados"]["deleted_fichero_por_trimestre"] == 3


def test_deleted_fichero_por_trimestre_sin_fichero_es_fallo(raw, tmp_path):
    _crear_trimestre(raw, "2025q3", eliminados=False)
    r = ct.controlar_raw(raw, _sumas_de(raw, tmp_path), CABECERAS)
    (h,) = [h for h in r["hallazgos"] if h.control == "deleted_fichero_por_trimestre"]
    assert (h.severidad, h.trimestre, h.codigo, h.valor) == ("fallo", "2025q3", "falta", 0)
    assert r["evaluados"]["deleted_fichero_por_trimestre"] == 4  # 2024q4 a 2025q3


def test_deleted_fichero_por_trimestre_con_dos_ficheros_es_fallo(raw, tmp_path):
    (raw / "faers_ascii_2025q1" / "DELETED").mkdir()
    (raw / "faers_ascii_2025q1" / "DELETED" / "ADR25Q1DeletedCases.txt").write_bytes(b"1\n")
    r = ct.controlar_raw(raw, _sumas_de(raw, tmp_path), CABECERAS)
    (h,) = [h for h in r["hallazgos"] if h.control == "deleted_fichero_por_trimestre"]
    assert (h.severidad, h.trimestre, h.codigo, h.valor) == ("fallo", "2025q1", "repetido", 2)


def test_deleted_fichero_por_trimestre_con_nombre_desconocido_es_fallo(tmp_path):
    solo = tmp_path / "raw2"
    solo.mkdir()
    _crear_trimestre(solo, "2025q2", eliminados=False)
    d = solo / "faers_ascii_2025q2" / "DELETED"
    d.mkdir()
    (d / "lista.txt").write_bytes(b"1\n")
    r = ct.controlar_raw(solo, _escribir_sumas(solo, tmp_path / "sumas2.sha256"), CABECERAS)
    (h,) = [h for h in r["hallazgos"] if h.control == "deleted_fichero_por_trimestre"]
    assert (h.severidad, h.codigo, h.valor) == ("fallo", "formato_desconocido", "lista.txt")


def test_deleted_id_invalido_es_fallo_por_trimestre_de_la_lista(tmp_path):
    mundo = _mundo(tmp_path, eliminados=[("1234567", T6[0]), (None, T6[0]), (None, T6[0]), (None, T6[2]),
                                         ("7654321", T6[2])])
    r = _controlar(tmp_path, mundo=mundo)
    hs = _por_control(r, "deleted_id_invalido")
    assert sorted((h.trimestre, h.valor, h.severidad, h.tabla) for h in hs) == [
        (T6[0], 2, "fallo", "deleted"), (T6[2], 1, "fallo", "deleted")]
    c = r["contadores"]["deleted_id_invalido"]
    assert (c["evaluados"], c["pasan"], c["hallazgos"]) == (2, 0, 2)


def test_deleted_id_valido_no_salta_y_evalua_cada_trimestre_de_lista(tmp_path):
    mundo = _mundo(tmp_path, eliminados=[("1234567", T6[0]), ("7654321", T6[1])])
    r = _controlar(tmp_path, mundo=mundo)
    assert _por_control(r, "deleted_id_invalido") == []
    c = r["contadores"]["deleted_id_invalido"]
    assert (c["evaluados"], c["pasan"]) == (2, 2)


def test_eliminado_reaparecido_es_solo_aviso_y_se_cuenta_por_su_primera_lista(tmp_path):
    ids = {"r": "100", "ant": "200", "igual": "300", "recortado": "400", "lista2": "500"}
    demo_extra = {
        T6[3]: [_fila_demo(ids["r"], T6[3]),                      # DEMO posterior a su lista (T6[1]): reaparece
                _fila_demo(ids["igual"], T6[3]),                  # mismo trimestre que su lista: no
                _fila_demo(" 400\t", T6[4]),                      # con espacio y tabulador: se recorta
                _fila_demo(ids["lista2"], T6[3])],                # en dos listas (T6[2] y T6[5]): cuenta por la primera
        T6[0]: [_fila_demo(ids["ant"], T6[0])]}                   # DEMO anterior a su lista: no
    eliminados = [(ids["r"], T6[1]), (ids["ant"], T6[2]), (ids["igual"], T6[3]), (ids["recortado"], T6[2]),
                  (ids["lista2"], T6[2]), (ids["lista2"], T6[5])]
    mundo = _mundo(tmp_path, demo_extra=demo_extra, eliminados=eliminados)
    r = _controlar(tmp_path, mundo=mundo)
    hs = _por_control(r, "eliminado_reaparecido")
    assert sorted((h.trimestre, h.valor, h.severidad) for h in hs) == [(T6[1], 1, "aviso"), (T6[2], 2, "aviso")]
    assert r["medidas"]["eliminados"]["reaparecidos"] == {T6[1]: 1, T6[2]: 2}
    assert r["medidas"]["eliminados"]["caseid_distintos"] == 5
    assert r["medidas"]["eliminados"]["caseid_con_demo"] == 5
    assert not [h for h in r["hallazgos"] if h.severidad == "fallo"]  # un aviso no para el pipeline


def test_eliminados_sin_demo_no_son_reaparecidos(tmp_path):
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, eliminados=[("999", T6[1])]))
    assert _por_control(r, "eliminado_reaparecido") == []
    assert r["medidas"]["eliminados"]["caseid_con_demo"] == 0


def test_age_sin_unidad_cuenta_la_edad_informada_sin_age_cod_y_solo_avisa(tmp_path):
    plata_extra = [
        _fila_demo("a1", T6[2], age="5", age_cod=None),       # informada y sin unidad: cuenta
        _fila_demo("a2", T6[2], age="40", age_cod=None),      # también
        _fila_demo("a3", T6[2], age="  ", age_cod=None),      # solo espacios: no está informada
        _fila_demo("a4", T6[2], age=None, age_cod=None),      # nulo de verdad: no cuenta
        _fila_demo("a5", T6[2], age="5", age_cod="YR"),       # con unidad: no cuenta
        _fila_demo("a6", T6[4], age="1", age_cod=None)]
    r = _controlar(tmp_path, mundo=_mundo(tmp_path, plata_extra=plata_extra))
    hs = _por_control(r, "age_sin_unidad")
    assert sorted((h.trimestre, h.valor, h.severidad, h.columna) for h in hs) == [
        (T6[2], 2, "aviso", "age_cod"), (T6[4], 1, "aviso", "age_cod")]
    assert r["medidas"]["plata_age_sin_unidad"] == {T6[2]: 2, T6[4]: 1}
    c = r["contadores"]["age_sin_unidad"]
    assert (c["evaluados"], c["pasan"], c["hallazgos"]) == (len(T6), len(T6) - 2, 2)


def test_los_textos_de_los_controles_nuevos_no_hablan_de_senales_ni_de_incidencia_ni_de_casos(tmp_path):
    prohibidas = re.compile(r"se[ñn]al|incidencia|\bcasos?\b", re.IGNORECASE)
    hs = [ct.Hallazgo("deleted_fichero_por_trimestre", "fallo", trimestre="2025q1", codigo="falta", valor=0,
                      referencia="1 fichero con un formato de nombre conocido"),
          ct.Hallazgo("deleted_id_invalido", "fallo", tabla="deleted", columna="caseid", valor=2, referencia=0),
          ct.Hallazgo("eliminado_reaparecido", "aviso", tabla="deleted", columna="caseid", valor=3, referencia=0),
          ct.Hallazgo("age_sin_unidad", "aviso", tabla="demo", columna="age_cod", valor=33, referencia=0)]
    for h in hs:
        texto = ct.texto_hallazgo(h)
        assert str(h.valor) in texto and not prohibidas.search(texto), texto


def test_sin_la_tabla_deleted_los_controles_dan_error_propio(tmp_path):
    bronce, plata = _mundo(tmp_path)
    import shutil
    shutil.rmtree(bronce / "deleted")
    with pytest.raises(ct.ErrorControles, match="deleted"):
        ct.controlar_delta(bronce, plata, _parametros(), tablas=["demo", "drug"])


# ── Principio activo (1.1): pa_cobertura_ps y pa_diccionario ──────────────────

ESQ_DRUG_CURADO = pa.schema([("primaryid", pa.string()), ("rol", pa.string()),
                             ("principio_activo", pa.string()), ("trimestre", pa.string())])


def _drug_curado(plata, filas, ej=None):
    """filas: (trimestre, rol, con_pa); se escribe plata/drug_curado, con sello si se da ej."""
    datos = [{"primaryid": f"p{i}", "rol": rol, "principio_activo": "aspirina" if con else None,
              "trimestre": t} for i, (t, rol, con) in enumerate(filas)]
    props = ej.commit_properties() if ej is not None else None
    write_deltalake(str(plata / "drug_curado"), pa.Table.from_pylist(datos, ESQ_DRUG_CURADO),
                    commit_properties=props)


def _filas_ps(t, con, sin):
    return [(t, "PS", True)] * con + [(t, "PS", False)] * sin


def _sin_dic(**kw):
    return _parametros(equivalencias="", **kw)


def test_pa_cobertura_ps_fallo_global_y_aviso_por_trimestre(tmp_path):
    bronce, plata = _mundo(tmp_path)
    # 2025q1: 90 %; 2025q2: 100 %; los SS no cuentan: global 190/200 = 95 % (justo en el mínimo).
    _drug_curado(plata, _filas_ps(T6[4], 90, 10) + _filas_ps(T6[5], 100, 0) + [(T6[5], "SS", False)] * 50)
    r = ct.controlar_delta(bronce, plata, _sin_dic(), tablas=["demo", "drug"])
    hs = _por_control(r, "pa_cobertura_ps")
    assert [(h.trimestre, h.severidad) for h in hs] == [(T6[4], "aviso")]
    assert r["medidas"]["plata_cobertura_ps"] == {T6[4]: {"ps": 100, "con_pa": 90}, T6[5]: {"ps": 100, "con_pa": 100}}
    c = r["contadores"]["pa_cobertura_ps"]
    assert (c["evaluados"], c["pasan"], c["hallazgos"]) == (3, 2, 1)


def test_pa_cobertura_ps_por_debajo_del_minimo_es_fallo_global(tmp_path):
    bronce, plata = _mundo(tmp_path)
    _drug_curado(plata, _filas_ps(T6[4], 94, 6) + _filas_ps(T6[5], 94, 6))
    r = ct.controlar_delta(bronce, plata, _sin_dic(), tablas=["demo", "drug"])
    hs = _por_control(r, "pa_cobertura_ps")
    globales = [h for h in hs if h.severidad == "fallo"]
    assert len(globales) == 1 and globales[0].codigo == "global" and globales[0].valor == 0.94
    assert len(hs) == 3 and {h.severidad for h in hs} == {"fallo", "aviso"}
    assert ct._fallos_abiertos(r["hallazgos"])


def test_pa_cobertura_ps_en_el_minimo_exacto_pasa(tmp_path):
    bronce, plata = _mundo(tmp_path)
    _drug_curado(plata, _filas_ps(T6[5], 95, 5))
    r = ct.controlar_delta(bronce, plata, _sin_dic(), tablas=["demo", "drug"])
    assert _por_control(r, "pa_cobertura_ps") == []


def test_pa_cobertura_ps_sin_drug_curado_no_se_evalua(tmp_path):
    r = _controlar(tmp_path, params=_sin_dic())
    assert r["medidas"]["plata_cobertura_ps"] is None
    assert "pa_cobertura_ps" not in r["contadores"]


def test_pa_cobertura_ps_sin_las_columnas_da_error_propio(tmp_path):
    bronce, plata = _mundo(tmp_path)
    write_deltalake(str(plata / "drug_curado"), pa.table({"primaryid": ["1"], "trimestre": [T6[5]]}))
    with pytest.raises(ct.ErrorControles):
        ct.controlar_delta(bronce, plata, _sin_dic(), tablas=["demo", "drug"])


def _diccionario_real(tmp_path):
    import shutil
    destino = tmp_path / "eq"
    shutil.copytree(Path(config.RXNORM_EQUIVALENCIAS), destino)
    return destino


def test_pa_diccionario_integro_y_con_el_mismo_sello_pasa(tmp_path):
    from src import sello as sello_mod
    bronce, plata = _mundo(tmp_path)
    d = _diccionario_real(tmp_path)
    ej = sello_mod.Ejecucion("20261201-0123abcd", "lanzador", None, None, "curacion",
                             Path(config.RAIZ_REPO) / "src" / "curacion" / "curar_drug.py",
                             base=tmp_path)
    ej.anotar_equivalencias(d)
    _drug_curado(plata, _filas_ps(T6[5], 100, 0), ej)
    r = ct.controlar_delta(bronce, plata, _parametros(equivalencias=str(d)), tablas=["demo", "drug"])
    assert _por_control(r, "pa_diccionario") == []
    assert r["medidas"]["diccionario"]["sello"] == "igual"
    assert r["contadores"]["pa_diccionario"]["pasan"] == 1


def test_pa_diccionario_cambiado_tras_sellar_es_fallo(tmp_path):
    from src import sello as sello_mod
    bronce, plata = _mundo(tmp_path)
    d = _diccionario_real(tmp_path)
    ej = sello_mod.Ejecucion("20261201-0123abcd", "lanzador", None, None, "curacion",
                             Path(config.RAIZ_REPO) / "src" / "curacion" / "curar_drug.py",
                             base=tmp_path)
    ej.anotar_equivalencias(d)
    _drug_curado(plata, _filas_ps(T6[5], 100, 0), ej)
    meta = json.loads((d / "meta.json").read_text())
    meta["fecha"] = "2000-01-01"  # otro meta.json: otra huella, aunque los ficheros no cambien
    (d / "meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True))
    r = ct.controlar_delta(bronce, plata, _parametros(equivalencias=str(d)), tablas=["demo", "drug"])
    hs = _por_control(r, "pa_diccionario")
    assert [(h.codigo, h.severidad) for h in hs] == [("sello_distinto", "fallo")]


def test_pa_diccionario_con_un_fichero_alterado_falla_la_integridad(tmp_path):
    bronce, plata = _mundo(tmp_path)
    d = _diccionario_real(tmp_path)
    with open(d / "unidades.tsv", "a", encoding="utf-8") as f:
        f.write("999\tintruso\n")
    r = ct.controlar_delta(bronce, plata, _parametros(equivalencias=str(d)), tablas=["demo", "drug"])
    hs = _por_control(r, "pa_diccionario")
    assert [(h.codigo, h.severidad) for h in hs] == [("integridad", "fallo")]
    assert str(tmp_path) not in ct.texto_hallazgo(hs[0])


def test_pa_diccionario_sin_sello_de_equivalencias_solo_avisa(tmp_path):
    bronce, plata = _mundo(tmp_path)
    _drug_curado(plata, _filas_ps(T6[5], 100, 0))
    r = ct.controlar_delta(bronce, plata, _parametros(equivalencias=str(_diccionario_real(tmp_path))),
                           tablas=["demo", "drug"])
    assert [(h.codigo, h.severidad) for h in _por_control(r, "pa_diccionario")] == [("sin_sello", "aviso")]
