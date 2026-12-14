"""
calculo_independiente.py

Segundo cálculo de las cifras de la prueba de referencia (tarea 0.5), en pandas
y en coma flotante, para contrastar tests/referencia/esperado.json y para la
falsación: cada regla del pipeline es un argumento de `calcular` y cada
mutación declarada en el LEEME («Mutaciones») tiene que mover al menos una cifra.

- Escrito aparte: no importa src/, pyspark, scripts/, el generador ni
  calcular_esperado.py, y no copia prr_ror.py. Sigue la especificación de
  plata de tests/referencia/LEEME.md y la fórmula de docs/criterio.md
  («Tabla 2x2 y corrección» y «Señal global»), con los umbrales de su tabla
  criterio:valores.
- Semántica de Spark al leer (dictamen previo, condición 5): todo como texto
  (`dtype=str`, `keep_default_na=False`) y solo el campo vacío es nulo, con la
  conversión a mano. «NA» (Namibia) es un país, no un nulo.
- Medidas: PRR y chi cuadrado de Evans, Waller y Davis (2001); ROR y su IC95 de
  Woolf, como en Rothman, Lanes y Sacks (2004). La corrección de las casillas es
  la de criterio.md, con el fallo conocido de d = d real − 1 (destino 1.4)
  mientras `d_corregida` sea falso.

Los datos son sintéticos: una señal de la muestra es un artefacto de su diseño y
no significa nada clínico. Una señal no es causalidad.
"""

import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[2]
MUESTRA = Path(__file__).resolve().parent / "muestra"
CRITERIO = RAIZ / "docs" / "criterio.md"

TABLAS = ["DEMO", "DRUG", "REAC", "OUTC", "INDI", "THER", "RPSR"]
# HR: 8760 horas por año (dictamen de la 1.0, D5), a mano y sin leer config.toml.
FACTOR_EDAD = {"YR": ("*", 1.0), "DEC": ("*", 10.0), "MON": ("/", 12.0), "WK": ("/", 52.0),
               "DY": ("/", 365.0), "HR": ("/", 8760.0)}
ROLES = {"PS", "SS", "C", "I"}
RELLENO_FARMACO = r"farmaco relleno \d{4}"
RELLENO_REACCION = r"reaccion (?:relleno|unica) \d{4}"

# Reglas del comportamiento actual. Cada mutación cambia una.
REGLAS = {
    "prr_min": None,                  # None: el de criterio.md
    "chi2_min": None,
    "ror_ic_inf_umbral": None,
    "casos_min": None,
    "trimestres_recodificados": None,
    "correccion": 0.5,                # casillas a, b y c (y el término de d)
    "d_corregida": False,             # True: d = d real + 0,5
    "chi2_n_extra": 0.0,              # 0,5: χ² con N + 0,5
    "yates": False,                   # χ² con la corrección de Yates
    "n_base": "pares",                # "demo": N = todos los reportes de demo_curado
    "contar": "reportes",             # "filas": a, a + b y a + c cuentan filas de pares
    "roles": ("PS",),                 # roles que entran en los pares
    "excluir_eliminados": True,       # 1.0: sacar los caseid de las listas de la FDA antes de deduplicar
    "deduplicar": True,
    "desempate_trimestre": "desc",    # 1.0: con caseversion igual gana el trimestre más reciente; "asc", el más antiguo
    "hr_a_anos": True,                # 1.0: HR se convierte a años
    "horas_por_anio": 8760.0,
    "caseversion_texto": False,       # ordenar caseversion como texto
    "alinear": True,                  # DRUG y REAC solo con primaryid de demo_curado
    "quitar_parentesis": True,
    "pt_minusculas": True,
}


def leer_umbrales(ruta=CRITERIO):
    texto = Path(ruta).read_text(encoding="utf-8")
    inicio = texto.index("<!-- criterio:valores:inicio -->")
    fin = texto.index("<!-- criterio:valores:fin -->")
    valores = {}
    for linea in texto[inicio:fin].splitlines():
        m = re.match(r"\|\s*`(senal\.\w+|geografia\.trimestres_recodificados)`\s*\|\s*`(.+?)`\s*\|", linea)
        if m:
            valores[m.group(1).split(".", 1)[1]] = json.loads(m.group(2))
    return valores


