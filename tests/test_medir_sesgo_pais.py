"""Pruebas de src/analisis/medir_sesgo_pais.py (tarea 1.12).

Los valores esperados están calculados a mano, en el comentario de cada prueba o
en el de los datos sintéticos. Los intervalos de Wilson y de Newcombe se fijan
también con los ejemplos publicados de Newcombe (1998a, tabla I; 1998b, tabla II).
"""
import ast
import hashlib
import json
import math
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pytest
from deltalake import CommitProperties, write_deltalake

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import config, sello  # noqa: E402
from src.analisis import medir_sesgo_pais as m  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
SHA = "d" * 40
EJECUCION = "20261225-52ba678c"


# ── Wilson (1927), Newcombe (1998a, método 3) ────────────────────────────────

def test_wilson_a_mano_y_casos_limite():
    z2 = m.Z95 ** 2
    # 0/10: el límite inferior es 0 y el superior z²/(n + z²) = 3,8415/13,8415.
    li, ls = m.wilson(0, 10)
    assert li == 0.0
    assert ls == pytest.approx(z2 / (10 + z2), abs=1e-12)
    assert ls == pytest.approx(0.277533, abs=1e-6)
    # 10/10: simétrico; el inferior es n/(n + z²) = 10/13,8415.
    li, ls = m.wilson(10, 10)
    assert li == pytest.approx(10 / (10 + z2), abs=1e-12)
    assert ls == 1.0
    # 5/10: centro 0,5 y semiamplitud z/(1 + z²/n)·√(p(1−p)/n + z²/(4n²)) = 0,263405.
    li, ls = m.wilson(5, 10)
    semi = m.Z95 / (1 + z2 / 10) * math.sqrt(0.025 + z2 / 400)
    assert (li, ls) == (pytest.approx(0.5 - semi, abs=1e-12), pytest.approx(0.5 + semi, abs=1e-12))
    assert (li, ls) == (pytest.approx(0.236593, abs=1e-6), pytest.approx(0.763407, abs=1e-6))
    # n = 0: no hay proporción.
    assert m.wilson(0, 0) is None


@pytest.mark.parametrize("x, n, li, ls", [
    (81, 263, 0.2553, 0.3662),
    (15, 148, 0.0624, 0.1605),
    (0, 20, 0.0000, 0.1611),
    (1, 29, 0.0061, 0.1718),
])
def test_wilson_cuadra_con_newcombe_1998a(x, n, li, ls):
    obtenido = m.wilson(x, n)
    assert obtenido[0] == pytest.approx(li, abs=5e-5)
    assert obtenido[1] == pytest.approx(ls, abs=5e-5)


def test_wilson_tabla_muy_desequilibrada():
    # 1 de 1.000.000: el límite inferior es positivo y muy pequeño, nunca negativo.
    li, ls = m.wilson(1, 1_000_000)
    assert 0 < li < 1e-6 < ls < 1e-5


# ── Newcombe (1998b, método 10) ──────────────────────────────────────────────

def test_newcombe_a_mano_con_casillas_a_cero():
    # 0/10 − 0/20: d = 0; L = −u2 = −z²/(20 + z²); U = u1 = z²/(10 + z²).
    z2 = m.Z95 ** 2
    li, ls = m.newcombe(0, 10, 0, 20)
    assert li == pytest.approx(-z2 / (20 + z2), abs=1e-12)
    assert ls == pytest.approx(z2 / (10 + z2), abs=1e-12)
    assert (li, ls) == (pytest.approx(-0.1611, abs=5e-5), pytest.approx(0.2775, abs=5e-5))


@pytest.mark.parametrize("x1, n1, x2, n2, li, ls", [
    (56, 70, 48, 80, 0.0524, 0.3339),   # ejemplo (a)
    (9, 10, 3, 10, 0.1705, 0.8090),     # ejemplo (b)
    (0, 10, 0, 10, -0.2775, 0.2775),    # ejemplo (f)
])
def test_newcombe_cuadra_con_newcombe_1998b(x1, n1, x2, n2, li, ls):
    obtenido = m.newcombe(x1, n1, x2, n2)
    assert obtenido[0] == pytest.approx(li, abs=5e-5)
    assert obtenido[1] == pytest.approx(ls, abs=5e-5)


def test_newcombe_definicion_con_wilson():
    # L = d − √((p1 − l1)² + (u2 − p2)²); U = d + √((u1 − p1)² + (p2 − l2)²).
    l1, u1 = m.wilson(7, 9)
    l2, u2 = m.wilson(2, 11)
    p1, p2 = 7 / 9, 2 / 11
    li, ls = m.newcombe(7, 9, 2, 11)
    assert li == pytest.approx(p1 - p2 - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2), abs=1e-12)
    assert ls == pytest.approx(p1 - p2 + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2), abs=1e-12)
    assert m.newcombe(1, 0, 1, 2) is None


def test_diferencia_en_puntos_porcentuales():
    d = m.diferencia(5, 6, 3, 9)
    assert d["dif_pp"] == pytest.approx(100 * (5 / 6 - 3 / 9))  # 50 pp
    li, ls = m.newcombe(5, 6, 3, 9)
    assert d["ic95_pp"] == [pytest.approx(100 * li), pytest.approx(100 * ls)]
    assert m.diferencia(0, 0, 1, 2) == {"dif_pp": None, "ic95_pp": None}


# ── Mantel-Haenszel con la varianza de Greenland y Robins (1985) ─────────────

