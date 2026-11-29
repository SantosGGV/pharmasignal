"""
calcular_esperado.py

Calcula tests/referencia/esperado.json, las cifras que la prueba de referencia
(tarea 0.5) espera del pipeline sobre la muestra sintética.

- Solo biblioteca estándar. No importa src/, pyspark ni scripts/, ni el
  generador de la muestra: lee los ficheros de la muestra partiendo cada línea
  por `$`.
- Bronce y plata salen de la especificación de tests/referencia/LEEME.md
  («Especificación de plata», reglas I1-I4, D1-D7, A1, R1-R7, P1, O1, N1, T1, S1,
  G1 y G2). Oro sale solo de docs/criterio.md («Tabla 2x2 y corrección» y
  «Señal global»), con los umbrales de su tabla criterio:valores, que
  tests/test_criterio.py compara con config.toml.
- Medidas según su definición publicada: PRR y chi cuadrado de Evans, Waller y
  Davis (2001), Pharmacoepidemiol Drug Saf 10:483-486; ROR y su IC95 por el
  método de Woolf, como en Rothman, Lanes y Sacks (2004), Pharmacoepidemiol Drug
  Saf 13:519-523, y van Puijenbroek et al. (2002). La corrección de las casillas
  es la de criterio.md, no la de esos artículos.
- Aritmética exacta: Fraction en conteos, PRR, ROR y chi cuadrado; Decimal a 50
  cifras en el logaritmo, la raíz y la exponencial del IC. A float solo al
  escribir.
- Reproduce el comportamiento actual, también los fallos conocidos de
  criterio.md que la muestra ejercita; cada uno queda en `fallos_fijados` con el
  inicio literal de su fila en «Fallos conocidos».

Los datos son sintéticos: una señal de la muestra es un artefacto de su diseño y
no significa nada clínico. Una señal no es causalidad.

Uso:
    python tests/referencia/calcular_esperado.py                 escribe esperado.json
    python tests/referencia/calcular_esperado.py --d-corregida   lo imprime con d real + 0,5 y no escribe
"""

import argparse
import datetime
import json
import re
import sys
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CARPETA = Path(__file__).resolve().parent
MUESTRA = CARPETA / "muestra"
LEEME = CARPETA / "LEEME.md"
CRITERIO = RAIZ / "docs" / "criterio.md"
ESPERADO = CARPETA / "esperado.json"

TABLAS = ("DEMO", "DRUG", "REAC", "OUTC", "INDI", "THER", "RPSR")
AVISO = ("Datos sintéticos: las señales de la muestra son artefactos de su diseño y no "
         "significan nada clínico. Una señal es una hipótesis de trabajo, no una prueba "
         "de causalidad.")

# Fórmula de docs/criterio.md («Otros umbrales no están en config.toml»).
CORRECCION = Fraction(1, 2)
Z_IC95 = Decimal("1.96")
PRECISION = 50

# Nombres de relleno del diseño (LEEME, «Diseño»): se resumen en vez de listarse.
RELLENO_FARMACO = re.compile(r"farmaco relleno \d{4}")
RELLENO_REACCION = re.compile(r"reaccion (relleno|unica) \d{4}")