def _leer_eliminados(muestra):
    """Listas de eliminados (1.0): (caseid de cada línea válida con su trimestre, líneas vacías).

    Con `str.splitlines` y `strip`, aparte de la lectura de calcular_esperado.py.
    """
    filas, vacias = [], 0
    for carpeta in sorted(Path(muestra).glob("faers_ascii_*")):
        ficheros = [f for f in carpeta.glob("*/*.txt") if f.parent.name.lower() == "deleted"]
        assert len(ficheros) == 1, (carpeta, ficheros)
        for linea in ficheros[0].read_text(encoding="ascii").splitlines():
            id_ = linea.strip()
            if not id_:
                vacias += 1
            else:
                filas.append((id_ if re.fullmatch(r"[0-9]{1,9}", id_) else None,
                              carpeta.name.replace("faers_ascii_", "")))
    return filas, vacias


def _leer(muestra, tabla):
    """Una tabla de bronce: todo texto, «» como nulo y la columna trimestre."""
    partes = []
    for ruta in sorted(Path(muestra).glob(f"faers_ascii_*/ASCII/{tabla}*.txt")):
        df = pd.read_csv(ruta, sep="$", dtype=str, keep_default_na=False, index_col=False,
                         encoding="ascii")
        df = df.astype(object).where(df != "", None)
        df["trimestre"] = ruta.parts[-3].replace("faers_ascii_", "")
        partes.append(df)
    return pd.concat(partes, ignore_index=True)


def _texto(serie):
    """Serie de objetos con None en los nulos."""
    return serie.astype(object).where(serie.notna(), None)


def _upper_trim(serie):
    return _texto(serie.str.strip(" ").str.upper())


def _fecha(serie):
    valida = serie.fillna("").str.fullmatch(r"[0-9]{8}")
    return pd.to_datetime(serie.where(valida), format="%Y%m%d", errors="coerce")


def _hash(fila):
    # sha256 de las columnas de DEMO en orden, con "" en los nulos y unidas con "$", más el trimestre.
    valores = ["" if v is None else v for v in fila]
    return hashlib.sha256("$".join(valores).encode("ascii")).hexdigest()


