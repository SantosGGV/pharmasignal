"""
Revisión a mano y estimación de la 1.7 (src/analisis/duplicados_revision.py).

Todo con casos inventados en tmp_path, sin Spark. Las cifras esperadas salen del
dictamen previo (docs/ciencia/2026-12-29_1.7-dictamen-previo.md, §5–§7) y se
calculan aquí a mano.
"""

import base64
import hashlib
import json
import math
import os
import re
import shutil
# subprocess solo lanza git y sys.executable con órdenes fijas, sin shell.
import subprocess  # nosec B404
import sys
from html.parser import HTMLParser
from pathlib import Path

import pyarrow as pa
import pytest
from deltalake import write_deltalake

from src import config, sello
from src.analisis import duplicados_revision as revision
from src.curacion import duplicados_reglas as reglas

RAIZ = Path(__file__).resolve().parents[1]
Z = 1.959963984540054
CUPO_S1 = config.CURACION_DUPLICADOS_MUESTRA_ESTRICTA
CUPO_S2 = config.CURACION_DUPLICADOS_MUESTRA_RELAJADA
CUPO_CASI = config.CURACION_DUPLICADOS_MUESTRA_CASI
DUP, NO, NSS = revision.DUPLICADO, revision.NO_DUPLICADO, revision.NO_SE_SABE


# ── Estimador ─────────────────────────────────────────────────────────────────

def _wilson_a_mano(x, n):
    p, z2 = x / n, Z * Z
    centro = (p + z2 / (2 * n)) / (1 + z2 / n)
    semi = Z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return centro - semi, centro + semi


def test_mover_contra_el_calculo_a_mano():
    r = revision.estimar_tasa({"S1": (1000, 80, 40, 0), "S2": (3000, 100, 20, 0)}, 100_000)
    l1, u1 = _wilson_a_mano(40, 80)
    l2, u2 = _wilson_a_mano(20, 100)
    assert (l1, u1) == (pytest.approx(0.39297, abs=1e-5), pytest.approx(0.60703, abs=1e-5))
    assert (l2, u2) == (pytest.approx(0.13337, abs=1e-5), pytest.approx(0.28883, abs=1e-5))
    inferior = 0.011 - math.hypot(0.01 * (0.5 - l1), 0.03 * (0.2 - l2))
    superior = 0.011 + math.hypot(0.01 * (u1 - 0.5), 0.03 * (u2 - 0.2))
    assert r["confirmables"]["T"] == pytest.approx(0.011)
    assert r["confirmables"]["ic95"] == pytest.approx([inferior, superior])
    assert r["confirmables"]["ic95"] == pytest.approx([0.008733, 0.013872], abs=5e-7)
    assert r["cota_superior"] == r["confirmables"]  # sin «no se puede saber», coinciden
    assert r["estratos"]["S1"]["tasa_candidatos"] == pytest.approx(0.01)
    assert r["estratos"]["S2"]["tasa_candidatos"] == pytest.approx(0.03)


def test_la_cota_superior_cuenta_los_dudosos_como_duplicados():
    r = revision.estimar_tasa({"S1": (1000, 80, 40, 8), "S2": (3000, 100, 20, 30)}, 100_000)
    assert r["confirmables"]["T"] == pytest.approx(0.011)
    assert r["cota_superior"]["T"] == pytest.approx(0.01 * 48 / 80 + 0.03 * 50 / 100)


def test_un_estrato_revisado_entero_no_aporta_error():
    r = revision.estimar_tasa({"S1": (30, 30, 15, 0), "S2": (3000, 150, 30, 0)}, 100_000)
    l2, u2 = _wilson_a_mano(30, 150)
    total = 0.0003 * 0.5 + 0.03 * 0.2
    assert r["estratos"]["S1"]["confirmables"]["ic95"] == [0.5, 0.5]
    assert r["confirmables"]["ic95"] == pytest.approx([total - 0.03 * (0.2 - l2), total + 0.03 * (u2 - 0.2)])
    entero = revision.estimar_tasa({"S1": (30, 30, 15, 0), "S2": (40, 40, 8, 0)}, 100_000)
    assert entero["confirmables"]["ic95"] == pytest.approx([entero["confirmables"]["T"]] * 2)