# Fallos conocidos de criterio.md que el esperado reproduce (ADR D6). `inicio` es
# el comienzo literal de su fila en «Fallos conocidos»; `destino`, la tarea.
FALLOS = [
    {"id": "d_menos_1",
     "regla": "d = N − a − b − c + 0,5 con a, b y c ya corregidas (d real − 1), y χ² con N "
              "(los reportes con pares), no con la suma de las casillas corregidas",
     "inicio": "`d` sin +0,5: queda en d real − 1",
     "destino": "1.4"},
    {"id": "drugname_espacio_final",
     "regla": "R6: tras quitar la puntuación final no se vuelve a recortar",
     "inicio": "`drugname_norm` puede acabar en espacio: «FARMACO X .» da «farmaco x »",
     "destino": "1.1"},
    {"id": "puntuacion_final",
     "regla": "R5 y R2: solo se quita `[.,;]+$` (el guion final se queda) y un paréntesis sin cerrar se queda",
     "inicio": "La puntuación final que se quita es solo `[.,;]+$` (`curar_drug.py`:106)",
     "destino": "1.1"},
    {"id": "pais_solo_espacios",
     "regla": "D4 y G1: un reporter_country de solo espacios queda como texto vacío y es NACIONAL",
     "inicio": "Un `reporter_country` de solo espacios queda como `\"\"` y acaba en nivel `NACIONAL`",
     "destino": "1.12"},
    {"id": "age_cod_sin_normalizar",
     "regla": "D2: age_cod se compara tal cual; «yr», « YR» y «HR» dan age_years nula",
     "inicio": "`age_cod` se compara sin normalizar: «yr», « YR» o «HR» dan edad nula",
     "destino": "0.6"},
]


# --- Lectura -----------------------------------------------------------------

def _bloque(texto, marca):
    return texto.split(f"<!-- {marca}:inicio -->", 1)[1].split(f"<!-- {marca}:fin -->", 1)[0]


def umbrales(ruta=CRITERIO):
    """Umbrales de [senal] y trimestres_recodificados, de la tabla criterio:valores."""
    tabla = _bloque(Path(ruta).read_text(encoding="utf-8"), "criterio:valores")
    valores = dict(re.findall(r"^\|\s*`([a-z_]+\.[a-z_0-9]+)`\s*\|\s*`([^`]+)`", tabla, re.M))
    return {
        "prr_min": Fraction(valores["senal.prr_min"]),
        "casos_min": int(valores["senal.casos_min"]),
        "chi2_min": Fraction(valores["senal.chi2_min"]),
        "ror_ic_inf_umbral": Fraction(valores["senal.ror_ic_inf_umbral"]),
        "trimestres_recodificados": json.loads(valores["geografia.trimestres_recodificados"]),
    }


def leer_bronce(muestra=MUESTRA):
    """{TABLA: [fila]} según I1-I4. Cada fila es un dict de texto o None (vacío)."""
    bronce = {}
    for tabla in TABLAS:
        filas = []
        # I1: faers_ascii_*/ASCII/<TABLA>*.txt, ordenados por nombre.
        for ruta in sorted(Path(muestra).glob(f"faers_ascii_*/ASCII/{tabla}*.txt")):
            trimestre = ruta.parent.parent.name.removeprefix("faers_ascii_")  # I3
            lineas = ruta.read_bytes().decode("ascii").split("\n")
            if lineas[-1] == "":
                lineas.pop()
            # I2: LF y CRLF valen; cabecera en la primera línea y separador `$`.
            lineas = [linea.removesuffix("\r") for linea in lineas]
            columnas = lineas[0].split("$")
            for linea in lineas[1:]:
                valores = linea.split("$")
                if len(valores) != len(columnas):
                    raise ValueError(f"{ruta.name}: {len(valores)} campos, no {len(columnas)}")
                # I2: un campo vacío es nulo; uno de solo espacios se queda tal cual.
                fila = {c: (v if v != "" else None) for c, v in zip(columnas, valores)}
                fila["trimestre"] = trimestre
                filas.append(fila)
        bronce[tabla] = filas  # I4: se unen por nombre de columna
    return bronce


# --- Plata (LEEME, «Especificación de plata») ----------------------------------

def _recortar(s):
    # trim de Spark: solo el espacio ASCII (la muestra no tiene otros).
    return None if s is None else s.strip(" ")


def _mayusculas_recortado(s):
    return None if s is None else s.strip(" ").upper()


def _colapsar(s):
    return re.sub(r"\s+", " ", s, flags=re.ASCII)


