"""
La fase «duplicados» (1.7) de extremo a extremo, sobre casos inventados, con el
lanzador y en una base temporal, contra un oráculo en Python puro escrito a
partir del dictamen previo. Lanza Spark: solo con --referencia.

Los casos cubren las variantes del remitente y del país, EU con el EEE, menores
de 2 años, edades DEC, nulos, fechas a 0–40 días y a los desfases del azar, un
bloque de más de 1.000 casos que se parte sin perder pares y otro que se excluye
(con relleno bastante para que los afectados no pasen del 0,5 % de E).
"""

import json
import os
import random
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import pytest
from deltalake import DeltaTable, write_deltalake

from src import config, lanzador, sello
from src.curacion import duplicados_reglas as reglas
from tests.conftest import memoria_disponible_gb

referencia = pytest.mark.referencia

INICIO = date(2021, 3, 1)
TOPE = config.CURACION_DUPLICADOS_BLOQUE_MAX_CASOS
SEMILLA = config.CURACION_DUPLICADOS_SEMILLA
RELLENO = 230_000
SIN_FECHA = date.max

# (tal como llega, normalizado según §3)
REMITENTES = [
    ("Pfizer Inc.", "PFIZER"), ("PFIZER", "PFIZER"), ("Eli Lilly and Co.", "ELI LILLY"),
    ("ELI LILLY & COMPANY", "ELI LILLY"), ("CO.,LTD", "CO LTD"), ("PHARMA", "PHARMA"),
    ("Dr. Reddy's Laboratories S.A.", "DR REDDYS"), ("Bristol-Myers Squibb", "BRISTOL MYERS SQUIBB"),
    ("FDA-CTU", "FDA CTU"), ("Sandoz B.V.", "SANDOZ"), ("UNKNOWN MANUFACTURER", None), (None, None),
]
# (occr_country, reporter_country, país que se compara)
PAISES = [
    ("US", "US", "US"), ("US", None, "US"), (None, "ES", "ES"), ("COUNTRY NOT SPECIFIED", "FR", "FR"),
    (" es ", "US", "ES"), ("EU", "ES", "EU"), ("FR", "US", "FR"), (None, None, None),
]
# (age_years, age_cod, meses)
EDADES = [
    (None, None, None), (0.5, "MON", 6), (7 / 12, "MON", 7), (0.75, "MON", 9), (1.0, "YR", 12),
    (1.25, "MON", 15), (2.0, "YR", 24), (30.0, "YR", 360), (30.9, "YR", 371), (31.0, "YR", 372),
    (32.0, "YR", 384), (45.0, "YR", 540), (30.0, "DEC", None),
]


def _caso(n, rng=None, **campos):
    caso = {"caso": n, "rem": ("Pfizer Inc.", "PFIZER"), "pais": ("US", "US", "US"),
            "edad": (30.0, "YR", 360), "sexo": "F", "fecha": INICIO, "init": date(2021, 6, 1),
            "farmacos": ["f1"], "reacciones": ["r1"], "lit": None}
    caso.update(campos)
    return caso