def test_un_estrato_sin_candidatos_y_recuentos_incoherentes():
    r = revision.estimar_tasa({"S1": (0, 0, 0, 0), "S2": (500, 180, 18, 0)}, 100_000)
    assert r["estratos"]["S1"]["confirmables"] is None
    assert r["confirmables"]["T"] == pytest.approx(0.0005)
    for mal in ((10, 0, 0, 0), (10, 11, 0, 0), (100, 80, 50, 40), (100, 80, -1, 0)):
        with pytest.raises(revision.DatosNoValidos):
            revision.estimar_tasa({"S1": mal, "S2": (0, 0, 0, 0)}, 100_000)


def _estimacion(dup1, nss1, dup2, nss2):
    return revision.estimar_tasa({"S1": (1000, 80, dup1, nss1), "S2": (3000, 100, dup2, nss2)}, 100_000)


def test_falsacion_en_los_umbrales():
    lambdas = {"S1": 0.30, "S2": 0.20}
    igual = {"S1": 1000, "S2": 3000}
    # Justo en el umbral no se supera: cota p1 = 0,50; λ1 = 0,30; dudosos = 54 de 180.
    r = revision.falsacion(_estimacion(40, 0, 20, 54), lambdas, 2, igual)
    assert (r["descartar_estricta"], r["solo_rango"], r["tasa_es_minimo"]) == (False, False, False)
    assert r["contradiccion_revision_azar"] == []
    assert revision.falsacion(_estimacion(39, 0, 20, 0), lambdas, 0, igual)["descartar_estricta"]
    assert revision.falsacion(_estimacion(40, 0, 20, 0), {"S1": 0.31, "S2": 0.2}, 0, igual)["descartar_estricta"]
    r = revision.falsacion(_estimacion(70, 0, 96, 0), lambdas, 3, igual)
    assert r["tasa_es_minimo"] and r["contradiccion_revision_azar"] == ["S1", "S2"]
    assert revision.falsacion(_estimacion(40, 1, 20, 54), lambdas, 0, igual)["solo_rango"]


# ── Orden inverso (anexo A3 del dictamen previo) ──────────────────────────────

def _inverso(n1, n2, estimacion=None):
    estimacion = _estimacion(40, 0, 20, 0) if estimacion is None else estimacion
    return revision.falsacion(estimacion, {"S1": 0.1, "S2": 0.1}, 0, {"S1": n1, "S2": n2})["orden_inverso"]


def test_orden_inverso_en_el_umbral_no_se_marca():
    # |1100 − 1000| / 1000 y |2700 − 3000| / 3000 son justo 0,10: no se superan.
    r = _inverso(1100, 2700)
    assert r["cambio_relativo"] == {"S1": pytest.approx(0.10), "S2": pytest.approx(0.10)}
    assert r["publicar_rango"] is False and r["rango"] is None


@pytest.mark.parametrize("n1,n2", [(1101, 3000), (899, 3000), (1000, 3301), (1000, 2699)])
def test_orden_inverso_basta_con_un_estrato(n1, n2):
    assert _inverso(n1, n2)["publicar_rango"] is True


def test_orden_inverso_un_trasvase_no_se_esconde_en_la_suma():
    r = _inverso(1200, 2800)  # N1 + N2 no cambia
    assert r["cambio_relativo"] == {"S1": pytest.approx(0.2), "S2": pytest.approx(200 / 3000)}
    assert r["publicar_rango"] is True


def test_orden_inverso_rango_de_n1_n2_y_t():
    r = _inverso(1200, 3000)
    l1, u1 = _wilson_a_mano(40, 80)
    l2, u2 = _wilson_a_mano(20, 100)
    # T inverso = (1200·0,5 + 3000·0,2) / 100 000, con p1 y p2 del orden directo.
    inferior = 0.012 - math.hypot(0.012 * (0.5 - l1), 0.03 * (0.2 - l2))
    superior = 0.012 + math.hypot(0.012 * (u1 - 0.5), 0.03 * (u2 - 0.2))
    assert r["rango"] == {"N1": [1000, 1200], "N2": [3000, 3000], "T": pytest.approx([0.011, 0.012])}
    assert (r["directo"]["N1"], r["directo"]["N2"], r["directo"]["T"]) == (1000, 3000, pytest.approx(0.011))
    assert r["directo"]["ic95"] == pytest.approx([0.008733, 0.013872], abs=5e-7)
    assert (r["inverso"]["N1"], r["inverso"]["N2"], r["inverso"]["T"]) == (1200, 3000, pytest.approx(0.012))
    assert r["inverso"]["ic95"] == pytest.approx([inferior, superior])
    assert r["inverso"]["ic95"] == pytest.approx([0.009624, 0.014958], abs=1e-6)
    assert "supuesto" in r["supuesto"]
    # El rango va de menor a mayor aunque el inverso quede por debajo.
    assert _inverso(800, 3000)["rango"]["N1"] == [800, 1000]
    assert _inverso(800, 3000)["rango"]["T"] == pytest.approx([0.010, 0.011])