def _fecha(s):
    """`yyyyMMdd` estricto; cualquier otra cosa, nula (D6, D7 y T1)."""
    if s is None or not re.fullmatch(r"\d{8}", s):
        return None
    try:
        return datetime.date(int(s[:4]), int(s[4:6]), int(s[6:]))
    except ValueError:
        return None


def edad_en_anos(age, age_cod):
    """D2 y D3: Fraction o None."""
    factor = {"YR": Fraction(1), "DEC": Fraction(10), "MON": Fraction(1, 12),
              "WK": Fraction(1, 52), "DY": Fraction(1, 365)}.get(age_cod)
    if factor is None or age is None:
        return None
    edad = Fraction(age) * factor
    return edad if 0 <= edad <= 120 else None


def sexo(s):
    """D5."""
    s = _mayusculas_recortado(s)
    return "M" if s in ("M", "MALE", "1") else "F" if s in ("F", "FEMALE", "2") else None


def rol(s):
    """R1."""
    s = _mayusculas_recortado(s)
    return s if s in ("PS", "SS", "C", "I") else "UNK"


def drugname_norm(nombre):
    """R2-R6, en su orden. None si el nombre es nulo."""
    if nombre is None:
        return None
    s = re.sub(r"\s*\(.*?\)", "", nombre, flags=re.ASCII)  # R2
    s = s.lower().strip(" ")                               # R3 y R4 (trim: solo el espacio ASCII)
    s = re.sub(r"[.,;]+$", "", s)                          # R5
    return _colapsar(s)                                    # R6, sin recortar otra vez


def pt_norm(pt):
    """P1 y N1: espacios colapsados, minúsculas y recortado."""
    return None if pt is None else _recortar(_colapsar(pt).lower())


def nivel_geografico(pais):
    """G1, sobre reporter_country ya normalizado."""
    if pais == "EU":
        return "SUPRANACIONAL"
    if pais is None or pais in ("COUNTRY NOT SPECIFIED", "A1"):
        return "NO_ESPECIFICADO"
    return "NACIONAL"


def curar(bronce, trimestres_recodificados):
    """Tablas de plata según la especificación: {tabla: [fila]}."""
    # D1: una fila por caseid, la de mayor caseversion como entero.
    ultima = {}
    for f in bronce["DEMO"]:
        v = int(f["caseversion"])
        previa = ultima.get(f["caseid"])
        if previa is not None and int(previa["caseversion"]) == v:
            raise ValueError(f"empate de caseversion en {f['caseid']}: la muestra no debe tenerlo")
        if previa is None or v > int(previa["caseversion"]):
            ultima[f["caseid"]] = f
    demo = []
    for f in sorted(ultima.values(), key=lambda f: f["primaryid"]):
        g = dict(f)
        g["age_years"] = edad_en_anos(f["age"], f["age_cod"])                 # D2 y D3
        g["reporter_country"] = _mayusculas_recortado(f["reporter_country"])  # D4
        g["occr_country"] = _mayusculas_recortado(f["occr_country"])
        g["sex"] = sexo(f["sex"])                                             # D5
        g["fda_dt_parsed"] = _fecha(f["fda_dt"])                              # D6
        evento = None if f["event_dt"] is None else f["event_dt"].split(",", 1)[0]
        g["event_dt_parsed"] = _fecha(evento)                                 # D7
        demo.append(g)
    validos = {f["primaryid"] for f in demo}

    def alinear(tabla):  # A1
        return [dict(f) for f in bronce[tabla] if f["primaryid"] in validos]

    drug = []
    for f in alinear("DRUG"):
        f["rol"] = rol(f["role_cod"])
        f["drugname_norm"] = drugname_norm(f["drugname"])
        if f["drugname_norm"]:  # R7
            drug.append(f)
    reac = []
    for f in alinear("REAC"):
        f["pt_norm"] = pt_norm(f["pt"])
        if f["pt_norm"]:  # P1
            reac.append(f)
    outc = []
    for f in alinear("OUTC"):
        f["outc_cod_norm"] = _mayusculas_recortado(f["outc_cod"])
        if f["outc_cod_norm"]:  # O1
            outc.append(f)
    indi = []
    for f in alinear("INDI"):
        f["indi_pt_norm"] = pt_norm(f["indi_pt"])
        if f["indi_pt_norm"]:  # N1
            indi.append(f)
    ther = []
    for f in alinear("THER"):  # T1: no se descarta ninguna fila
        f["start_dt_parsed"], f["end_dt_parsed"] = _fecha(f["start_dt"]), _fecha(f["end_dt"])
        dias = None
        if f["start_dt_parsed"] and f["end_dt_parsed"]:
            dias = (f["end_dt_parsed"] - f["start_dt_parsed"]).days
        f["duracion_dias"] = dias if dias is not None and 0 <= dias <= 7300 else None
        ther.append(f)
    rpsr = []
    for f in alinear("RPSR"):
        f["rpsr_cod_norm"] = _mayusculas_recortado(f["rpsr_cod"])
        if f["rpsr_cod_norm"]:  # S1
            rpsr.append(f)
    demo_geo = []
    for f in demo:
        g = dict(f)
        g["nivel_geografico"] = nivel_geografico(f["reporter_country"])      # G1
        g["geo_analizable"] = f["trimestre"] not in trimestres_recodificados  # G2
        demo_geo.append(g)
    return {"demo_curado": demo, "drug_curado": drug, "reac_curado": reac, "outc_curado": outc,
            "indi_curado": indi, "ther_curado": ther, "rpsr_curado": rpsr, "demo_geo": demo_geo}