def _casos_inventados():
    rng = random.Random(1729)
    casos = []

    def nuevo(**campos):
        casos.append(_caso(1000 + len(casos), **campos))

    for _ in range(700):
        desfase = rng.choice([0, 0, 0, 182, 357]) + rng.choice([0, 0, 0, 1, 2, 6, 7, 8, 9, 15, 30, 31])
        nuevo(rem=rng.choice(REMITENTES), pais=rng.choice(PAISES), edad=rng.choice(EDADES),
              sexo=rng.choice(["F", "F", "M", None]), fecha=INICIO + timedelta(days=desfase),
              init=rng.choice([None, date(2020, 5, 1), date(2021, 7, 1), date(2022, 1, 1)]),
              farmacos=rng.sample(["f1", "f2", "f3", "f4"], rng.choice([1, 2, 2, 3])),
              reacciones=rng.sample(["r1", "r2", "r3", "r4"], rng.choice([1, 1, 2, 3])),
              lit=rng.choice([None, None, "Autor 2021", " "]))
    # Un 1 de enero, para los picos.
    for rem in REMITENTES[:4]:
        nuevo(rem=rem, fecha=date(2022, 1, 1), farmacos=["f9"], reacciones=["r9"])
    # Bloque de más de 1.000 el día INICIO + 182, que se parte por sexo y edad sin excluirse.
    def japones(fecha, sexo, edad):
        nuevo(rem=rng.choice(REMITENTES[:8]), pais=("JP", None, "JP"), fecha=fecha, sexo=sexo, edad=edad,
              farmacos=["g1"], reacciones=["g1"])

    for _ in range(TOPE + 100):
        japones(INICIO + timedelta(days=182), rng.choice("FM"),
                rng.choice([e for e in EDADES if e[2] is not None]))
    # Alrededor, casos sueltos (también sin sexo) para las dos direcciones del azar.
    for base in (0, 3, 364, 367, 539):
        for _ in range(25):
            japones(INICIO + timedelta(days=base), rng.choice(["F", "M", None]), rng.choice(EDADES))
    # Bloque de más de 1.000 con el mismo sexo y la misma edad: se excluye.
    for i in range(TOPE + 50):
        nuevo(rem=REMITENTES[i % 8], pais=("BR", None, "BR"), farmacos=["x1"], reacciones=["x1"])
    return casos


def _escribir_plata(base, casos, relleno):
    import pyarrow as pa
    plata = base / Path(config.RUTAS_PLATA).relative_to(config.BASE)
    extra = range(5_000_000, 5_000_000 + relleno)
    nada = [None] * relleno
    demo = {
        "primaryid": [f"{c['caso']}1" for c in casos] + [f"{n}1" for n in extra],
        "caseid": [str(c["caso"]) for c in casos] + [str(n) for n in extra],
        "mfr_sndr": [c["rem"][0] for c in casos] + ["RELLENO"] * relleno,
        "occr_country": [c["pais"][0] for c in casos] + ["CN"] * relleno,
        "reporter_country": [c["pais"][1] for c in casos] + nada,
        "event_dt_parsed": [c["fecha"] for c in casos] + [INICIO] * relleno,
        "age_years": [c["edad"][0] for c in casos] + nada,
        "age_cod": [c["edad"][1] for c in casos] + nada,
        "sex": [c["sexo"] for c in casos] + ["F"] * relleno,
        "init_fda_dt": [c["init"] and f"{c['init']:%Y%m%d}" for c in casos] + nada,
        "lit_ref": [c["lit"] for c in casos] + nada,
    }
    tipos = {"event_dt_parsed": pa.date32(), "age_years": pa.float64()}
    write_deltalake(str(plata / "demo_curado"), pa.table(
        {k: pa.array(v, tipos.get(k, pa.string())) for k, v in demo.items()}))
    for tabla, columna, campo in (("drug_curado", "rxcui_pa", "farmacos"),
                                  ("reac_curado", "pt_norm", "reacciones")):
        filas = [(f"{c['caso']}1", v) for c in casos for v in c[campo] + c[campo][:1]]  # con repetidos
        filas += [(f"{n}1", f"u{n}") for n in extra]
        write_deltalake(str(plata / tabla), pa.table(
            {"primaryid": pa.array([p for p, _ in filas], pa.string()),
             columna: pa.array([v for _, v in filas], pa.string())}))