def _plata(bronce, r, eliminados=frozenset()):
    demo = bronce["DEMO"].copy()
    if r["excluir_eliminados"]:
        demo = demo[~demo["caseid"].isin(eliminados)]
    if r["deduplicar"]:
        columnas = [c for c in demo.columns if c != "trimestre"] + ["trimestre"]
        trimestre = demo["trimestre"] if r["desempate_trimestre"] == "desc" else \
            demo["trimestre"].map(lambda q: "".join(chr(255 - ord(c)) for c in q))
        orden = demo.assign(
            _v=demo["caseversion"] if r["caseversion_texto"] else demo["caseversion"].astype(int),
            _q=trimestre, _p=demo["primaryid"].astype(int),
            _h=[_hash(f) for f in demo[columnas].itertuples(index=False, name=None)])
        demo = (orden.sort_values(["caseid", "_v", "_q", "_p", "_h"], ascending=[True] + [False] * 4)
                .drop_duplicates("caseid").drop(columns=["_v", "_q", "_p", "_h"]))
    demo = demo.sort_values("primaryid").reset_index(drop=True)
    edad = demo["age"].astype(float)
    anos = pd.Series(np.nan, index=demo.index)
    for codigo, (op, k) in FACTOR_EDAD.items():
        if codigo == "HR" and not r["hr_a_anos"]:
            continue
        es = demo["age_cod"] == codigo
        if codigo == "HR":
            k = r["horas_por_anio"]
        anos[es] = edad[es] * k if op == "*" else edad[es] / k
    demo["age_years"] = anos.where((anos >= 0) & (anos <= 120))
    demo["reporter_country"] = _upper_trim(demo["reporter_country"])
    demo["occr_country"] = _upper_trim(demo["occr_country"])
    sexo = demo["sex"].str.strip(" ").str.upper()
    demo["sex"] = _texto(sexo.map({"M": "M", "MALE": "M", "1": "M", "F": "F", "FEMALE": "F", "2": "F"}))
    demo["fda_dt_parsed"] = _fecha(demo["fda_dt"])
    demo["event_dt_parsed"] = _fecha(demo["event_dt"].str.split(",", n=1).str[0])
    ids = set(demo["primaryid"])

    def alineada(tabla, siempre=True):
        df = bronce[tabla]
        return df[df["primaryid"].isin(ids)].copy() if (siempre or r["alinear"]) else df.copy()

    drug = alineada("DRUG", siempre=False)
    rol = drug["role_cod"].str.strip(" ").str.upper()
    drug["rol"] = rol.where(rol.isin(ROLES), "UNK")
    nombre = drug["drugname"]
    if r["quitar_parentesis"]:
        nombre = nombre.str.replace(r"\s*\(.*?\)", "", regex=True)
    nombre = nombre.str.lower().str.strip(" ").str.replace(r"[.,;]+$", "", regex=True)
    drug["drugname_norm"] = nombre.str.replace(r"\s+", " ", regex=True)
    drug = drug[drug["drugname_norm"].fillna("") != ""]

    reac = alineada("REAC", siempre=False)
    pt = reac["pt"].str.replace(r"\s+", " ", regex=True)
    if r["pt_minusculas"]:
        pt = pt.str.lower()
    reac["pt_norm"] = pt.str.strip(" ")
    reac = reac[reac["pt_norm"].fillna("") != ""]

    outc = alineada("OUTC")
    outc["outc_cod_norm"] = _upper_trim(outc["outc_cod"])
    outc = outc[outc["outc_cod_norm"].fillna("") != ""]
    indi = alineada("INDI")
    indi["indi_pt_norm"] = indi["indi_pt"].str.replace(r"\s+", " ", regex=True).str.lower().str.strip(" ")
    indi = indi[indi["indi_pt_norm"].fillna("") != ""]
    ther = alineada("THER")
    ther["start_dt_parsed"], ther["end_dt_parsed"] = _fecha(ther["start_dt"]), _fecha(ther["end_dt"])
    dias = (ther["end_dt_parsed"] - ther["start_dt_parsed"]).dt.days
    ther["duracion_dias"] = dias.where((dias >= 0) & (dias <= 7300)).astype("Int64")
    rpsr = alineada("RPSR")
    rpsr["rpsr_cod_norm"] = _upper_trim(rpsr["rpsr_cod"])
    rpsr = rpsr[rpsr["rpsr_cod_norm"].fillna("") != ""]

    geo = demo.copy()
    pais = geo["reporter_country"]
    geo["nivel_geografico"] = np.select(
        [pais == "EU", pais.isin(["COUNTRY NOT SPECIFIED", "A1"]) | pais.isna()],
        ["SUPRANACIONAL", "NO_ESPECIFICADO"], "NACIONAL")
    geo["geo_analizable"] = ~geo["trimestre"].isin(r["trimestres_recodificados"])
    return {"demo_curado": demo, "drug_curado": drug, "reac_curado": reac, "outc_curado": outc,
            "indi_curado": indi, "ther_curado": ther, "rpsr_curado": rpsr, "demo_geo": geo}