# --- Oro (docs/criterio.md) -----------------------------------------------------

def pares(plata):
    """(primaryid, drugname_norm, pt_norm) distintos, solo con el sospechoso primario."""
    farmacos, reacciones = {}, {}
    for f in plata["drug_curado"]:
        if f["rol"] == "PS":
            farmacos.setdefault(f["primaryid"], set()).add(f["drugname_norm"])
    for f in plata["reac_curado"]:
        reacciones.setdefault(f["primaryid"], set()).add(f["pt_norm"])
    return {(p, d, r) for p in farmacos.keys() & reacciones.keys()
            for d in farmacos[p] for r in reacciones[p]}


def _decimal(x):
    return Decimal(x.numerator) / Decimal(x.denominator)


def medidas(n, a_real, b_real, c_real, u, d_corregida=False):
    """Fila de la tabla 2x2 corregida y sus medidas, exactas.

    criterio.md: +0,5 en a, b y c; d = N − a − b − c + 0,5 con a, b y c ya
    corregidas (d real − 1, fallo conocido con destino 1.4). Con
    d_corregida=True, d = d real + 0,5. χ² lleva N en los dos casos.
    """
    a, b, c = (Fraction(x) + CORRECCION for x in (a_real, b_real, c_real))
    if d_corregida:
        d = Fraction(n - a_real - b_real - c_real) + CORRECCION
    else:
        d = n - a - b - c + CORRECCION
    prr = (a / (a + b)) / (c / (c + d))
    ror = (a * d) / (b * c)
    chi2 = n * (a * d - b * c) ** 2 / ((a + b) * (c + d) * (a + c) * (b + d))
    with localcontext() as ctx:
        ctx.prec = PRECISION
        se = sum((1 / _decimal(x) for x in (a, b, c, d)), Decimal(0)).sqrt()
        ln_ror = _decimal(ror).ln()
        ic_inf = (ln_ror - Z_IC95 * se).exp()
        ic_sup = (ln_ror + Z_IC95 * se).exp()
        ror_sig = ic_inf > _decimal(u["ror_ic_inf_umbral"])
    es_senal = prr >= u["prr_min"] and a_real >= u["casos_min"] and chi2 >= u["chi2_min"]
    return {"a": a, "b": b, "c": c, "d": d, "prr": prr, "ror": ror, "ror_ic_inf": ic_inf,
            "ror_ic_sup": ic_sup, "chi2": chi2, "es_senal": es_senal, "ror_significativo": ror_sig}