def _lanzar(base):
    """La fase «duplicados» con el lanzador y su candado, en la base temporal."""
    if memoria_disponible_gb() < config.REFERENCIA_MEMORIA_MIN_GB:
        pytest.fail("Memoria disponible insuficiente: espera y repite; no se fuerza.", pytrace=False)

    def aqui(ruta):
        return str(base / Path(ruta).relative_to(config.BASE))

    fase = next(f for f in config.LANZADOR_FASES if f["nombre"] == "duplicados")
    fase = {**fase, "entrada": [aqui(r) for r in fase["entrada"]],
            "salida": [aqui(r) for r in fase["salida"]]}
    with pytest.MonkeyPatch.context() as mp:
        for nombre in [n for n in os.environ if n.startswith("GIT_")]:
            mp.delenv(nombre)
        mp.setenv("PHARMASIGNAL_BASE", str(base))
        rc = lanzador.main(["--solo", "duplicados"], fases=[fase], fuera=[], base=base,
                           logs=aqui(config.RUTAS_LOGS), ejecuciones=aqui(config.RUTAS_EJECUCIONES))
    return rc, Path(aqui(config.RUTAS_REVISION))


# ── Oráculo ───────────────────────────────────────────────────────────────────

class Oraculo:
    def __init__(self, casos, relleno):
        self.e = [c for c in casos if c["pais"][2] and c["rem"][1]
                  and (c["edad"][2] is not None or c["sexo"])]
        self.n_e = len(self.e) + relleno
        self.n_total = len(casos) + relleno
        eee = set(config.CURACION_DUPLICADOS_PAISES_EEE)
        self.zona = {c["caso"]: "EEE" if c["pais"][2] in eee | {"EU"} else c["pais"][2] for c in self.e}
        self.eee = eee
        self.dias = Counter()
        self.sub = Counter()
        for c in self.e:
            for k in self.claves(c):
                self.dias[k, c["fecha"]] += 1
                if self.informado(c):
                    self.sub[k, c["sexo"], c["edad"][2] // 24, c["fecha"]] += 1

    def claves(self, c):
        return {(f, r, self.zona[c["caso"]]) for f in c["farmacos"] for r in c["reacciones"]}

    @staticmethod
    def informado(c):
        return c["sexo"] is not None and c["edad"][2] is not None

    def partido(self, c, k, ventana):
        d = 7 if ventana else 0
        return sum(self.dias[k, c["fecha"] + timedelta(days=i)] for i in range(-d, d + 1)) > TOPE

    def excluido(self, c, k, ventana):
        if not self.informado(c) or not self.partido(c, k, ventana):
            return False
        d = 7 if ventana else 0
        return sum(self.sub[k, c["sexo"], c["edad"][2] // 24, c["fecha"] + timedelta(days=i)]
                   for i in range(-d, d + 1)) > TOPE

    def bloqueados(self, a, b, ventana):
        """True si ninguna clave común deja comparar el par."""
        for k in self.claves(a) & self.claves(b):
            if self.excluido(a, k, ventana) or self.excluido(b, k, ventana):
                continue
            partido = self.partido(a, k, ventana) or self.partido(b, k, ventana)
            if (ventana or partido) and not (self.informado(a) and self.informado(b)):
                continue
            return False
        return True

    def compatibles(self, a, b):
        x, y = a["pais"][2], b["pais"][2]
        return x == y or (x == "EU" and y in self.eee) or (y == "EU" and x in self.eee)

    @staticmethod
    def edad(a, b, normal, menores):
        x, y = a["edad"][2], b["edad"][2]
        return x is not None and y is not None and abs(x - y) <= (menores if x < 24 and y < 24 else normal)

    @staticmethod
    def jaccard(a, b, campo):
        x, y = set(a[campo]), set(b[campo])
        return len(x & y) / len(x | y)

    def regla(self, a, b, dif):
        """«S1», «S2» o None para dos casos a «dif» días (tras el desfase)."""
        if a["rem"][1] == b["rem"][1] or not self.compatibles(a, b) or dif > 7:
            return None
        sexo_igual = a["sexo"] is not None and a["sexo"] == b["sexo"]
        if a["sexo"] and b["sexo"] and not sexo_igual:
            return None
        edad_ok = self.edad(a, b, 11, 1)
        if not edad_ok and self.informado_edad(a, b) and not self.edad(a, b, 23, 3):
            return None
        fallos = (dif > 0) + (not edad_ok) + (not sexo_igual)
        fa, fb = set(a["farmacos"]), set(b["farmacos"])
        if fallos > 1 or len(fa & fb) / min(len(fa), len(fb)) < 0.5 or not set(a["reacciones"]) & set(b["reacciones"]):
            return None
        estricta = fallos == 0 and self.jaccard(a, b, "farmacos") >= 0.5 and self.jaccard(a, b, "reacciones") >= 0.5
        return "S1" if estricta else "S2"

    @staticmethod
    def informado_edad(a, b):
        return a["edad"][2] is not None and b["edad"][2] is not None

    @staticmethod
    def orden(c):
        return (c["init"] or SIN_FECHA, c["caso"])

    def pares(self):
        """Observados: [(posterior, anterior, regla, días)]."""
        por_clave = defaultdict(list)
        for c in self.e:
            for k in self.claves(c):
                por_clave[k].append(c)
        vistos, salida = set(), []
        for grupo in por_clave.values():
            for a in grupo:
                for b in grupo:
                    dif = (b["fecha"] - a["fecha"]).days
                    if not 0 <= dif <= 7 or a is b or (a["caso"], b["caso"]) in vistos \
                            or (dif == 0 and a["caso"] > b["caso"]):
                        continue
                    vistos.add((a["caso"], b["caso"]))
                    regla = self.regla(a, b, dif)
                    if regla and not self.bloqueados(a, b, dif > 0):
                        antes, despues = sorted((a, b), key=self.orden)
                        salida.append((despues, antes, regla, dif))
        return salida

    def azar(self, centro):
        """{(regla, días reales): pares} con las fechas de un lado desplazadas."""
        por_clave = defaultdict(list)
        for c in self.e:
            for k in self.claves(c):
                por_clave[k, c["fecha"]].append(c)
        vistos, cuenta = set(), Counter()
        for (k, fecha), grupo in list(por_clave.items()):
            for d in range(centro - 7, centro + 8):
                for b in por_clave.get((k, fecha + timedelta(days=d)), []):
                    for a in grupo:
                        if (a["caso"], b["caso"]) in vistos:
                            continue
                        vistos.add((a["caso"], b["caso"]))
                        regla = self.regla(a, b, abs(d - centro))
                        if regla and not self.bloqueados(a, b, d != centro):
                            cuenta[regla, d] += 1
        return cuenta

    def precedentes(self, pares):
        mejores = {}
        for despues, antes, regla, dif in pares:
            suma = self.jaccard(despues, antes, "farmacos") + self.jaccard(despues, antes, "reacciones")
            clave = (regla != "S1", -round(suma, 12), dif, self.orden(antes))
            if despues["caso"] not in mejores or clave < mejores[despues["caso"]][0]:
                mejores[despues["caso"]] = (clave, antes, regla)
        return {str(c): (str(a["caso"]), regla) for c, (_, a, regla) in mejores.items()}

    def casi(self):
        por_clave = defaultdict(list)
        for c in self.e:
            for k in self.claves(c):
                por_clave[k].append(c)
        salida = []
        for x in sorted(self.e, key=lambda c: reglas.huella_orden(SEMILLA, c["caso"])):
            mejor = None
            for k in self.claves(x):
                for y in por_clave[k]:
                    dif = abs((x["fecha"] - y["fecha"]).days)
                    if not (8 <= dif <= 30 and self.orden(y) < self.orden(x) and y["rem"][1] != x["rem"][1]
                            and self.compatibles(x, y) and x["sexo"] and x["sexo"] == y["sexo"]
                            and self.edad(x, y, 11, 1)):
                        continue
                    suma = self.jaccard(x, y, "farmacos") + self.jaccard(x, y, "reacciones")
                    clave = (-round(suma, 12), dif, self.orden(y))
                    if mejor is None or clave < mejor[0]:
                        mejor = (clave, y)
            if mejor:
                salida.append((str(x["caso"]), str(mejor[1]["caso"])))
                if len(salida) == config.CURACION_DUPLICADOS_MUESTRA_CASI:
                    break
        return salida


# ── Pruebas ───────────────────────────────────────────────────────────────────

def _filas(carpeta, tabla):
    return DeltaTable(str(carpeta / tabla)).to_pyarrow_table().to_pylist()


@pytest.fixture(scope="module")
def medicion(tmp_path_factory):
    base = tmp_path_factory.mktemp("duplicados")
    casos = _casos_inventados()
    _escribir_plata(base, casos, RELLENO)
    rc, revision = _lanzar(base)
    assert rc == 0, "la fase falló: mira el log en la base temporal"
    resumen = next(revision.glob("resumen_*.json"))
    return base, revision, json.loads(resumen.read_text(encoding="utf-8")), Oraculo(casos, RELLENO)


@referencia
def test_recuentos_y_bloques(medicion):
    _, _, resumen, o = medicion
    assert (resumen["n_total"], resumen["n_evaluables"]) == (o.n_total, o.n_e)
    b = resumen["bloques"]
    assert b["partidos_dia"] >= 2 and b["subbloques_excluidos_dia"] == 1
    assert b["casos_afectados_excluir"] == TOPE + 50
    assert 0 < b["afectados_prop"] <= b["afectados_max_prop"]


@referencia
def test_pares_iguales_que_el_oraculo(medicion):
    _, revision, resumen, o = medicion
    esperado = {(str(d["caso"]), str(a["caso"]), regla, dif) for d, a, regla, dif in o.pares()}
    obtenido = {(f["caseid"], f["caseid_precedente"], f["regla"], f["dif_fecha_dias"])
                for f in _filas(revision, "duplicados_pares")}
    assert {r for _, _, r, _ in esperado} == {"S1", "S2"}
    assert obtenido - esperado == set() and esperado - obtenido == set()
    assert any(int(c) >= 1704 for c, *_ in obtenido), "faltan pares del bloque partido"


@referencia
def test_sobrantes_y_orden_inverso(medicion):
    _, revision, resumen, o = medicion
    pares = o.pares()
    esperado = o.precedentes(pares)
    obtenido = {f["caseid"]: (f["caseid_precedente"], f["estrato"])
                for f in _filas(revision, "duplicados_sobrantes")}
    assert obtenido == esperado
    n = Counter(r for _, r in esperado.values())
    assert (resumen["n1"], resumen["n2"]) == (n["S1"], n["S2"])
    estrictos = {a["caso"] for _, a, r, _ in pares if r == "S1"}
    anteriores = {a["caso"] for _, a, _, _ in pares}
    assert resumen["recuento_orden_inverso"] == {"n1": len(estrictos), "n2": len(anteriores - estrictos)}


@referencia
def test_diferencias_y_azar(medicion):
    _, _, resumen, o = medicion
    m = Counter((regla, dif) for _, _, regla, dif in o.pares())
    for centro in config.CURACION_DUPLICADOS_DESPLAZAMIENTOS_DIAS:
        m.update(o.azar(centro))
    esperado = {str(d): {"S1": m["S1", d], "S2": m["S2", d]} for d in reglas.diferencias_con_azar()}
    assert resumen["pares_por_diferencia"] == esperado
    assert sum(sum(esperado[str(d)].values()) for d in reglas.diferencias_con_azar() if d > 100) > 0
    for regla, clave in (("S1", "lambda_s1"), ("S2", "lambda_s2")):
        por_dia = {d: m[regla, d] for d in reglas.diferencias_con_azar()}
        assert resumen[clave] == pytest.approx(reglas.proporcion_azar(por_dia, [182, 357], 7))


@referencia
def test_desgloses(medicion):
    _, _, resumen, o = medicion
    assert set(resumen["por_pais"]) == {"CN"}
    assert resumen["por_pais"]["CN"] == {"n_total": RELLENO, "n_evaluables": RELLENO, "n1": 0, "n2": 0}
    assert sum(v["n_evaluables"] for v in resumen["por_anio"].values()) == o.n_e
    assert resumen["init_fda_dt_nulas"] == sum(c["init"] is None for c in o.e) + RELLENO
    enero = [(d, a, r) for d, a, r, _ in o.pares()
             if any((c["fecha"].month, c["fecha"].day) == (1, 1) for c in (d, a))]
    assert enero and resumen["picos"]["S1"]["uno_enero"] == sum(r == "S1" for _, _, r in enero)
    assert resumen["con_lit_ref"]["evaluables"] == sum(bool((c["lit"] or "").strip()) for c in o.e)


@referencia
def test_muestra(medicion):
    _, revision, resumen, o = medicion
    muestra = sorted(_filas(revision, "duplicados_muestra"), key=lambda f: f["ficha"])
    precedentes = o.precedentes(o.pares())
    q = dict(zip(("S1", "S2"), reglas.reparto_cupos(resumen["n1"], resumen["n2"], 80, 100)))
    for estrato in ("S1", "S2"):
        orden = sorted((c for c, (_, r) in precedentes.items() if r == estrato),
                       key=lambda c: reglas.huella_orden(SEMILLA, c))
        assert {f["caseid"] for f in muestra if f["estrato"] == estrato} == set(orden[:q[estrato]])
    casi = [(f["caseid"], f["caseid_precedente"]) for f in muestra if f["estrato"] == "casi"]
    assert sorted(casi) == sorted(o.casi()) and casi
    assert muestra == sorted(reglas.numerar_fichas(muestra, SEMILLA), key=lambda f: f["ficha"])
    assert resumen["muestra_sha256"] == reglas.huella_muestra(muestra)


@referencia
def test_tablas_selladas(medicion):
    base, revision, resumen, _ = medicion
    for tabla in ("duplicados_pares", "duplicados_sobrantes", "duplicados_muestra"):
        s = sello.leer(revision / tabla, base=base)
        assert s["ejecucion"] == resumen["ejecucion"] and s["fase"] == "duplicados"
        assert {Path(r).name for r in s["entradas"]} == {"demo_curado", "drug_curado", "reac_curado"}


@referencia
def test_la_salida_no_ensena_estratos(medicion):
    base = medicion[0]
    log = next((base / Path(config.RUTAS_LOGS).relative_to(config.BASE)).glob("*_duplicados.log"))
    texto = log.read_text(encoding="utf-8")
    assert not re.search(r"\b(S1|S2|N1:|lambda|λ)\b", texto)


@referencia
def test_con_etiquetas_no_regenera(medicion):
    base, revision, *_ = medicion
    antes = DeltaTable(str(revision / "duplicados_muestra")).version()
    etiquetas = revision / "etiquetas.tsv"
    etiquetas.write_text("ficha\tetiqueta\tmotivo\tmuestra_sha256\n1\tduplicado\ta\tx\n", encoding="utf-8")
    try:
        rc, _ = _lanzar(base)
    finally:
        etiquetas.unlink()
    assert rc == 5
    assert DeltaTable(str(revision / "duplicados_muestra")).version() == antes


@referencia
def test_para_si_los_bloques_afectan_demasiado(tmp_path):
    casos = [_caso(i, rem=REMITENTES[i % 4], sexo=None if i % 2 else "F") for i in range(1, 2 * TOPE + 200)]
    _escribir_plata(tmp_path, casos, 0)
    rc, revision = _lanzar(tmp_path)
    assert rc == 4
    assert not list(revision.glob("duplicados_*"))
    resumen = json.loads(next(revision.glob("resumen_*.json")).read_text(encoding="utf-8"))
    assert set(resumen) == {"ejecucion", "n_total", "n_evaluables", "bloques"}
    b = resumen["bloques"]
    assert b["casos_afectados"] == len(casos)
    assert b["casos_afectados_partir"] == sum(c["sexo"] is None for c in casos)
    assert b["casos_afectados_excluir"] == sum(c["sexo"] is not None for c in casos)