def test_orden_inverso_no_cambia_la_t_principal():
    filas, resumen = _muestra(30, 40)
    etiquetas = {str(f["ficha"]): (DUP, "a") for f in filas}
    filas = [{**f, "ficha": str(f["ficha"])} for f in filas]
    r = revision.calcular(filas, etiquetas, {**resumen, "recuento_orden_inverso": {"n1": 60, "n2": 40}})
    assert r["confirmables"]["T"] == pytest.approx(70 / 100_000)
    inverso = r["falsacion"]["orden_inverso"]
    assert inverso["cambio_relativo"] == {"S1": pytest.approx(1.0), "S2": 0.0}
    # Estratos revisados enteros: p1 = p2 = 1 sin error, así que (60 + 40) / 100 000 sin intervalo.
    assert inverso["inverso"]["T"] == pytest.approx(0.001)
    assert inverso["inverso"]["ic95"] == pytest.approx([0.001, 0.001])


def test_orden_inverso_con_casillas_a_cero():
    vacio = revision.estimar_tasa({"S1": (0, 0, 0, 0), "S2": (500, 180, 18, 0)}, 100_000)
    r = _inverso(0, 500, vacio)
    assert r["cambio_relativo"] == {"S1": 0.0, "S2": 0.0} and r["publicar_rango"] is False
    # Con N directo 0, cualquier N inverso lo activa; sin p1 no hay T del inverso.
    r = _inverso(3, 500, vacio)
    assert r["cambio_relativo"]["S1"] is None and r["publicar_rango"] is True
    assert r["rango"] == {"N1": [0, 3], "N2": [500, 500], "T": None}
    assert r["inverso"]["T"] is None and r["inverso"]["ic95"] is None
    # Un estrato que desaparece en el inverso: cambio 1 y T solo del otro.
    r = _inverso(0, 3000)
    assert r["cambio_relativo"]["S1"] == pytest.approx(1.0)
    assert r["inverso"]["T"] == pytest.approx(0.006)


def test_orden_inverso_muy_desequilibrado():
    # a pequeño: 1 duplicado de 2 en S1 frente a 90 000 candidatos en S2.
    e = revision.estimar_tasa({"S1": (2, 2, 1, 0), "S2": (90_000, 178, 0, 0)}, 100_000)
    r = _inverso(3, 90_000, e)
    assert r["cambio_relativo"] == {"S1": pytest.approx(0.5), "S2": 0.0}
    assert r["rango"]["T"] == pytest.approx([1 / 100_000, 1.5 / 100_000])


# ── Etiquetas ─────────────────────────────────────────────────────────────────

SHA = "a" * 64


@pytest.mark.parametrize("filas,mensaje", [
    ([("1", DUP, "a", SHA)], "faltan 1 fichas"),
    ([("1", DUP, "a", SHA), ("2", "", "", SHA)], "sin etiqueta válida"),
    ([("1", DUP, "", SHA), ("2", NO, "", SHA)], "lleva motivo"),
    ([("1", DUP, "z", SHA), ("2", NO, "", SHA)], "lleva motivo"),
    ([("1", NO, "a", SHA), ("2", NO, "", SHA)], "solo un duplicado"),
    ([("1", NO, "", SHA), ("1", NO, "", SHA), ("2", NO, "", SHA)], "repetida"),
    ([("1", NO, "", SHA), ("2", NO, "", SHA), ("3", NO, "", SHA)], "no está en la muestra"),
    ([("1", NO, "", "b" * 64), ("2", NO, "", SHA)], "de otra muestra"),
])
def test_etiquetas_incompletas_o_no_validas(filas, mensaje):
    with pytest.raises(revision.DatosNoValidos, match=mensaje):
        revision.comprobar_etiquetas(filas, ["1", "2"], SHA)