def test_mh_dos_estratos_a_mano():
    # Estrato 1: 8/10 frente a 3/10; estrato 2: 4/5 frente a 10/20.
    # w1 = 10·10/20 = 5; w2 = 5·20/25 = 4.
    # DR = [(8·10 − 3·10)/20 + (4·20 − 10·5)/25] / (5 + 4) = (2,5 + 1,2)/9 = 37/90.
    # Var = [25·(8·2/(100·9) + 3·7/(100·9)) + 16·(4·1/(25·4) + 10·10/(400·19))] / 81
    #     = [925/900 + 16·101/1900] / 81.
    r = m.mh_diferencia_riesgos([8, 4], [10, 5], [3, 10], [10, 20])
    var = (Fraction(925, 900) + Fraction(16 * 101, 1900)) / 81
    assert r["dif_pp"] == pytest.approx(100 * 37 / 90, abs=1e-10)
    assert r["varianza"] == pytest.approx(float(var), abs=1e-12)
    ee = math.sqrt(float(var))
    assert r["ic95_pp"] == [pytest.approx(100 * (37 / 90 - m.Z95 * ee)),
                            pytest.approx(100 * (37 / 90 + m.Z95 * ee))]
    assert r["estratos_informativos"] == 2
    assert r["estratos_con_un_caso"] == 0


def test_mh_estratos_no_informativos_y_grupos_de_un_caso():
    # El tercer estrato no tiene grupo 0: pesa 0 y no cuenta. El segundo tiene un
    # solo caso en el grupo 1: su término de varianza es 0 (A·B = 0).
    # w1 = 3·5/8 = 15/8; w2 = 1·2/3 = 2/3. DR = (7/8 + 1/3)/(15/8 + 2/3) = 29/61.
    # Var = [225/64·(1/9 + 1/25) + 4/9·(0 + 1/4)] / (61/24)² = 370/3721.
    r = m.mh_diferencia_riesgos([2, 1, 4], [3, 1, 4], [1, 1, 0], [5, 2, 0])
    assert r["dif_pp"] == pytest.approx(100 * 29 / 61, abs=1e-10)
    assert r["varianza"] == pytest.approx(370 / 3721, abs=1e-12)
    assert r["estratos_informativos"] == 2
    assert r["estratos_con_un_caso"] == 1
    assert m.mh_diferencia_riesgos([1], [1], [0], [0]) is None
    assert m.mh_diferencia_riesgos([], [], [], []) is None


# ── Cuantiles (tipo 7 de Hyndman y Fan) ──────────────────────────────────────

def test_cuantiles_a_mano():
    assert m.cuantiles([4, 1, 3, 2]) == {"min": 1.0, "q1": 1.75, "mediana": 2.5, "q3": 3.25, "max": 4.0}
    assert m.cuantiles([7]) == {"min": 7.0, "q1": 7.0, "mediana": 7.0, "q3": 7.0, "max": 7.0}
    assert m.cuantiles([]) is None


# ── Normalizaciones y filtros ────────────────────────────────────────────────

def test_rept_recortado_y_en_mayusculas():
    assert m.normalizar_rept(pa.array([" exp ", "Dir", None, ""])).to_pylist() == ["EXP", "DIR", None, ""]


def test_nivel_geografico_como_curar_geografia():
    # Spark: upper(trim()) quita solo espacios; "" queda NACIONAL (pais_solo_espacios, D7).
    entrada = pa.array([" es", "eu", "country not specified", "A1", None, "   ", "\tES"])
    assert m.nivel_geografico(entrada).to_pylist() == [
        "NACIONAL", "SUPRANACIONAL", "NO_ESPECIFICADO", "NO_ESPECIFICADO", "NO_ESPECIFICADO",
        "NACIONAL", "NACIONAL"]


def test_codigos_iguales_que_en_curar_geografia():
    arbol = ast.parse((RAIZ / "src/curacion/curar_geografia.py").read_text(encoding="utf-8"))
    listas = {n.targets[0].id: ast.literal_eval(n.value) for n in arbol.body
              if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
              and n.targets[0].id.startswith("CODIGOS_")}
    assert tuple(listas["CODIGOS_SUPRANACIONALES"]) == m.CODIGOS_SUPRANACIONALES
    assert tuple(listas["CODIGOS_NO_ESPECIFICADOS"]) == m.CODIGOS_NO_ESPECIFICADOS


def test_filtro_de_poblacion_con_booleano(tmp_path):
    # El booleano se filtra con pa.scalar(True): ni False ni nulo entran (F6 de la 1.0).
    ruta = tmp_path / "t"
    write_deltalake(str(ruta), pa.table({
        "geo_analizable": pa.array([True, False, None, True, True]),
        "nivel_geografico": ["NACIONAL", "NACIONAL", "NACIONAL", "NO_ESPECIFICADO", "NACIONAL"],
        "i": [1, 2, 3, 4, 5]}))
    from deltalake import DeltaTable
    t = DeltaTable(str(ruta)).to_pyarrow_dataset().to_table(filter=m.filtro_poblacion())
    assert sorted(t["i"].to_pylist()) == [1, 5]


def _log_al_estilo_spark(ruta):
    """Quita minValues y maxValues de las columnas booleanas del log, como Spark.

    Delta Lake 4.3.1 sobre Spark 4.1.1 no guarda mínimo ni máximo de un booleano
    (solo nullCount). deltalake 1.6.2 convierte esa ausencia en la garantía
    «columna >= null[bool]» de cada fragmento, y pyarrow simplifica contra ella
    cualquier filtro sobre la columna a nulo: descarta todos los ficheros. Con
    write_deltalake (delta-rs) sí hay mínimo y máximo, y el fallo no se veía.
    """
    from deltalake import DeltaTable
    booleanas = [c.name for c in DeltaTable(str(ruta)).to_pyarrow_dataset().schema if pa.types.is_boolean(c.type)]
    quitadas = 0
    for commit in sorted((Path(ruta) / "_delta_log").glob("*.json")):
        lineas = []
        for linea in commit.read_text(encoding="utf-8").splitlines():
            accion = json.loads(linea)
            if "add" in accion and accion["add"].get("stats"):
                stats = json.loads(accion["add"]["stats"])
                for clave in ("minValues", "maxValues"):
                    for c in booleanas:
                        quitadas += stats.get(clave, {}).pop(c, None) is not None
                accion["add"]["stats"] = json.dumps(stats)
            lineas.append(json.dumps(accion))
        commit.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return quitadas