def oro(plata, u, d_corregida=False):
    """N y las filas de senales_prr_ror (combinaciones con a ≥ casos_min)."""
    todos = pares(plata)
    n = len({p for p, _, _ in todos})
    por_par, por_farmaco, por_reaccion = {}, {}, {}
    for p, d, r in todos:
        por_par.setdefault((d, r), set()).add(p)
        por_farmaco.setdefault(d, set()).add(p)
        por_reaccion.setdefault(r, set()).add(p)
    casillas = {k: (len(v), len(por_farmaco[k[0]]) - len(v), len(por_reaccion[k[1]]) - len(v))
                for k, v in por_par.items()}
    filas = []
    for (farmaco, reaccion), (a, b, c) in sorted(casillas.items()):
        # Las combinaciones por debajo del mínimo se descartan antes de corregir.
        if a >= u["casos_min"]:
            filas.append({"drugname_norm": farmaco, "pt_norm": reaccion,
                          **medidas(n, a, b, c, u, d_corregida)})
    return n, casillas, filas


# --- Contraste con el diseño del LEEME ----------------------------------------

def diseno(ruta=LEEME):
    """N y la tabla de diseño del LEEME: {(fármaco, reacción): fila}."""
    texto = Path(ruta).read_text(encoding="utf-8")
    marca = re.search(r"\*\*N = (\d+)\*\*", texto)
    assert marca is not None, "el LEEME no declara N"
    n = int(marca.group(1))
    filas = {}
    for linea in _bloque(texto, "referencia:diseno").splitlines():
        celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
        if len(celdas) != 9 or not celdas[3].isdigit():
            continue
        letra = celdas[1].lower()
        filas[(f"farmaco {letra}", f"reaccion {letra}")] = {
            "caso": celdas[0], "abcd": tuple(int(x) for x in celdas[3:7]),
            "es_senal": celdas[7], "ror_significativo": celdas[8]}
    return n, filas


def contrastar(n, casillas, filas, u, ruta=LEEME):
    """Falla si las cifras calculadas no son las de la tabla de diseño del LEEME."""
    n_diseno, tabla = diseno(ruta)
    errores = []
    if n != n_diseno:
        errores.append(f"N = {n}, el LEEME dice {n_diseno}")
    evaluadas = {(f["drugname_norm"], f["pt_norm"]): f for f in filas}
    esperadas = {k for k, v in tabla.items() if v["abcd"][0] >= u["casos_min"]}
    if set(evaluadas) != esperadas:
        errores.append(f"combinaciones con a ≥ casos_min distintas del diseño: {sorted(set(evaluadas) ^ esperadas)}")
    for clave, v in tabla.items():
        a, b, c = casillas.get(clave, (0, 0, 0))
        if (a, b, c, n - a - b - c) != v["abcd"]:
            errores.append(f"{v['caso']}: casillas {(a, b, c, n - a - b - c)}, el LEEME dice {v['abcd']}")
        if clave in evaluadas:
            for columna in ("es_senal", "ror_significativo"):
                calculado = "sí" if evaluadas[clave][columna] else "no"
                if v[columna] != calculado:
                    errores.append(f"{v['caso']}: {columna} {calculado}, el LEEME dice {v[columna]}")
    if errores:
        raise AssertionError("el esperado no cuadra con el diseño del LEEME:\n  " + "\n  ".join(errores))
    return {clave: v["caso"] for clave, v in tabla.items()}


# --- Resumen ---------------------------------------------------------------------

def _valor(x):
    if isinstance(x, (Fraction, Decimal)):
        return float(x)
    if isinstance(x, datetime.date):
        return x.isoformat()
    return x