def test_tsv_ida_y_vuelta_con_bom_y_crlf():
    filas = [("1", DUP, "b", SHA), ("2", NSS, "", SHA)]
    texto = "\ufeff" + revision.tsv(filas).replace("\n", "\r\n") + "\r\n"
    assert revision.leer_tsv(texto) == filas
    assert revision.comprobar_etiquetas(filas, ["1", "2"], SHA) == {"1": (DUP, "b"), "2": (NSS, "")}
    for mal in ("", "ficha\tetiqueta\n1\tduplicado\n", revision.tsv([]) + "1\tduplicado\n"):
        with pytest.raises(revision.DatosNoValidos):
            revision.leer_tsv(mal)


# ── Muestra ───────────────────────────────────────────────────────────────────

def _muestra(n1=30, n2=40, casi=2):
    """(filas, resumen) como las escribe medir_duplicados, con casos inventados."""
    q1, q2 = reglas.reparto_cupos(n1, n2, CUPO_S1, CUPO_S2)
    estratos = ["S1"] * q1 + ["S2"] * q2 + ["casi"] * casi
    filas = [{"estrato": e, "caseid": str(1000 + i), "primaryid": f"{1000 + i}1",
              "caseid_precedente": str(5000 + i), "primaryid_precedente": f"{5000 + i}1"}
             for i, e in enumerate(estratos)]
    filas = reglas.numerar_fichas(filas, config.CURACION_DUPLICADOS_SEMILLA)
    resumen = {"n_evaluables": 100_000, "n1": n1, "n2": n2, "lambda_s1": 0.05, "lambda_s2": 0.4,
               "recuento_orden_inverso": {"n1": n1, "n2": n2},
               "muestra_sha256": reglas.huella_muestra(filas)}
    return filas, resumen


def test_la_huella_coincide_con_la_de_las_reglas():
    filas, resumen = _muestra()
    assert len(filas) > 10  # con más de 9 fichas, el orden de texto y el numérico difieren
    leidas = revision.validar_muestra(filas[::-1], resumen)
    assert [f["ficha"] for f in leidas] == [str(i) for i in range(1, len(filas) + 1)]
    assert revision.huella_muestra(leidas) == reglas.huella_muestra(filas) == resumen["muestra_sha256"]
    assert revision.COLUMNAS_MUESTRA == reglas.COLUMNAS_MUESTRA
    assert revision.ESTRATOS + (revision.CASI,) == (reglas.ESTRICTA, reglas.RELAJADA, reglas.CASI)


@pytest.mark.parametrize("n1,n2", [(1000, 1000), (30, 1000), (1000, 40), (30, 40), (90, 0), (0, 500)])
def test_admite_el_trasvase_de_cupo(n1, n2):
    filas, resumen = _muestra(n1, n2)
    assert len(revision.validar_muestra(filas, resumen)) == len(filas)


def _cambiar(filas, **campos):
    return [{**filas[0], **campos}, *filas[1:]]


def test_muestra_que_no_es_la_preregistrada():
    filas, resumen = _muestra(1000, 1000)
    otro_estrato = "S2" if filas[0]["estrato"] != "S2" else "S1"
    for malas in ([], filas[1:], _cambiar(filas, estrato=otro_estrato), _cambiar(filas, estrato="S3"),
                  _cambiar(filas, caseid=None), _cambiar(filas, ficha="<b>"),
                  _cambiar(filas, caseid=filas[0]["caseid_precedente"]),
                  _cambiar(filas, ficha=filas[1]["ficha"]),
                  _cambiar(filas, primaryid="otro")):  # huella distinta
        with pytest.raises(revision.DatosNoValidos):
            revision.validar_muestra(malas, resumen)
    with pytest.raises(revision.DatosNoValidos):
        revision.validar_muestra(*_muestra(1000, 1000, casi=CUPO_CASI + 1))


@pytest.mark.parametrize("clave,valor", [
    ("n1", None), ("n1", True), ("n2", -1), ("n_evaluables", 0), ("n_evaluables", 5),
    ("lambda_s1", float("nan")), ("lambda_s2", "0"), ("muestra_sha256", "x"),
    ("recuento_orden_inverso", None), ("recuento_orden_inverso", {"n1": 1}),
    ("recuento_orden_inverso", {"n1": -1, "n2": 0}), ("recuento_orden_inverso", {"n1": 100_000, "n2": 1}),
])
def test_resumen_no_valido(clave, valor):
    resumen = {**_muestra()[1], clave: valor}
    with pytest.raises(revision.DatosNoValidos):
        revision.validar_resumen(resumen)