def _oro(plata, r):
    d = plata["drug_curado"]
    d = d.loc[d["rol"].isin(r["roles"]), ["primaryid", "drugname_norm"]]
    e = plata["reac_curado"][["primaryid", "pt_norm"]]
    if r["contar"] == "reportes":
        pares = d.drop_duplicates().merge(e.drop_duplicates(), on="primaryid").drop_duplicates()
        cuenta = "nunique"
    else:
        pares = d.merge(e, on="primaryid")
        cuenta = "size"
    if r["n_base"] == "pares":
        n = pares["primaryid"].nunique()
    else:
        n = len(plata["demo_curado"])
    if cuenta == "nunique":
        t = pares.groupby(["drugname_norm", "pt_norm"])["primaryid"].nunique().rename("a").reset_index()
        nf = pares.groupby("drugname_norm")["primaryid"].nunique().rename("nf")
        nr = pares.groupby("pt_norm")["primaryid"].nunique().rename("nr")
    else:
        t = pares.groupby(["drugname_norm", "pt_norm"]).size().rename("a").reset_index()
        nf = pares.groupby("drugname_norm").size().rename("nf")
        nr = pares.groupby("pt_norm").size().rename("nr")
    t = t.join(nf, on="drugname_norm").join(nr, on="pt_norm")
    t = t[t["a"] >= r["casos_min"]].sort_values(["drugname_norm", "pt_norm"]).reset_index(drop=True)

    k = r["correccion"]
    a_real, b_real, c_real = t["a"].astype(float), (t["nf"] - t["a"]).astype(float), (t["nr"] - t["a"]).astype(float)
    a, b, c = a_real + k, b_real + k, c_real + k
    dd = (n - a_real - b_real - c_real + k) if r["d_corregida"] else (n - a - b - c + k)
    with np.errstate(divide="ignore", invalid="ignore"):
        prr = (a / (a + b)) / (c / (c + dd))
        ror = a * dd / (b * c)
        se = np.sqrt(1 / a + 1 / b + 1 / c + 1 / dd)
        ic_inf = np.exp(np.log(ror) - 1.96 * se)
        ic_sup = np.exp(np.log(ror) + 1.96 * se)
        n_chi = n + r["chi2_n_extra"]
        dif = (a * dd - b * c).abs()
        if r["yates"]:
            dif = (dif - n_chi / 2).clip(lower=0)
        chi2 = n_chi * dif ** 2 / ((a + b) * (c + dd) * (a + c) * (b + dd))
    es_senal = (prr >= r["prr_min"]) & (a_real >= r["casos_min"]) & (chi2 >= r["chi2_min"])
    ror_sig = ic_inf > r["ror_ic_inf_umbral"]
    filas = []
    for i in range(len(t)):
        filas.append({"drugname_norm": t.at[i, "drugname_norm"], "pt_norm": t.at[i, "pt_norm"],
                      "a": float(a[i]), "b": float(b[i]), "c": float(c[i]), "d": float(dd[i]),
                      "prr": float(prr[i]), "ror": float(ror[i]), "ror_ic_inf": float(ic_inf[i]),
                      "ror_ic_sup": float(ic_sup[i]), "chi2": float(chi2[i]),
                      "es_senal": bool(es_senal[i]), "ror_significativo": bool(ror_sig[i])})
    return n, filas