def test_filtro_sin_min_max_de_booleanos_como_spark(tmp_path):
    # Regresión de la medición real: con el log de Spark, el filtro en el escáner
    # daba 0 filas. lotes() filtra en memoria y no depende de las estadísticas.
    ruta = tmp_path / "t"
    write_deltalake(str(ruta), pa.table({
        "geo_analizable": pa.array([True, False, None, True, True]),
        "nivel_geografico": ["NACIONAL", "NACIONAL", "NACIONAL", "NO_ESPECIFICADO", "NACIONAL"],
        "i": [1, 2, 3, 4, 5]}))
    assert _log_al_estilo_spark(ruta) == 2
    ds, _ = m.abrir(ruta)
    leidos = list(m.lotes(ds, ["i"], m.filtro_poblacion(), 2, 6, m.COLUMNAS_POBLACION))
    assert sorted(i for lote in leidos for i in lote.column("i").to_pylist()) == [1, 5]
    # Las columnas del filtro no salen del lote.
    assert all(lote.schema.names == ["i"] for lote in leidos)
    assert m.contar_nulos(ds, "geo_analizable", 2, 6) == 1


def test_medir_con_logs_al_estilo_spark(tmp_path, umbral_pequeno):
    # La misma base sintética con los logs como los escribe Spark da las mismas cifras.
    rutas, base = _base(tmp_path)
    for capa, tabla in m.TABLAS.values():
        _log_al_estilo_spark(Path(rutas[capa]) / tabla)
    r = m.medir(rutas, base, raiz=tmp_path, filas_lote=7)
    p = r["poblacion"]
    assert (p["casos"], p["filas_analizables"], p["filas_recodificadas"], p["geo_analizable_nulo"]) == (26, 29, 6, 0)
    assert _p(r["principal"]["ES"]["graves"]) == (5, 6) and _p(r["principal"]["US"]["exp"]) == (2, 9)
    assert r["cuadre_geo_perfil_paises"]["exacto"] is True
    assert r["S3_mantel_haenszel"]["estratos_informativos"] == 2
    assert r["A2"]["trimestres"]["2020q1"]["no_especificado"] == 1


def test_ultima_version_con_caseversion_numerica():
    # «10» > «9» como número, no como texto; a igual versión, el trimestre más reciente.
    t = pa.table({
        "caseid": ["A", "A", "A", "B", "B"],
        "caseversion": ["9", "10", "2", "1", "1"],
        "trimestre": ["2024q1", "2023q1", "2025q1", "2020q1", "2021q1"],
        "primaryid": ["A9", "A10", "A2", "B1", "B1"],
        "x": [1, 2, 3, 4, 5]})
    u = m.ultima_version(t)
    assert dict(zip(u["caseid"].to_pylist(), u["x"].to_pylist())) == {"A": 2, "B": 5}
    assert m.ultima_version(t.slice(0, 0)).num_rows == 0


# ── Comprobación de los scripts desde el commit del sello ────────────────────