def distribucion(filas, columna, excluir=None):
    """[[valor, filas], ...] ordenado, con None (nulo) primero."""
    conteo = {}
    for f in filas:
        v = f[columna]
        if excluir is not None and v is not None and excluir.fullmatch(v):
            continue
        conteo[v] = conteo.get(v, 0) + 1
    orden = sorted(conteo, key=lambda v: (v is not None, v if v is not None else 0))
    return [[_valor(v), conteo[v]] for v in orden]


def _relleno(filas, columna, patron):
    valores = [f[columna] for f in filas if patron.fullmatch(f[columna])]
    return {"filas": len(valores), "distintos": len(set(valores))}


def _base(filas):
    return {"filas": len(filas), "primaryid_distintos": len({f["primaryid"] for f in filas}),
            "por_trimestre": distribucion(filas, "trimestre")}


def resumen_plata(plata):
    demo, drug, reac = plata["demo_curado"], plata["drug_curado"], plata["reac_curado"]
    ther, geo = plata["ther_curado"], plata["demo_geo"]
    return {
        "demo_curado": {
            **_base(demo), "caseid_distintos": len({f["caseid"] for f in demo}),
            "caseversion": distribucion(demo, "caseversion"),
            "sex": distribucion(demo, "sex"),
            "age_years_nulos": sum(f["age_years"] is None for f in demo),
            "age_years": distribucion(demo, "age_years"),
            "reporter_country": distribucion(demo, "reporter_country"),
            "occr_country": distribucion(demo, "occr_country"),
            "fda_dt_parsed_nulos": sum(f["fda_dt_parsed"] is None for f in demo),
            "event_dt_parsed_nulos": sum(f["event_dt_parsed"] is None for f in demo),
        },
        "drug_curado": {
            **_base(drug), "rol": distribucion(drug, "rol"),
            "drugname_norm_distintos": len({f["drugname_norm"] for f in drug}),
            "drugname_norm": distribucion(drug, "drugname_norm", RELLENO_FARMACO),
            "drugname_norm_relleno": _relleno(drug, "drugname_norm", RELLENO_FARMACO),
        },
        "reac_curado": {
            **_base(reac), "pt_norm_distintos": len({f["pt_norm"] for f in reac}),
            "pt_norm": distribucion(reac, "pt_norm", RELLENO_REACCION),
            "pt_norm_relleno": _relleno(reac, "pt_norm", RELLENO_REACCION),
        },
        "outc_curado": {**_base(plata["outc_curado"]),
                        "outc_cod_norm": distribucion(plata["outc_curado"], "outc_cod_norm")},
        "indi_curado": {**_base(plata["indi_curado"]),
                        "indi_pt_norm": distribucion(plata["indi_curado"], "indi_pt_norm")},
        "ther_curado": {
            **_base(ther),
            "start_dt_parsed_nulos": sum(f["start_dt_parsed"] is None for f in ther),
            "end_dt_parsed_nulos": sum(f["end_dt_parsed"] is None for f in ther),
            "duracion_dias": distribucion(ther, "duracion_dias"),
        },
        "rpsr_curado": {**_base(plata["rpsr_curado"]),
                        "rpsr_cod_norm": distribucion(plata["rpsr_curado"], "rpsr_cod_norm")},
        "demo_geo": {
            **_base(geo),
            "nivel_geografico": distribucion(geo, "nivel_geografico"),
            "geo_analizable": distribucion(geo, "geo_analizable"),
            "nivel_por_trimestre": [[q, distribucion([f for f in geo if f["trimestre"] == q], "nivel_geografico")]
                                    for q in sorted({f["trimestre"] for f in geo})],
        },
    }