def _python(v):
    if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NA or v is pd.NaT:
        return None
    if isinstance(v, (np.bool_, bool)):
        return bool(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        return float(v)
    return v


def _dist(serie, excluir=None):
    s = serie.astype(object).where(serie.notna(), None)
    if excluir is not None:
        s = s[~s.fillna("").astype(str).str.fullmatch(excluir) | s.isna()]
    conteo = {}
    for v in s:
        v = _python(v)
        conteo[v] = conteo.get(v, 0) + 1
    return [[v, conteo[v]] for v in sorted(conteo, key=lambda v: (v is not None, v if v is not None else 0))]


def _base(df):
    return {"filas": len(df), "primaryid_distintos": int(df["primaryid"].nunique()),
            "por_trimestre": _dist(df["trimestre"])}


def _relleno(serie, patron):
    s = serie[serie.str.fullmatch(patron)]
    return {"filas": len(s), "distintos": int(s.nunique())}


def _resumen_eliminados(lineas, vacias, bronce_demo, demo):
    validas = [(i, q) for i, q in lineas if i is not None]
    ids = {i for i, _ in validas}
    primera = pd.Series({i: min(q for j, q in validas if j == i) for i in ids}, dtype=object)
    con_demo = ids & set(bronce_demo["caseid"])
    ultimo_demo = bronce_demo.groupby("caseid")["trimestre"].max()
    return {
        "lineas_descartadas_vacias": vacias,
        "filas_deleted": len(lineas), "validas": len(validas), "invalidas": len(lineas) - len(validas),
        "caseid_distintos": len(ids), "caseid_con_demo": len(con_demo), "caseid_sin_demo": len(ids - con_demo),
        "reaparecidos": int(sum(ultimo_demo[i] > primera[i] for i in con_demo)),
        "filas_demo_excluidas": int(bronce_demo["caseid"].isin(ids).sum()),
        "casos_excluidos": len(con_demo),
        "casos_antes_de_excluir": int(bronce_demo["caseid"].nunique()),
        "casos_despues_de_excluir": int(demo["caseid"].nunique()),
        "por_trimestre_lista": _dist(pd.Series([q for _, q in validas], dtype=object)),
    }


def _resumen_plata(p):
    demo, drug, reac, ther, geo = (p[k] for k in ("demo_curado", "drug_curado", "reac_curado",
                                                   "ther_curado", "demo_geo"))
    return {
        "demo_curado": {**_base(demo), "caseid_distintos": int(demo["caseid"].nunique()),
                        "caseversion": _dist(demo["caseversion"]), "sex": _dist(demo["sex"]),
                        "age_years_nulos": int(demo["age_years"].isna().sum()),
                        "age_hr_convertidas": int(((demo["age_cod"] == "HR") & demo["age_years"].notna()).sum()),
                        "age_con_edad_sin_unidad": int((demo["age"].notna() & demo["age_cod"].isna()).sum()),
                        "age_years": _dist(demo["age_years"]),
                        "reporter_country": _dist(demo["reporter_country"]),
                        "occr_country": _dist(demo["occr_country"]),
                        "fda_dt_parsed_nulos": int(demo["fda_dt_parsed"].isna().sum()),
                        "event_dt_parsed_nulos": int(demo["event_dt_parsed"].isna().sum())},
        "drug_curado": {**_base(drug), "rol": _dist(drug["rol"]),
                        "drugname_norm_distintos": int(drug["drugname_norm"].nunique()),
                        "drugname_norm": _dist(drug["drugname_norm"], RELLENO_FARMACO),
                        "drugname_norm_relleno": _relleno(drug["drugname_norm"], RELLENO_FARMACO)},
        "reac_curado": {**_base(reac), "pt_norm_distintos": int(reac["pt_norm"].nunique()),
                        "pt_norm": _dist(reac["pt_norm"], RELLENO_REACCION),
                        "pt_norm_relleno": _relleno(reac["pt_norm"], RELLENO_REACCION)},
        "outc_curado": {**_base(p["outc_curado"]), "outc_cod_norm": _dist(p["outc_curado"]["outc_cod_norm"])},
        "indi_curado": {**_base(p["indi_curado"]), "indi_pt_norm": _dist(p["indi_curado"]["indi_pt_norm"])},
        "ther_curado": {**_base(ther), "start_dt_parsed_nulos": int(ther["start_dt_parsed"].isna().sum()),
                        "end_dt_parsed_nulos": int(ther["end_dt_parsed"].isna().sum()),
                        "duracion_dias": _dist(ther["duracion_dias"])},
        "rpsr_curado": {**_base(p["rpsr_curado"]), "rpsr_cod_norm": _dist(p["rpsr_curado"]["rpsr_cod_norm"])},
        "demo_geo": {**_base(geo), "nivel_geografico": _dist(geo["nivel_geografico"]),
                     "geo_analizable": _dist(geo["geo_analizable"]),
                     "nivel_por_trimestre": [[q, _dist(g["nivel_geografico"])]
                                             for q, g in geo.groupby("trimestre", sort=True)]},
    }


def _fallos(p, n, filas, r):
    nombres = set(p["drug_curado"]["drugname_norm"])
    demo, geo = p["demo_curado"], p["demo_geo"]
    vacio = geo[geo["reporter_country"] == ""]
    raros = demo[demo["age_cod"].notna() & ~demo["age_cod"].isin(list(FACTOR_EDAD))]
    return [
        {"id": "d_menos_1", "en_la_muestra": {
            "d_corregida": r["d_corregida"], "n": n,
            "suma_casillas_corregidas": sorted({f["a"] + f["b"] + f["c"] + f["d"] for f in filas})}},
        {"id": "drugname_espacio_final",
         "en_la_muestra": {"drugname_norm": sorted(x for x in nombres if x.endswith(" "))}},
        {"id": "puntuacion_final", "en_la_muestra": {"drugname_norm": sorted(
            x for x in nombres if x.endswith("-") or re.search(r"\([^)]*$", x))}},
        {"id": "pais_solo_espacios", "en_la_muestra": {
            "filas": len(vacio), "nivel_geografico": sorted(set(vacio["nivel_geografico"]))}},
        {"id": "age_cod_sin_normalizar", "en_la_muestra": {
            "age_cod": sorted(set(raros["age_cod"])), "filas": len(raros),
            "age_years_nulos": int(raros["age_years"].isna().sum())}},
    ]


def calcular(muestra=MUESTRA, **reglas):
    """Las cifras de la muestra con las reglas dadas (por defecto, las actuales).

    Devuelve la estructura de esperado.json sin sus textos (aviso, fuentes, la
    regla y el inicio de cada fallo) ni la etiqueta `caso` de las filas de oro.
    """
    desconocidas = set(reglas) - set(REGLAS)
    if desconocidas:
        raise TypeError(f"reglas desconocidas: {sorted(desconocidas)}")
    r = {**REGLAS, **reglas}
    umbrales = leer_umbrales()
    for clave in ("prr_min", "chi2_min", "ror_ic_inf_umbral", "casos_min", "trimestres_recodificados"):
        if r[clave] is None:
            r[clave] = umbrales[clave]
    bronce = {t: _leer(muestra, t) for t in TABLAS}
    lineas, vacias = _leer_eliminados(muestra)
    eliminados = {i for i, _ in lineas if i is not None}
    plata = _plata(bronce, r, eliminados)
    n, filas = _oro(plata, r)
    return {
        "d_corregida": r["d_corregida"],
        "umbrales": {"senal": {"prr_min": float(r["prr_min"]), "casos_min": int(r["casos_min"]),
                               "chi2_min": float(r["chi2_min"]),
                               "ror_ic_inf_umbral": float(r["ror_ic_inf_umbral"])},
                     "geografia": {"trimestres_recodificados": list(r["trimestres_recodificados"])}},
        "bronce": {**{t.lower(): {"filas": len(df), "por_trimestre": _dist(df["trimestre"])}
                      for t, df in bronce.items()},
                   "deleted": {"filas": len(lineas),
                               "por_trimestre_lista": _dist(pd.Series([q for _, q in lineas], dtype=object))}},
        "eliminados": _resumen_eliminados(lineas, vacias, bronce["DEMO"], plata["demo_curado"]),
        "plata": _resumen_plata(plata),
        "oro": {"senales_prr_ror": {
            "n": int(n), "combinaciones": len(filas),
            "senales": sum(f["es_senal"] for f in filas),
            "ror_significativas": sum(f["ror_significativo"] for f in filas),
            "senal_y_ror": sum(f["es_senal"] and f["ror_significativo"] for f in filas),
            "filas": filas}},
        "fallos_fijados": _fallos(plata, n, filas, r),
    }


# --- Comparación ----------------------------------------------------------------

def proyectar(x):
    """Forma comparable: filas de oro por combinación, fallos por id y cada
    distribución [[valor, filas], ...] como dict; sin textos ni `caso`."""
    if isinstance(x, dict):
        if "fallos_fijados" in x:
            x = {k: v for k, v in x.items() if k not in ("aviso", "fuentes")}
            x["fallos_fijados"] = {f["id"]: f["en_la_muestra"] for f in x["fallos_fijados"]}
        if "filas" in x and isinstance(x["filas"], list):
            x = {**x, "filas": {f"{f['drugname_norm']} | {f['pt_norm']}":
                                {k: v for k, v in f.items() if k not in ("caso", "drugname_norm", "pt_norm")}
                                for f in x["filas"]}}
        return {k: proyectar(v) for k, v in x.items()}
    if isinstance(x, list) and x and all(isinstance(e, list) and len(e) == 2 for e in x):
        return {json.dumps(k): proyectar(v) for k, v in x}
    return x


def diferencias(obtenido, esperado, rtol, ruta=""):
    """Rutas en que difieren: enteros, booleanos y textos exactos; float con rtol."""
    if isinstance(obtenido, dict) and isinstance(esperado, dict):
        salida = []
        for k in sorted(set(obtenido) | set(esperado)):
            sub = f"{ruta}.{k}" if ruta else k
            if k not in obtenido or k not in esperado:
                salida.append(sub)
            else:
                salida += diferencias(obtenido[k], esperado[k], rtol, sub)
        return salida
    if isinstance(obtenido, list) and isinstance(esperado, list):
        if len(obtenido) != len(esperado):
            return [ruta]
        return [d for i, (o, e) in enumerate(zip(obtenido, esperado))
                for d in diferencias(o, e, rtol, f"{ruta}[{i}]")]
    if isinstance(obtenido, float) or isinstance(esperado, float):
        if isinstance(obtenido, bool) or isinstance(esperado, bool):
            return [ruta]
        if not isinstance(obtenido, (int, float)) or not isinstance(esperado, (int, float)):
            return [ruta]
        iguales = obtenido == esperado or math.isclose(obtenido, esperado, rel_tol=rtol)
        return [] if iguales else [ruta]
    return [] if (type(obtenido) is type(esperado) and obtenido == esperado) else [ruta]