# ── Entorno inventado: plata, muestra sellada y resumen ───────────────────────

# Texto hostil que tiene que salir escapado.
MALO = '"><img src=x onerror=alert(1)></script><script>x()</script>'


def _tabla(ruta, filas, columnas, ejecucion=None):
    datos = pa.table({c: pa.array([f.get(c) for f in filas], pa.int32() if c == "ficha" else pa.string())
                      for c in columnas})
    write_deltalake(str(ruta), datos,
                    commit_properties=None if ejecucion is None else ejecucion.commit_properties())


def _plata(plata, filas):
    casos = [(f[p], f[c]) for f in filas
             for p, c in (("primaryid", "caseid"), ("primaryid_precedente", "caseid_precedente"))]
    valores = {
        "demo_curado": lambda pid, cid: {"caseid": cid, "mfr_sndr": MALO, "lit_ref": MALO, "wt": MALO,
                                         "wt_cod": "KG", "age": "30", "age_cod": "YR", "sex": "F",
                                         "event_dt": "20210301"},
        "drug_curado": lambda pid, cid: {"drug_seq": "1", "drugname": MALO, "role_cod": "PS", "lot_num": MALO},
        "reac_curado": lambda pid, cid: {"pt": MALO},
        "indi_curado": lambda pid, cid: {"indi_drug_seq": "7", "indi_pt": MALO},
        "ther_curado": lambda pid, cid: {"dsg_drug_seq": "1", "start_dt": "202103", "dur": "3",
                                         "dur_cod": MALO},
    }
    for tabla, columnas in revision.COLUMNAS_PLATA.items():
        datos = [{"primaryid": pid, **valores[tabla](pid, cid)} for pid, cid in casos]
        if tabla != "demo_curado":
            datos += datos  # las tablas hijas traen filas repetidas
        _tabla(plata / tabla, datos, columnas)


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    """Repositorio, plata y carpeta de revisión inventados, todo en tmp_path."""
    carpeta = tmp_path / "data" / "_base_1.7"
    plata = tmp_path / "data" / "plata"
    raiz = tmp_path / "repo"
    raiz.mkdir()
    monkeypatch.setattr(config, "BASE", tmp_path)
    monkeypatch.setattr(config, "RUTAS_PLATA", str(plata))
    monkeypatch.setattr(config, "RUTAS_REVISION", str(carpeta))
    monkeypatch.setattr(config, "RAIZ_REPO", raiz)
    monkeypatch.setattr(config, "LANZADOR_CANDADO", str(tmp_path / "candado" / "spark.lock"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)

    filas, resumen = _muestra()
    _plata(plata, filas)
    ejecucion = sello.Ejecucion("20261231-0123abcd", "lanzador", None, None, "duplicados",
                                RAIZ / "src" / "curacion" / "medir_duplicados.py", base=tmp_path, raiz=RAIZ)
    for tabla in revision.TABLAS_REGLA:
        ejecucion.anotar(plata / tabla)
    for tabla in revision.TABLAS_EXTRA:
        # indi y ther no van en el sello de la muestra: tienen el suyo, sobre el mismo demo.
        propia = sello.Ejecucion("20261231-0123abce", "lanzador", None, None, "curacion",
                                 RAIZ / "src" / "curacion" / "curar_indi.py", base=tmp_path, raiz=RAIZ)
        propia.anotar(plata / "demo_curado")
        datos = revision_tabla(plata / tabla)
        shutil.rmtree(plata / tabla)
        write_deltalake(str(plata / tabla), datos, commit_properties=propia.commit_properties())
    _tabla(carpeta / revision.TABLA_MUESTRA, [{**f} for f in filas], revision.COLUMNAS_MUESTRA, ejecucion)
    (carpeta / f"resumen_{ejecucion.ejecucion}.json").write_text(json.dumps(resumen), encoding="utf-8")
    return {"carpeta": carpeta, "raiz": raiz, "filas": filas, "resumen": resumen,
            "sha": resumen["muestra_sha256"]}


def revision_tabla(ruta):
    from deltalake import DeltaTable
    return DeltaTable(str(ruta)).to_pyarrow_table()


def _git(raiz, *orden):
    git = shutil.which("git")
    subprocess.run([git, "-C", str(raiz), "-c", "user.name=p", "-c", "user.email=p@example.invalid",  # nosec B603
                    "-c", "core.hooksPath=" + os.devnull, "-c", "commit.gpgsign=false", *orden],
                   check=True, capture_output=True)


def _etiquetar(entorno, etiqueta=DUP, motivo="a"):
    ruta = entorno["carpeta"] / revision.ETIQUETAS_TSV
    ruta.write_text(revision.tsv([(str(f["ficha"]), etiqueta, motivo, entorno["sha"])
                                  for f in entorno["filas"]]), encoding="utf-8")
    return ruta


# ── Fichas ────────────────────────────────────────────────────────────────────

class _Pagina(HTMLParser):
    def __init__(self, texto):
        super().__init__()
        self.etiquetas, self.atributos, self.dentro, self.cuerpo = [], [], None, {"script": "", "style": ""}
        self.feed(texto)

    def handle_starttag(self, tag, attrs):
        self.etiquetas.append(tag)
        self.atributos.extend(nombre for nombre, _ in attrs)
        self.dentro = tag

    def handle_endtag(self, tag):
        self.dentro = None

    def handle_data(self, data):
        if self.dentro in self.cuerpo:
            self.cuerpo[self.dentro] += data


def test_fichas_escapadas_y_sin_estrato(entorno, capsys):
    assert revision.main(["fichas"]) == 0
    ruta = entorno["carpeta"] / revision.FICHAS_HTML
    texto = ruta.read_text(encoding="utf-8")
    pagina = _Pagina(texto)
    assert pagina.etiquetas.count("script") == 1 and "img" not in pagina.etiquetas
    assert "onerror" not in pagina.atributos
    assert "&lt;img src=x onerror=alert(1)&gt;" in texto
    assert pagina.etiquetas.count("section") == len(entorno["filas"])
    for chivato in (r"\bS1\b", r"\bS2\b", r"\bcasi\b", "estrato", "estricta", "relajada", "jaccard",
                    "similitud", "lambda", "λ"):
        assert not re.search(chivato, texto, re.IGNORECASE), chivato
    # La CSP cubre justo el guion y el estilo que van en la página.
    for nombre in ("script", "style"):
        suma = base64.b64encode(hashlib.sha256(pagina.cuerpo[nombre].encode()).digest()).decode()
        assert f"{nombre}-src 'sha256-{suma}'" in texto
    assert "default-src 'none'" in texto
    assert (ruta.stat().st_mode & 0o777) == 0o600
    vacio = revision.leer_tsv((entorno["carpeta"] / revision.ETIQUETAS_TSV).read_text(encoding="utf-8"))
    assert [f[0] for f in vacio] == [str(i) for i in range(1, len(entorno["filas"]) + 1)]
    assert {f[1:] for f in vacio} == {("", "", entorno["sha"])}
    salida = capsys.readouterr().out
    assert not re.search(r"\b(S1|S2|lambda|λ)\b", salida)


def test_la_pagina_no_depende_del_estrato(entorno):
    filas, _, s = revision.cargar_muestra()
    ids = {f[c] for f in filas for c in ("primaryid", "primaryid_precedente")}
    casos = revision.leer_casos(ids, revision.versiones_plata(s))
    assert len(casos["reac_curado"][filas[0]["primaryid"]]) == 1  # sin filas repetidas
    cambiadas = [{**f, "estrato": "S2" if f["estrato"] == "S1" else "S1"} for f in filas]
    assert revision.pagina(cambiadas, casos, entorno["sha"], "t") == revision.pagina(
        filas, casos, entorno["sha"], "t")


def test_fichas_no_pisa_etiquetas_puestas(entorno):
    ruta = _etiquetar(entorno)
    antes = ruta.read_bytes()
    assert revision.main(["fichas"]) == 0
    assert ruta.read_bytes() == antes
    ruta.write_text(revision.tsv([("1", DUP, "a", "b" * 64)]), encoding="utf-8")
    assert revision.main(["fichas"]) == revision.SALIDA_DATOS


def test_fichas_respeta_el_candado(entorno):
    fd, _ = revision.lanzador.coger_candado(config.LANZADOR_CANDADO)
    try:
        assert revision.main(["fichas"]) == revision.SALIDA_OCUPADO
    finally:
        os.close(fd)
    assert not (entorno["carpeta"] / revision.FICHAS_HTML).exists()


@pytest.mark.parametrize("valor,unidad,esperado", [
    ("70", "KG", "70.0 kg"), ("100", "LBS", "45.4 kg (100 LBS)"), ("70", None, "70 (unidad: sin unidad)"),
    ("x", "KG", "x (unidad: KG)"), (" ", "KG", None),
])
def test_peso_en_kg(valor, unidad, esperado):
    assert revision.peso_kg(valor, unidad) == esperado


@pytest.mark.parametrize("seq", ["²", "①"])
def test_un_drug_seq_con_digitos_no_decimales_no_rompe_la_ficha(seq):
    assert seq.isdigit() and not seq.isdecimal()
    html = revision._farmacos([{"drug_seq": seq, "drugname": "x"}, {"drug_seq": "2", "drugname": "y"}], [], [])
    assert html.index(">2 ·") < html.index(f">{seq} ·")  # los no numéricos, al final


# ── validar y estimar ─────────────────────────────────────────────────────────

def test_estimar_exige_etiquetas_commiteadas(entorno, capsys):
    raiz = entorno["raiz"]
    copia = raiz / revision.COPIA_ETIQUETAS
    _git(raiz, "init", "-q")
    _git(raiz, "commit", "-q", "--allow-empty", "-m", "base")
    assert revision.main(["estimar"]) == revision.SALIDA_DATOS  # no hay copia
    _etiquetar(entorno)
    assert revision.main(["validar"]) == 0
    assert revision.main(["estimar"]) == revision.SALIDA_DATOS  # sin commit
    _git(raiz, "add", revision.COPIA_ETIQUETAS)
    assert revision.main(["estimar"]) == revision.SALIDA_DATOS  # preparada, pero sin commit
    _git(raiz, "commit", "-q", "-m", "etiquetas")
    fijada = copia.read_bytes()
    copia.write_bytes(fijada.replace(b"\ta\t", b"\tb\t", 1))
    assert revision.main(["estimar"]) == revision.SALIDA_DATOS  # tocada tras el commit
    assert not list(entorno["carpeta"].glob("estimacion_*.json"))
    copia.write_bytes(fijada)
    capsys.readouterr()
    assert revision.main(["estimar"]) == 0
    salida = json.loads(capsys.readouterr().out)
    assert salida == json.loads(next(entorno["carpeta"].glob("estimacion_*.json")).read_text(encoding="utf-8"))
    # Estratos revisados enteros (30 y 40), todos duplicados: T = 70 / |E| sin error.
    assert salida["confirmables"]["T"] == pytest.approx(70 / 100_000)
    assert salida["confirmables"]["ic95"] == pytest.approx([70 / 100_000] * 2)
    assert salida["casi_candidatos"] == {"n": 2, "duplicados": 2, "no_se_sabe": 0}
    assert salida["traza"]["muestra_sha256"] == entorno["sha"]


def test_validar_no_pisa_la_copia_commiteada(entorno):
    raiz = entorno["raiz"]
    copia = raiz / revision.COPIA_ETIQUETAS
    _git(raiz, "init", "-q")
    _git(raiz, "commit", "-q", "--allow-empty", "-m", "base")
    _etiquetar(entorno)
    revision.validar()
    primera = copia.read_bytes()
    assert MALO.encode() not in primera and b"1000" not in primera  # sin datos de casos
    _etiquetar(entorno, NO, "")
    revision.validar()  # sin commit todavía: se puede corregir
    assert copia.read_bytes() != primera
    _git(raiz, "add", revision.COPIA_ETIQUETAS)
    _git(raiz, "commit", "-q", "-m", "etiquetas")
    fijada = copia.read_bytes()
    revision.validar()  # las mismas etiquetas: no cambia nada
    assert copia.read_bytes() == fijada
    _etiquetar(entorno)
    with pytest.raises(revision.DatosNoValidos, match="no se pisa"):
        revision.validar()
    assert copia.read_bytes() == fijada
    copia.unlink()  # borrarla del disco no la libera: sigue en HEAD
    with pytest.raises(revision.DatosNoValidos, match="no se pisa"):
        revision.validar()


def test_validar_exige_todas_las_fichas(entorno):
    ruta = _etiquetar(entorno)
    ruta.write_text("\n".join(ruta.read_text(encoding="utf-8").splitlines()[:-1]) + "\n", encoding="utf-8")
    assert revision.main(["validar"]) == revision.SALIDA_DATOS
    assert revision.main(["validar", "--etiquetas", str(ruta.with_name("no.tsv"))]) == revision.SALIDA_DATOS
    assert not (entorno["raiz"] / revision.COPIA_ETIQUETAS).exists()


def test_validar_con_ruta_guarda_las_etiquetas_en_la_revision(entorno, tmp_path):
    guardadas = entorno["carpeta"] / revision.ETIQUETAS_TSV
    exportado = tmp_path / "exportado.tsv"
    exportado.write_bytes(_etiquetar(entorno).read_bytes().replace(b"\n", b"\r\n"))
    guardadas.unlink()
    assert revision.main(["validar", "--etiquetas", str(exportado)]) == 0
    assert guardadas.read_bytes() == (entorno["raiz"] / revision.COPIA_ETIQUETAS).read_bytes()
    assert (guardadas.stat().st_mode & 0o777) == 0o600


def test_validar_con_ruta_no_valida_no_toca_las_etiquetas_guardadas(entorno, tmp_path):
    antes = _etiquetar(entorno).read_bytes()
    exportado = tmp_path / "exportado.tsv"
    exportado.write_text(revision.tsv([("1", DUP, "a", entorno["sha"])]), encoding="utf-8")
    assert revision.main(["validar", "--etiquetas", str(exportado)]) == revision.SALIDA_DATOS
    assert (entorno["carpeta"] / revision.ETIQUETAS_TSV).read_bytes() == antes


@pytest.mark.parametrize("orden", ["validar", "fichas"])
def test_etiquetas_que_no_son_utf8(entorno, capsys, orden):
    ruta = entorno["carpeta"] / revision.ETIQUETAS_TSV
    ruta.write_bytes(b"ficha\tetiqueta\xff\n")
    assert revision.main([orden]) == revision.SALIDA_DATOS
    error = capsys.readouterr().err
    assert "UTF-8" in error and "Traceback" not in error


def test_un_fallo_de_lectura_sale_con_mensaje(entorno, monkeypatch, capsys):
    ruta = _etiquetar(entorno)

    def fallar(*_, **__):
        raise PermissionError(13, "Permission denied", str(ruta))

    monkeypatch.setattr(Path, "read_text", fallar)
    assert revision.main(["validar"]) == revision.SALIDA_DATOS
    error = capsys.readouterr().err
    assert "Permission denied" in error and revision.ETIQUETAS_TSV in error
    assert str(entorno["carpeta"]) not in error and "Traceback" not in error


def test_sin_muestra_sellada_no_hay_fichas(tmp_path):
    with pytest.raises(revision.DatosNoValidos, match="antes hay que medir"):
        revision.cargar_muestra(tmp_path)


# ── El proceso termina bien ───────────────────────────────────────────────────

@pytest.mark.parametrize("orden", [
    "r.cargar_muestra()",
    "r.generar_fichas()",
])
def test_el_proceso_termina_con_codigo_0(entorno, orden):
    """deltalake y pyarrow en un proceso propio: sin abortos al cerrar el intérprete."""
    codigo = (
        "import sys\n"
        "from pathlib import Path\n"
        "from src import config\n"
        "from src.analisis import duplicados_revision as r\n"
        "base = Path(sys.argv[1])\n"
        "config.BASE = base\n"
        "config.RUTAS_PLATA = str(base / 'data' / 'plata')\n"
        "config.RUTAS_REVISION = str(base / 'data' / '_base_1.7')\n"
        "config.RAIZ_REPO = base / 'repo'\n"
        f"{orden}\n"
    )
    entorno_hijo = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "GIT_OPTIONAL_LOCKS": "0"}
    for _ in range(3):  # el aborto puede no salir a la primera
        r = subprocess.run([sys.executable, "-c", codigo, str(entorno["carpeta"].parents[1])],  # nosec B603
                           cwd=RAIZ, env=entorno_hijo, capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr[-2000:]