def _git(raiz, *args):
    return subprocess.run(["git", "-C", str(raiz), "-c", "user.name=prueba",
                           "-c", "user.email=prueba@example.invalid", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def test_rutas_modificadas_solo_versionados(tmp_path):
    _git(tmp_path, "init", "-q")
    for nombre in ("a.py", "b.py", "c.py", "d.py"):
        (tmp_path / nombre).write_text("1")
    _git(tmp_path, "add", "a.py", "b.py", "c.py", "d.py")
    _git(tmp_path, "commit", "-q", "-m", "uno")
    assert m.rutas_modificadas(tmp_path) == {"versionados_cambiados": [], "no_versionados": 0}
    # Como los del sandbox: no versionados, no entran en las rutas (solo su número).
    (tmp_path / ".bashrc").write_text("")
    (tmp_path / ".mcp.json").write_text("")
    (tmp_path / "a.py").write_text("2")            # modificado sin añadir
    (tmp_path / "con espacio.py").write_text("1")  # nuevo y añadido
    _git(tmp_path, "add", "con espacio.py")
    _git(tmp_path, "rm", "-q", "b.py")               # borrado
    _git(tmp_path, "mv", "c.py", "e.py")             # renombrado: origen y destino
    r = m.rutas_modificadas(tmp_path)
    assert r == {"versionados_cambiados": ["a.py", "b.py", "c.py", "con espacio.py", "e.py"], "no_versionados": 2}
    assert ".bashrc" not in r["versionados_cambiados"]
    assert m.rutas_modificadas(tmp_path / "no_existe") is None


def test_generado_guarda_cambios_y_sha256(resultado):
    g = resultado["generado"]
    assert g["sha256_script"] == hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()
    assert len(g["sha256_script"]) == 64
    # tmp_path no es un repositorio: no se puede saber, y se dice con None, no con una lista vacía.
    assert g["commit"] is None and g["sucio"] is None and g["cambios_sin_commitear"] is None


def test_scripts_cambiados_desde_un_commit(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / "a.py").write_text("1")
    (tmp_path / "b.py").write_text("1")
    _git(tmp_path, "add", "a.py", "b.py")
    _git(tmp_path, "commit", "-q", "-m", "uno")
    primero = _git(tmp_path, "rev-parse", "HEAD")
    (tmp_path / "b.py").write_text("2")
    _git(tmp_path, "commit", "-q", "-am", "dos")
    r = m.scripts_cambiados(tmp_path, primero, ["a.py", "b.py"])
    assert r == {"commit": primero, "verificable": True, "scripts": ["a.py", "b.py"], "cambian": ["b.py"]}
    assert m.scripts_cambiados(tmp_path, "e" * 40, ["a.py"])["verificable"] is False
    assert m.scripts_cambiados(tmp_path, None, ["a.py"])["verificable"] is False


# ── Base sintética: valores calculados a mano ────────────────────────────────
#
# Población (geo_analizable y NACIONAL), 26 casos:
#   ES 101–106: n 6; graves 5 (101 DE, 102 HO, 103 OT, 105 LT+HO, 106 OT); EXP 5
#     (101, 102, 104, 105 y 106); EXP y grave 4. 103 lleva literatura. occr: ES en
#     101, 102, 103 y 106; FR en 104; nulo en 105.
#     Por año: 2020 n3 g3 e2; 2021 n2 g1 e2; 2025 n1 g1 e1.
#   US 201–209: n 9; graves 3 (201 DE, 204 HO, 207 OT); EXP 2 (201 y 205 « exp »);
#     DIR 2 (203 y 207); EXP y grave 1; 204 con literatura; 209 con rept nulo.
#     occr: US salvo 206 (nulo) y 207 (CA). 202 tiene un desenlace ajeno (XX).
#     Por año: 2020 n4 g2 e1; 2021 n3 g1 e1; 2025 n2 g0 e0.
#   PR 301 (PER, no grave, occr PR) y 302 (EXP, HO, occr US).
#   FR 401–404: graves 401, 402 y 404; todos EXP.   DE 501–503: graves 501 y 503; EXP 501 y 503.
#   «» 601 (EXP, DE).   JP 701 (PER, CA, 2025q2).
# Fuera: 801 (COUNTRY NOT SPECIFIED, 2020q1), 802 (país nulo, 2021q1), 803 (EU, 2021q2).
# Recodificados (2025q3–q4): 107 EU EXP DS con literatura (antes ES en 2024q4), 210 US PER
#   (antes US), 804 EU PER con lit_ref de solo espacios (no es literatura; sin versiones previas), 702 JP PER (antes «no especificado»),
#   211 US EXP RI (antes US v1 y FR v9; última US v10), 409 JP PER (antes DE v9 y FR v10).
# Eliminados: 900 (ES, v2 en 2021q1, EXP), 901 (US, PER) y « 902» (2025q3, fuera).

def _caso(caseid, trimestre, pais, rept="PER", occr=None, lit=None, version="1",
          nivel="NACIONAL", analizable=True):
    return {"primaryid": f"{caseid.strip()}{version}", "caseid": caseid, "caseversion": version,
            "trimestre": trimestre, "reporter_country": pais, "occr_country": occr, "rept_cod": rept,
            "lit_ref": lit, "mfr_sndr": "REMITENTE_DE_PRUEBA", "nivel_geografico": nivel,
            "geo_analizable": analizable}


DEMO_GEO = [
    _caso("101", "2020q1", "ES", "EXP", "ES", ""),
    _caso("102", "2020q2", "ES", "EXP", "ES"),
    _caso("103", "2020q3", "ES", "PER", "ES", "Autor 2020"),
    _caso("104", "2021q1", "ES", "EXP", "FR"),
    _caso("105", "2021q2", "ES", "EXP", None),
    _caso("106", "2025q2", "ES", "EXP", "ES"),
    _caso("201", "2020q1", "US", "EXP", "US"),
    _caso("202", "2020q1", "US", "PER", "US"),
    _caso("203", "2020q2", "US", "DIR", "US"),
    _caso("204", "2020q3", "US", "PER", "US", "Revista 2020"),
    _caso("205", "2021q1", "US", " exp ", "US"),
    _caso("206", "2021q2", "US", "PER", ""),
    _caso("207", "2021q2", "US", "DIR", "CA"),
    _caso("208", "2025q2", "US", "PER", "US"),
    _caso("209", "2025q2", "US", None, "US"),
    _caso("301", "2020q1", "PR", "PER", "PR"),
    _caso("302", "2021q1", "PR", "EXP", "US"),
    _caso("401", "2020q1", "FR", "EXP", "FR"),
    _caso("402", "2021q1", "FR", "EXP", "FR"),
    _caso("403", "2025q2", "FR", "EXP", "FR"),
    _caso("404", "2025q2", "FR", "EXP", "FR"),
    _caso("501", "2020q1", "DE", "EXP", "DE"),
    _caso("502", "2021q2", "DE", "PER", "DE"),
    _caso("503", "2025q2", "DE", "EXP", "DE"),
    _caso("601", "2021q1", "", "EXP", None),
    _caso("701", "2025q2", "JP", "PER", "JP"),
    _caso("801", "2020q1", "COUNTRY NOT SPECIFIED", "PER", nivel="NO_ESPECIFICADO"),
    _caso("802", "2021q1", None, "EXP", nivel="NO_ESPECIFICADO"),
    _caso("803", "2021q2", "EU", "EXP", nivel="SUPRANACIONAL"),
    _caso("107", "2025q3", "EU", "EXP", lit="Autor 2025", version="2", nivel="SUPRANACIONAL", analizable=False),
    _caso("210", "2025q3", "US", "PER", version="2", analizable=False),
    _caso("804", "2025q4", "EU", "PER", lit="   ", nivel="SUPRANACIONAL", analizable=False),
    _caso("702", "2025q3", "JP", "PER", version="2", analizable=False),
    _caso("211", "2025q4", "US", "EXP", version="10", analizable=False),
    _caso("409", "2025q4", "JP", "PER", version="11", analizable=False),
]

# Versiones anteriores y casos eliminados, solo en bronce.
BRONCE_EXTRA = [
    _caso("107", "2024q4", " es ", "EXP"),
    _caso("210", "2023q1", "US"),
    _caso("702", "2025q1", "COUNTRY NOT SPECIFIED"),
    _caso("211", "2022q1", "US"),
    _caso("211", "2024q1", "FR", version="9"),
    _caso("409", "2023q1", "DE", version="9"),
    _caso("409", "2024q2", "FR", version="10"),
    _caso("900", "2020q1", "ES", "EXP"),
    _caso("900", "2021q1", "ES", "EXP", version="2"),
    _caso("901", "2020q2", "US", "PER"),
    _caso(" 902", "2025q3", "EU", "EXP"),
]

OUTC = [("1011", "DE"), ("1021", "HO"), ("1031", "OT"), ("1051", "LT"), ("1051", "HO"), ("1061", "OT"),
        ("2011", "DE"), ("2041", "HO"), ("2071", "OT"), ("2021", "XX"), ("3021", "HO"), ("4011", "DE"),
        ("4021", "HO"), ("4041", "OT"), ("5011", "LT"), ("5031", "HO"), ("6011", "DE"), ("7011", "CA"),
        ("1072", "DS"), ("21110", "RI")]

# S3: un solo nombre PS por caso. 105 tiene dos (fuera), 106 ninguno, 208 nombre nulo,
# 209 el mismo dos veces (dentro) y 103 un SS que no cuenta.
DRUG = [("1011", "PS", "A"), ("1021", "PS", "A"), ("1031", "PS", "B"), ("1031", "SS", "Z"),
        ("1041", "PS", "A"), ("1051", "PS", "A"), ("1051", "PS", "C"),
        ("2011", "PS", "A"), ("2021", "PS", "A"), ("2031", "PS", "B"), ("2041", "PS", "B"),
        ("2051", "PS", "A"), ("2061", "PS", "A"), ("2071", "PS", "D"), ("2081", "PS", None),
        ("2091", "PS", "A"), ("2091", "PS", "A"), ("4011", "PS", "A")]

PERFIL = {"ES": 6, "US": 9, "PR": 2, "FR": 4, "DE": 3, "": 1, "JP": 1}

SCRIPTS = {"bronce/demo": "src/ingesta/ingesta_faers.py", "bronce/deleted": "src/ingesta/ingesta_faers.py",
           "plata/demo_curado": "src/curacion/curar_demo.py", "plata/demo_geo": "src/curacion/curar_geografia.py",
           "plata/outc_curado": "src/curacion/curar_outc.py", "plata/drug_curado": "src/curacion/curar_drug.py",
           "oro/geo_perfil_paises": "src/analisis/analisis_geografico.py"}


def _sello(tabla, entradas=None):
    return CommitProperties(custom_metadata={"userMetadata": sello.a_texto({
        "version": sello.VERSION_SELLO, "ejecucion": EJECUCION, "origen": "lanzador", "commit": SHA,
        "sucio": True, "fase": "analisis", "script": SCRIPTS[tabla], "trimestres": None,
        "entradas": entradas or {}})})


def _base(tmp_path, perfil=None, entradas_perfil=None, demo_geo=None):
    datos = tmp_path / "base" / "data"
    rutas = {"bronce": datos / "bronce", "plata": datos / "plata", "oro": datos / "oro"}
    geo = DEMO_GEO if demo_geo is None else demo_geo
    escribir = [
        ("plata/demo_geo", pa.Table.from_pylist(geo)),
        ("plata/demo_curado", pa.Table.from_pylist(geo).drop_columns(["nivel_geografico", "geo_analizable"])),
        ("bronce/demo", pa.Table.from_pylist(geo + BRONCE_EXTRA).drop_columns(["nivel_geografico", "geo_analizable"])),
        ("bronce/deleted", pa.table({"caseid": ["900", "901", "902", "904", "999"],
                                     "valido": [True, True, True, True, False]})),
        ("plata/outc_curado", pa.table({"primaryid": [p for p, _ in OUTC], "outc_cod_norm": [c for _, c in OUTC]})),
        ("plata/drug_curado", pa.table({"primaryid": [p for p, _, _ in DRUG], "rol": [r for _, r, _ in DRUG],
                                        "drugname_norm": pa.array([d for _, _, d in DRUG], pa.string())})),
    ]
    for nombre, tabla in escribir:
        capa, t = nombre.split("/")
        write_deltalake(str(rutas[capa] / t), tabla, commit_properties=_sello(nombre))
    perfil = PERFIL if perfil is None else perfil
    if entradas_perfil is None:
        entradas_perfil = {"data/plata/demo_geo": 0, "data/plata/outc_curado": 0}
    write_deltalake(str(rutas["oro"] / "geo_perfil_paises"),
                    pa.table({"reporter_country": list(perfil), "reportes": pa.array(list(perfil.values()), pa.int64())}),
                    commit_properties=_sello("oro/geo_perfil_paises", entradas_perfil))
    return {k: str(v) for k, v in rutas.items()}, tmp_path / "base"


@pytest.fixture
def umbral_pequeno(monkeypatch):
    # El rango fuera de EE. UU. pide [geografia] min_reportes_pais; la base sintética es pequeña.
    monkeypatch.setattr(config, "GEOGRAFIA_MIN_REPORTES_PAIS", 3)


@pytest.fixture
def resultado(tmp_path, umbral_pequeno):
    rutas, base = _base(tmp_path)
    return m.medir(rutas, base, raiz=tmp_path, filas_lote=7)


def _p(prop):
    return prop["x"], prop["n"]


def test_poblacion_y_unicidad(resultado):
    p = resultado["poblacion"]
    assert p["filas_demo_geo"] == 35
    assert p["casos"] == 26
    assert p["filas_analizables"] == 29
    assert p["filas_recodificadas"] == 6
    assert p["geo_analizable_nulo"] == 0
    assert p["caseid_unicos"] is True and p["primaryid_unicos"] is True
    assert p["reporter_country_vacio"] == 1


def test_principal_es_frente_a_us(resultado):
    pr = resultado["principal"]
    assert _p(pr["ES"]["graves"]) == (5, 6)
    assert _p(pr["ES"]["exp"]) == (5, 6)
    assert _p(pr["US"]["graves"]) == (3, 9)
    assert _p(pr["US"]["exp"]) == (2, 9)
    c = pr["comparacion"]
    assert c["graves"]["dif_pp"] == pytest.approx(100 * (5 / 6 - 3 / 9))
    assert c["exp"]["dif_pp"] == pytest.approx(100 * (5 / 6 - 2 / 9))
    li, ls = m.newcombe(5, 6, 3, 9)
    assert c["graves"]["ic95_pp"] == [pytest.approx(100 * li), pytest.approx(100 * ls)]
    # P(EXP | grave) en EE. UU.: 1 de 3; DIR: 2 de 9; literatura en España: 1 de 6.
    assert _p(pr["US"]["exp_dado_grave"]) == (1, 3)
    assert _p(pr["US"]["dir"]) == (2, 9)
    assert _p(pr["ES"]["lit"]) == (1, 6)


def test_principal_por_anio(resultado):
    a = resultado["principal"]["por_anio"]
    assert sorted(a) == ["2020", "2021", "2025"]
    esperado = {"2020": ((3, 3, 2), (4, 2, 1)), "2021": ((2, 1, 2), (3, 1, 1)), "2025": ((1, 1, 1), (2, 0, 0))}
    for anio, (es, us) in esperado.items():
        assert (a[anio]["ES"]["n"], a[anio]["ES"]["graves"]["x"], a[anio]["ES"]["exp"]["x"]) == es
        assert (a[anio]["US"]["n"], a[anio]["US"]["graves"]["x"], a[anio]["US"]["exp"]["x"]) == us
    assert a["2025"]["comparacion"]["graves"]["dif_pp"] == pytest.approx(100.0)


def test_p0_y_codigos(resultado):
    # EXP en la población: 15; de ellos con desenlace, 12.
    assert _p(resultado["P0"]["poblacion"]) == (12, 15)
    assert _p(resultado["P0"]["ES"]) == (4, 5)
    assert _p(resultado["P0"]["US"]) == (1, 2)
    o = resultado["outc"]
    assert o["filas"] == 20
    assert o["filas_codigo_ajeno"] == 1 and o["casos_codigo_ajeno"] == 1
    assert o["casos_codigo_ajeno_en_poblacion"] == 1
    assert o["por_codigo"]["XX"] == 1 and o["por_codigo"]["HO"] == 6
    r = resultado["rept_cod"]
    assert r["US"] == {"PER": 4, "DIR": 2, "EXP": 2, "(nulo)": 1, "(vacío)": 0}
    assert r["poblacion"]["(nulo)"] == 1 and r["poblacion"]["(vacío)"] == 0


def test_sensibilidades_s1_s4_s5(resultado):
    s = resultado["sensibilidades"]
    # S1, sin DIR: US pierde 203 y 207.
    assert _p(s["S1_sin_DIR"]["graves"]["US"]) == (2, 7)
    assert _p(s["S1_sin_DIR"]["exp"]["US"]) == (2, 7)
    assert _p(s["S1_sin_DIR"]["graves"]["ES"]) == (5, 6)
    # S4, sin literatura: ES pierde 103 y US pierde 204 («» no cuenta como literatura).
    assert _p(s["S4_sin_literatura"]["graves"]["ES"]) == (4, 5)
    assert _p(s["S4_sin_literatura"]["exp"]["ES"]) == (5, 5)
    assert _p(s["S4_sin_literatura"]["graves"]["US"]) == (2, 8)
    # S5, por occr_country: ES 101, 102, 103 y 106; US siete de EE. UU. más 302 de PR.
    s5 = s["S5_occr_country"]
    assert _p(s5["comparacion"]["graves"]["ES"]) == (4, 4)
    assert _p(s5["comparacion"]["exp"]["ES"]) == (3, 4)
    assert _p(s5["comparacion"]["graves"]["US"]) == (3, 8)
    assert _p(s5["comparacion"]["exp"]["US"]) == (3, 8)
    assert s5["casos_con_occr_nulo"] == 3


def test_s2_barrido_por_cuota_de_no_especificado(resultado):
    # Cuotas: 2021q1 = 1/6 y 2020q1 = 1/7; el resto, 0 (no se recorta por 0).
    s2 = resultado["sensibilidades"]["S2_sin_trimestres_A2"]
    assert [e["excluye"] for e in s2] == [["2021q1"], ["2020q1", "2021q1"]]
    assert s2[0]["cuota_min_excluida_pct"] == pytest.approx(100 / 6)
    assert s2[0]["cuota_max_incluida_pct"] == pytest.approx(100 / 7)
    assert s2[1]["cuota_max_incluida_pct"] == pytest.approx(0.0)
    assert _p(s2[0]["comparacion"]["graves"]["ES"]) == (5, 5)
    assert _p(s2[0]["comparacion"]["exp"]["US"]) == (1, 8)
    assert _p(s2[1]["comparacion"]["exp"]["ES"]) == (3, 4)
    assert _p(s2[1]["comparacion"]["graves"]["US"]) == (2, 6)
    assert _p(s2[1]["comparacion"]["exp"]["US"]) == (0, 6)


def test_a2_por_trimestre(resultado):
    t = resultado["A2"]["trimestres"]
    assert (t["2020q1"]["nacional"], t["2020q1"]["no_especificado"]) == (6, 1)
    assert t["2020q1"]["cuota_no_especificado_pct"] == pytest.approx(100 / 7)
    assert t["2021q1"]["cuota_no_especificado_pct"] == pytest.approx(100 / 6)
    assert t["2021q2"]["supranacional"] == 1 and t["2021q2"]["cuota_no_especificado_pct"] == 0
    # Peso de ES en 2020q1: 1/6 sin «no especificado» y 1/7 con él.
    assert t["2020q1"]["peso_ES_pct"] == pytest.approx(100 / 6)
    assert t["2020q1"]["peso_ES_con_no_especificado_pct"] == pytest.approx(100 / 7)
    assert t["2025q2"]["peso_US_pct"] == pytest.approx(200 / 7)


def test_r11(resultado):
    r = resultado["R11"]
    assert r["ES"] == {"coincide": 4, "otro_pais": 1, "nulo": 1, "n": 6, "otros_paises": {"FR": 1}}
    assert r["US"] == {"coincide": 7, "otro_pais": 1, "nulo": 1, "n": 9, "otros_paises": {"CA": 1}}
    assert r["PR"]["otros_paises"] == {"US": 1}


def test_territorios_y_control(resultado):
    t = resultado["territorios"]
    assert (t["PR"]["n"], t["PR"]["graves"]["x"], t["PR"]["exp"]["x"]) == (2, 1, 1)
    assert t["GU"]["n"] == 0 and t["GU"]["graves"]["pct"] is None
    assert t["PR_menos_US"]["graves"]["dif_pp"] == pytest.approx(100 * (1 / 2 - 3 / 9))
    assert t["ES_menos_PR"]["exp"]["dif_pp"] == pytest.approx(100 * (5 / 6 - 1 / 2))


def test_rango_fuera_de_eeuu(resultado):
    r = resultado["rango_fuera_eeuu"]
    # Con min_reportes_pais = 3: ES, FR y DE (sin US, PR, «» ni JP).
    assert sorted(r["paises"]) == ["DE", "ES", "FR"]
    assert r["paises"]["FR"]["dif_graves_pp_frente_a_US"] == pytest.approx(100 * (3 / 4 - 3 / 9))
    assert r["graves_pct"]["mediana"] == pytest.approx(75.0)
    assert r["graves_pct"]["q1"] == pytest.approx((200 / 3 + 75) / 2)
    assert r["posicion_ES"] == {"graves": 1, "exp": 2, "paises": 3}


def test_f2_eliminados(resultado):
    f = resultado["F2"]
    assert f["ids_validos_en_lista"] == 4
    assert f["casos_eliminados_con_demo"] == 3
    assert f["casos_eliminados_en_poblacion"] == 2
    assert f["cuadre"] == {"casos_bronce": 38, "casos_demo_geo": 35, "cuadra": True}
    assert _p(f["paises"]["ES"]["fraccion"]) == (1, 7)
    assert _p(f["paises"]["US"]["fraccion"]) == (1, 10)
    assert f["paises"]["ES"]["eliminados_exp"] == 1 and f["paises"]["US"]["eliminados_exp"] == 0
    assert f["suma_f_ES_US_pp"] == pytest.approx(100 * (1 / 7 + 1 / 10))


def test_casos_que_salen(resultado):
    s = resultado["casos_que_salen"]
    assert s["total"] == 4
    assert _p(s["paises"]["ES"]["fraccion"]) == (1, 7)
    assert _p(s["paises"]["US"]["fraccion"]) == (1, 10)
    # FR: 211 (v9 FR) y 409 (v10 FR, no v9 DE): la versión se ordena como número.
    assert _p(s["paises"]["FR"]["fraccion"]) == (2, 6)
    assert _p(s["paises"]["FR"]["salen_graves"]) == (1, 2)
    assert _p(s["paises"]["FR"]["salen_exp"]) == (1, 2)
    assert s["paises"]["DE"]["salen"] == 0
    assert s["paises"]["ES"]["dif_graves_salen_menos_quedan_pp"] == pytest.approx(100 * (1 - 5 / 6))


def test_p12_replica_eu(resultado):
    p = resultado["P12"]
    assert p["eee_derivado"] == ["DE", "ES", "FR"]
    assert (p["EU"]["n"], p["EU"]["graves"]["x"], p["EU"]["exp"]["x"]) == (2, 1, 1)
    assert (p["EEE"]["n"], p["EEE"]["graves"]["x"], p["EEE"]["exp"]["x"]) == (13, 10, 11)
    assert (p["fuera_eeuu"]["n"], p["fuera_eeuu"]["graves"]["x"], p["fuera_eeuu"]["exp"]["x"]) == (14, 11, 11)
    assert p["EU_menos_EEE"]["graves"]["dif_pp"] == pytest.approx(100 * (1 / 2 - 10 / 13))
    # CF1: la literatura del bloque EU se mide (107 sí; 804, solo espacios, no), no se rellena con 0.
    assert _p(p["EU"]["lit"]) == (1, 2)
    assert p["EU"]["lit"]["pct"] == pytest.approx(50.0)
    # EEE: 103 (ES) es el único con literatura; fuera de EE. UU., también 103.
    assert _p(p["EEE"]["lit"]) == (1, 13)
    assert _p(p["fuera_eeuu"]["lit"]) == (1, 14)


def test_recodificados_leen_la_literatura(tmp_path, umbral_pequeno):
    # Un recodificado con literatura cuenta 1, uno vacío, nulo o de espacios cuenta 0.
    geo = [_caso("950", "2025q3", "EU", "EXP", lit="Revista 2025", nivel="SUPRANACIONAL", analizable=False),
           _caso("951", "2025q3", "EU", "PER", lit="", nivel="SUPRANACIONAL", analizable=False),
           _caso("952", "2025q4", "EU", "PER", lit=None, nivel="SUPRANACIONAL", analizable=False),
           _caso("953", "2025q4", "EU", "PER", lit=" \t", nivel="SUPRANACIONAL", analizable=False),
           _caso("954", "2025q4", "EU", "PER", lit="Autor", nivel="SUPRANACIONAL", analizable=False)]
    ruta = tmp_path / "demo_geo"
    write_deltalake(str(ruta), pa.Table.from_pylist(geo))
    ds, _ = m.abrir(ruta)
    recod = m.leer_recodificados(ds, pa.array([], pa.string()), 2, 6)
    lit = dict(zip(recod["caseid"].to_pylist(), recod["l"].to_pylist()))
    assert lit == {"950": 1, "951": 0, "952": 0, "953": 0, "954": 1}
    assert m.conteos(recod, ["pais"])["EU"]["lit"] == 2


def test_s3_mantel_haenszel(resultado):
    s3 = resultado["S3_mantel_haenszel"]
    # Estratos A (ES 3: g2 e3; US 5: g1 e2) y B (ES 1: g1 e0; US 2: g1 e0); D solo US.
    assert s3["estratos"] == 3 and s3["estratos_informativos"] == 2
    assert s3["casos_ES"] == 6 and s3["casos_ES_un_nombre_ps"] == 4 and s3["casos_ES_en_estratos"] == 4
    assert _p(s3["cobertura_ES"]) == (4, 6)
    assert s3["graves"]["dif_pp"] == pytest.approx(100 * 29 / 61)
    assert s3["graves"]["varianza"] == pytest.approx(370 / 3721)
    # EXP: DR = (9/8)/(61/24) = 27/61; Var = (225/64·3/50)/(61/24)² = 121,5/3721.
    assert s3["exp"]["dif_pp"] == pytest.approx(100 * 27 / 61)
    assert s3["exp"]["varianza"] == pytest.approx(121.5 / 3721)


def test_cuadre_y_coherencia(resultado):
    c = resultado["cuadre_geo_perfil_paises"]
    assert c["exacto"] is True and c["discrepancias"] == {} and c["paises"] == 7
    h = resultado["coherencia"]
    assert h["misma_ejecucion"] is True and h["entradas_de_geo_perfil_coinciden"] is True
    assert resultado["entradas"]["data/plata/demo_geo"]["version"] == 0
    assert resultado["entradas"]["data/plata/demo_geo"]["sello"]["ejecucion"] == EJECUCION
    # El commit del sello no existe en tmp_path: no se puede verificar y se dice.
    assert resultado["scripts_desde_el_commit_del_sello"][0]["verificable"] is False
    assert "src/curacion/curar_geografia.py" in resultado["scripts_desde_el_commit_del_sello"][0]["scripts"]


def test_cuadre_con_discrepancias(tmp_path, umbral_pequeno):
    rutas, base = _base(tmp_path, perfil={**PERFIL, "DE": 4, "IT": 2},
                        entradas_perfil={"data/plata/demo_geo": 3, "data/plata/outc_curado": 0})
    r = m.medir(rutas, base, raiz=tmp_path, con_s3=False)
    c = r["cuadre_geo_perfil_paises"]
    assert c["exacto"] is False
    assert c["discrepancias"] == {"DE": {"poblacion": 3, "geo_perfil_paises": 4},
                                  "IT": {"poblacion": 0, "geo_perfil_paises": 2}}
    assert r["coherencia"]["entradas_de_geo_perfil_coinciden"] is False
    assert r["S3_mantel_haenszel"] == {"calculado": False}


def test_para_si_un_caso_se_repite(tmp_path, umbral_pequeno):
    rutas, base = _base(tmp_path, demo_geo=DEMO_GEO + [_caso("101", "2021q1", "ES", version="2")])
    with pytest.raises(m.DatosNoValidos):
        m.medir(rutas, base, raiz=tmp_path, con_s3=False)


def test_tope_de_memoria(tmp_path, umbral_pequeno, monkeypatch):
    rutas, base = _base(tmp_path)
    monkeypatch.setattr(config, "CIENCIA_MEMORIA_GB", 1e-6)
    with pytest.raises(m.TopeSuperado):
        m.medir(rutas, base, raiz=tmp_path)


# ── main: candado, códigos de salida y JSON ──────────────────────────────────

def test_main_escribe_json_sin_rutas_ni_remitentes(tmp_path, umbral_pequeno):
    rutas, base = _base(tmp_path)
    salida = tmp_path / "salida" / "sesgo_pais.json"
    rc = m.main(["--salida", str(salida)], candado=str(tmp_path / "c" / "x.lock"), rutas=rutas, base=base)
    assert rc == 0
    texto = salida.read_text(encoding="utf-8")
    datos = json.loads(texto)
    assert datos["tarea"] == "1.12"
    assert "no es una prueba de causalidad" in datos["aviso"]
    assert datos["base"]["nombre"] == "base"
    assert str(tmp_path) not in texto and "/home/" not in texto
    assert "REMITENTE" not in texto and "mfr_sndr" not in texto
    assert datos["regla"].startswith("no se aplica")


def test_main_codigos_de_salida(tmp_path, umbral_pequeno, monkeypatch):
    rutas, base = _base(tmp_path)
    candado = str(tmp_path / "c" / "x.lock")
    salida = ["--salida", str(tmp_path / "s.json")]
    fd, _ = m.lanzador.coger_candado(candado)
    try:
        assert m.main(salida, candado=candado, rutas=rutas, base=base) == 75
    finally:
        import os
        os.close(fd)
    monkeypatch.setattr(config, "CIENCIA_MEMORIA_GB", 1e-6)
    assert m.main(salida, candado=candado, rutas=rutas, base=base) == 3
    assert not (tmp_path / "s.json").exists()
    monkeypatch.setattr(config, "CIENCIA_MEMORIA_GB", 6)
    rutas_mal = {**rutas, "oro": str(tmp_path / "no_existe")}
    assert m.main(salida, candado=candado, rutas=rutas_mal, base=base) == 2


def test_main_para_con_casos_repetidos(tmp_path, umbral_pequeno):
    rutas, base = _base(tmp_path, demo_geo=DEMO_GEO + [_caso("101", "2021q1", "ES", version="2")])
    salida = tmp_path / "s.json"
    rc = m.main(["--salida", str(salida)], candado=str(tmp_path / "c" / "x.lock"), rutas=rutas, base=base)
    assert rc == m.SALIDA_DATOS and not salida.exists()


def test_salida_por_defecto_en_outputs_del_repo():
    assert m.salida_por_defecto() == config.RAIZ_REPO / "outputs" / "sesgo_pais.json"


# ── C3: ningún umbral de la regla en el código ───────────────────────────────

def test_sin_umbrales_de_la_regla_en_el_codigo():
    arbol = ast.parse(Path(m.__file__).read_text(encoding="utf-8"))
    numeros = {n.value for n in ast.walk(arbol)
               if isinstance(n, ast.Constant) and isinstance(n.value, (int, float))
               and not isinstance(n.value, bool)}
    prohibidos = {20, 10, 15, 30, 1000, 90, 0.9, 0.95, 0.01, 0.02, 5, 0.05, 50, 95}
    assert not (numeros & prohibidos), numeros & prohibidos
    assert "GEOGRAFIA_MIN_REPORTES_PAIS" in Path(m.__file__).read_text(encoding="utf-8")


def test_lote_de_filas_sale_de_config():
    assert m.filas_lote_por_defecto() == config.CIENCIA_FILAS_LOTE
    assert pc is not None  # pyarrow.compute disponible para las expresiones del filtro