def fallos_fijados(plata, n, filas, d_corregida):
    """Los fallos de FALLOS con lo que dejan en la muestra."""
    drug, demo, geo = plata["drug_curado"], plata["demo_curado"], plata["demo_geo"]
    nombres = {f["drugname_norm"] for f in drug}
    en_muestra = {
        "d_menos_1": {"d_corregida": d_corregida, "n": n,
                      # Sin corregir d, las cuatro casillas suman N + 0,5 en todas las filas.
                      "suma_casillas_corregidas": sorted({float(f["a"] + f["b"] + f["c"] + f["d"])
                                                          for f in filas})},
        "drugname_espacio_final": {"drugname_norm": sorted(x for x in nombres if x != x.rstrip(" "))},
        "puntuacion_final": {"drugname_norm": sorted(x for x in nombres if x.endswith("-") or
                                                     ("(" in x and ")" not in x))},
        "pais_solo_espacios": {"filas": sum(f["reporter_country"] == "" for f in geo),
                               "nivel_geografico": sorted({f["nivel_geografico"] for f in geo
                                                           if f["reporter_country"] == ""})},
        "age_cod_sin_normalizar": {
            "age_cod": sorted({f["age_cod"] for f in demo if f["age_cod"] in ("yr", " YR", "HR")}),
            "filas": sum(f["age_cod"] in ("yr", " YR", "HR") for f in demo),
            "age_years_nulos": sum(f["age_cod"] in ("yr", " YR", "HR") and f["age_years"] is None for f in demo)},
    }
    return [{**f, "en_la_muestra": en_muestra[f["id"]]} for f in FALLOS]


def calcular(muestra=MUESTRA, d_corregida=False):
    """Devuelve el esperado como dict listo para JSON."""
    u = umbrales()
    bronce = leer_bronce(muestra)
    plata = curar(bronce, u["trimestres_recodificados"])
    n, casillas, filas = oro(plata, u, d_corregida)
    casos = contrastar(n, casillas, filas, u) if not d_corregida else {}
    senales = sum(f["es_senal"] for f in filas)
    ror_sig = sum(f["ror_significativo"] for f in filas)
    ambas = sum(f["es_senal"] and f["ror_significativo"] for f in filas)
    return {
        "aviso": AVISO,
        "fuentes": {"muestra": "tests/referencia/muestra", "plata": "tests/referencia/LEEME.md",
                    "oro": "docs/criterio.md", "umbrales": "docs/criterio.md (criterio:valores)"},
        "d_corregida": d_corregida,
        "umbrales": {
            "senal": {"prr_min": float(u["prr_min"]), "casos_min": u["casos_min"],
                      "chi2_min": float(u["chi2_min"]), "ror_ic_inf_umbral": float(u["ror_ic_inf_umbral"])},
            "geografia": {"trimestres_recodificados": u["trimestres_recodificados"]},
        },
        "bronce": {t.lower(): {"filas": len(bronce[t]), "por_trimestre": distribucion(bronce[t], "trimestre")}
                   for t in TABLAS},
        "plata": resumen_plata(plata),
        "oro": {
            "senales_prr_ror": {
                "n": n, "combinaciones": len(filas), "senales": senales, "ror_significativas": ror_sig,
                "senal_y_ror": ambas,
                "filas": [{"caso": casos.get((f["drugname_norm"], f["pt_norm"])),
                           **{k: _valor(v) for k, v in f.items()}} for f in filas],
            },
        },
        "fallos_fijados": fallos_fijados(plata, n, filas, d_corregida),
    }


def serializar(esperado):
    return json.dumps(esperado, ensure_ascii=False, indent=1) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Calcula el esperado de la prueba de referencia.")
    parser.add_argument("--d-corregida", action="store_true",
                        help="d = d real + 0,5; imprime el resultado y no escribe esperado.json")
    args = parser.parse_args(argv)
    esperado = calcular(d_corregida=args.d_corregida)
    if args.d_corregida:
        sys.stdout.write(serializar(esperado))
        return 0
    ESPERADO.write_text(serializar(esperado), encoding="utf-8")
    o = esperado["oro"]["senales_prr_ror"]
    print(f"{ESPERADO.relative_to(RAIZ)}: N = {o['n']}, {o['combinaciones']} combinaciones, "
          f"{o['senales']} señales según el criterio PRR, {o['ror_significativas']} con ROR "
          f"significativo y {o['senal_y_ror']} con las dos.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
