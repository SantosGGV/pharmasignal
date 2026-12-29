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
- 1.1 (dictamen previo, docs/ciencia/2026-12-17_1.1-dictamen-previo.md): R2, R5 y
  R6 corregidas, R8 (`prod_ai_norm`) y la cascada PA1-PA4 con el diccionario
  sintético de `muestra/rxnorm/`, leído con pandas y cruzado por huella con `merge`,
  sin el código de src/ingesta/fuentes.
- 1.1, paso 7 (PA5 del LEEME; D1 y D2 del dictamen previo): la tabla de oro por
  principio activo, con la misma fórmula y la unidad (`unidad_tipo`, `unidad`,
  `rxcui_pa`): el principio activo con su RxCUI o, sin él, la grafía (revisión de
  método de la 1.1: dos RxCUI con el mismo nombre son dos unidades).
- Medidas: PRR y chi cuadrado de Evans, Waller y Davis (2001); ROR y su IC95 de
  Woolf, como en Rothman, Lanes y Sacks (2004). La corrección de las casillas es
  la de criterio.md, con el fallo conocido de d = d real − 1 (destino 1.5, ADR 0107)
  mientras `d_corregida` sea falso.
- 1.4 (dictamen previo, docs/ciencia/2026-12-26_1.4-dictamen-previo.md; ADR 0103): IC
  e IC025 del BCPNN de Norén, Hopstadius y Bate (2013), §3.1, ec. 11-13, con α = ½
  (origen: Bate et al. 1998; intervalos: Norén et al. 2006). O = a real, E = (a + b)(a + c)
  / N con las casillas reales, IC = log2[(O + ½)/(E + ½)] e IC025 = IC − δ(O). δ sale
  por otro camino que el del oráculo Decimal y el del pipeline: la forma cerrada de la
  gamma de forma semientera en coma flotante, con `math.erf`, invertida por bisección.
  Cuatro reglas modelan las mutaciones BCPNN de D9 (umbral, contracción, casillas
  corregidas y la ecuación 13, que aquí solo existe para la mutación).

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
DICCIONARIO = MUESTRA / "rxnorm"
CRITERIO = RAIZ / "docs" / "criterio.md"

TABLAS = ["DEMO", "DRUG", "REAC", "OUTC", "INDI", "THER", "RPSR"]
# HR: 8760 horas por año (dictamen de la 1.0, D5), a mano y sin leer config.toml.
FACTOR_EDAD = {"YR": ("*", 1.0), "DEC": ("*", 10.0), "MON": ("/", 12.0), "WK": ("/", 52.0),
               "DY": ("/", 365.0), "HR": ("/", 8760.0)}
ROLES = {"PS", "SS", "C", "I"}
RELLENO_FARMACO = r"farmaco relleno \d{4}"
RELLENO_REACCION = r"reaccion (?:relleno|unica) \d{4}"
# 1.1, R8: tope de prod_ai_norm ([rxnorm] clave_max_caracteres) y comillas de borde, a mano.
CLAVE_MAX_CARACTERES = 200
COMILLAS = "\"'`\u201c\u201d\u2018\u2019"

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
    # 1.1: R2, R5 y R6 corregidas
    "parentesis_sin_cerrar": True,    # R2: cortar desde el primer «(» sin cerrar
    "cola_no_alfanumerica": True,     # R5: cola [^\p{L}\p{N}]+$; False: la de la 1.0, [.,;]+$
    "recorte_final": True,            # R6: recortar tras colapsar los espacios
    # 1.1: R8 (prod_ai_norm)
    "prod_ai_ordenar": True,          # componentes ordenados y sin repetir
    "prod_ai_comillas": True,         # comillas de borde fuera
    "prod_ai_max": CLAVE_MAX_CARACTERES,  # None: sin tope
    # 1.1: PA1-PA4
    "nombre_primero": False,          # True: drugname_norm antes que prod_ai
    "combinacion_todo_o_nada": True,  # False: si la combinación no está, vale un componente que sí
    "marcar_ambiguo": True,           # False: un ambiguo cuenta como sin_pa
    "ambiguo_sigue": True,            # False: un prod_ai ambiguo corta la cascada
    "marcar_conflicto": True,         # False: el desacuerdo se marca como prod_ai
    "pa_roles": None,                 # None: todos los roles; si no, solo esos
    "campo_separado": True,           # False: el nombre se busca también en las claves de prod_ai
    # 1.1: PA5 (oro por principio activo)
    "unidad_con_tipo": True,          # False: la unidad es solo el nombre (una grafía se funde con un IN igual)
    "unidad_con_rxcui": True,         # False: sin rxcui_pa en la clave (dos IN con el mismo nombre se funden)
    # 1.4: BCPNN (Norén et al. 2013, §3.1)
    "ic025_umbral": None,             # None: el de criterio.md
    "ic_alfa": 0.5,                   # contracción del IC; 0: IC = log2(O/E) (δ sigue con O + ½)
    "ic_celdas_corregidas": False,    # True: O y E con las casillas corregidas (+0,5) en vez de las reales
    "ic025_ecuacion_13": False,       # True: δ de la ecuación 13 (3,3 y 2) en vez de la exacta
}

# 1.4: tolerancia absoluta de ic e ic025, que cruzan el cero (dictamen previo, §2.4).
TOLERANCIA_IC = 1e-9
COLUMNAS_IC = ("ic", "ic025")
# 1.4: nivel del límite inferior (percentil 2,5 %), a mano, y tope de la forma cerrada en float.
NIVEL_IC025 = 0.025
A_MAX_FORMA_CERRADA = 500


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


APERTURAS = {"]": "[", "}": "{", "^": "^"}


def _sin_cola(texto):
    """R5 revisada (dictamen final de la 1.1, 5a): sin la cola de signos, salvo lo protegido.

    La cola es el tramo final sin letras ni números (`[\\W_]+$`). Dentro de ella se conserva
    todo hasta el último carácter protegido, que es un «%» con un dígito antes (con espacios
    en medio o sin ellos) o un «]», «}» o «^» de cierre cuya apertura («[», «{» u otro «^»)
    está antes en el nombre. Sin ninguno protegido, la cola entera se quita."""
    cola = re.search(r"[\W_]+$", texto)
    if cola is None:
        return texto
    corte = cola.start()
    for pos in range(cola.start(), len(texto)):
        antes, c = texto[:pos], texto[pos]
        if c == "%" and re.search(r"\d\s*$", antes) is not None:
            corte = pos + 1
        elif c in APERTURAS and APERTURAS[c] in antes:
            corte = pos + 1
    return texto[:corte]


def _drugname_norm(serie, r):
    """R2-R6 (1.1) sobre una serie: el primer «(» sin cerrar es la coincidencia más a la
    izquierda de `\\s*\\([^)]*$`, y no se corta si el nombre entero es «espacios, «(» y
    nada de «)»» (no queda texto antes)."""
    nombre = serie
    if r["quitar_parentesis"]:
        nombre = nombre.str.replace(r"\s*\(.*?\)", "", regex=True)
    if r["parentesis_sin_cerrar"]:
        solo = nombre.str.fullmatch(r"\s*\([^)]*").fillna(False).astype(bool)
        nombre = nombre.where(solo, nombre.str.replace(r"\s*\([^)]*$", "", n=1, regex=True))
    nombre = nombre.str.lower().str.strip(" ")
    if r["cola_no_alfanumerica"]:
        nombre = nombre.map(_sin_cola, na_action="ignore")
    else:
        nombre = nombre.str.replace(r"[.,;]+$", "", regex=True)
    nombre = nombre.str.replace(r"\s+", " ", regex=True)
    return nombre.str.strip(" ") if r["recorte_final"] else nombre


def _prod_ai_norm(serie, r):
    """R8 (1.1) sobre una serie de prod_ai: None donde no queda clave."""
    def una(valor):
        if valor is None:
            return None
        partes = []
        for parte in valor.split("\\"):
            parte = re.sub(r"\s+", " ", parte.lower()).strip(" ")
            if r["prod_ai_comillas"]:
                parte = parte.strip(COMILLAS).strip(" ")
            if re.search(r"[\x00-\x1f\x7f]", parte):
                return None
            if parte != "":
                partes.append(parte)
        if r["prod_ai_ordenar"]:
            partes = sorted(set(partes))
        clave = "\\".join(partes)
        if clave == "" or (r["prod_ai_max"] is not None and len(clave) > r["prod_ai_max"]):
            return None
        return clave
    return _texto(serie.map(una, na_action="ignore"))


def leer_diccionario(carpeta=DICCIONARIO):
    """(equivalencias, unidades, largo de la huella) del diccionario, con pandas."""
    carpeta = Path(carpeta)
    largo = json.loads((carpeta / "meta.json").read_text(encoding="utf-8"))["huella_hex"]
    eq = pd.concat([pd.read_csv(f, sep="\t", dtype=str, keep_default_na=False)
                    for f in sorted(carpeta.glob("equivalencias_*.tsv"))], ignore_index=True)
    unidades = pd.read_csv(carpeta / "unidades.tsv", sep="\t", dtype=str, keep_default_na=False)
    return eq, unidades, largo


def _principio_activo(drug, r, diccionario=None):
    """PA1-PA4 (1.1): añade rxcui_pa, principio_activo y pa_origen con merges por huella."""
    eq, unidades, largo = diccionario if diccionario is not None else leer_diccionario()

    def huella(serie):
        return serie.map(lambda c: hashlib.sha256(c.encode("utf-8")).hexdigest()[:largo], na_action="ignore")

    def cruce(claves, campos, sufijo):
        tabla = eq[eq["campo"].isin(campos)].copy()
        # Con el campo mezclado (mutación), a igual huella manda el campo propio.
        tabla["_orden"] = tabla["campo"].map({c: i for i, c in enumerate(campos)})
        tabla = tabla.sort_values("_orden").drop_duplicates("huella")
        t = pd.DataFrame({"huella": huella(claves).values}, index=claves.index)
        m = t.merge(tabla[["huella", "rxcui_pa", "metodo"]], on="huella", how="left")
        m.index = claves.index
        return m["rxcui_pa"].rename(f"rx_{sufijo}"), m["metodo"].rename(f"met_{sufijo}")

    rx_p, met_p = cruce(drug["prod_ai_norm"], ["prod_ai"], "p")
    campos_n = ["drugname_norm"] if r["campo_separado"] else ["drugname_norm", "prod_ai"]
    rx_n, met_n = cruce(drug["drugname_norm"], campos_n, "n")
    amb_p, amb_n = met_p.eq("ambiguo"), met_n.eq("ambiguo")
    ok_p, ok_n = met_p.notna() & ~amb_p, met_n.notna() & ~amb_n
    if not r["combinacion_todo_o_nada"]:
        # Mutación: una combinación sin entrada toma el primer componente que sí la tenga.
        partes = drug["prod_ai_norm"].map(lambda c: c.split("\\") if "\\" in c else [], na_action="ignore")
        for i in drug.index[~ok_p & ~amb_p & partes.notna()]:
            for parte in partes[i]:
                rx, met = cruce(pd.Series([parte], index=[i]), ["prod_ai"], "x")
                if met.notna().all() and met[i] != "ambiguo":
                    rx_p[i], met_p[i], ok_p[i] = rx[i], met[i], True
                    break
    if not r["ambiguo_sigue"]:
        ok_n = ok_n & ~amb_p
    if r["pa_roles"] is not None:
        fuera = ~drug["rol"].isin(r["pa_roles"])
        ok_p, ok_n, amb_p, amb_n = ok_p & ~fuera, ok_n & ~fuera, amb_p & ~fuera, amb_n & ~fuera
    primero, segundo = ((ok_n, rx_n), (ok_p, rx_p)) if r["nombre_primero"] else ((ok_p, rx_p), (ok_n, rx_n))
    desacuerdo = primero[0] & segundo[0] & (primero[1] != segundo[1])
    sin_forma = met_n.fillna("").str.startswith("nombre_sin_forma")
    origen_n = np.where(sin_forma, "nombre_sin_forma", "nombre")
    origen_p = np.full(len(drug), "prod_ai")
    origen = np.select(
        [primero[0] & desacuerdo & r["marcar_conflicto"], primero[0], segundo[0],
         (amb_p | amb_n) & r["marcar_ambiguo"]],
        ["conflicto", origen_n if r["nombre_primero"] else origen_p,
         origen_p if r["nombre_primero"] else origen_n, "ambiguo"], "sin_pa")
    rx = np.where(primero[0], primero[1], np.where(segundo[0], segundo[1], None))
    drug = drug.copy()
    drug["rxcui_pa"] = _texto(pd.Series(rx, index=drug.index, dtype=object))
    nombres = dict(zip(unidades["rxcui_pa"], unidades["unidad"]))
    drug["principio_activo"] = _texto(drug["rxcui_pa"].map(nombres, na_action="ignore"))
    drug["pa_origen"] = pd.Series(origen, index=drug.index, dtype=object)
    return drug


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
    drug["drugname_norm"] = _drugname_norm(drug["drugname"], r)
    drug = drug[drug["drugname_norm"].fillna("") != ""].copy()
    drug["prod_ai_norm"] = _prod_ai_norm(drug["prod_ai"], r)
    drug = _principio_activo(drug, r)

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


def _unidad_pa(drug, r):
    """PA5: unidad_tipo, unidad y rxcui_pa de cada fila (el principio activo con su RxCUI o,
    sin él, la grafía con rxcui_pa vacío). Aquí el RxCUI vacío es "" para agrupar y cruzar
    con pandas; _oro lo devuelve como nulo."""
    d = drug.copy()
    con_pa = d["principio_activo"].notna()
    d["unidad"] = d["principio_activo"].where(con_pa, d["drugname_norm"])
    d["unidad_tipo"] = np.where(con_pa, "principio_activo", "sin_pa") if r["unidad_con_tipo"] else "sin_pa"
    # Sin tipo, la unidad es solo el nombre: tampoco lleva RxCUI (si no, el RxCUI separaría
    # la grafía del principio activo y la mutación no fundiría nada).
    con_rxcui = r["unidad_con_rxcui"] and r["unidad_con_tipo"]
    d["rxcui_pa"] = d["rxcui_pa"].where(con_pa, "").fillna("") if con_rxcui else ""
    return d


def _p_semientera(n, x):
    """P(n + ½, x) = erf(√x) − Σ_{k<n} e^−x x^(k+½) / Γ(k + 3/2), en coma flotante."""
    termino = math.exp(-x) * math.sqrt(x) / (math.sqrt(math.pi) / 2)
    suma = 0.0
    for k in range(n):
        suma += termino
        termino *= x / (k + 1.5)
    return math.erf(math.sqrt(x)) - suma


def delta_ic025(o):
    """δ(O) = log2(O + ½) − log2 G⁻¹(0,025; O + ½, 1), con G⁻¹ por bisección (200 pasos)
    sobre la forma cerrada. Solo para O ≤ A_MAX_FORMA_CERRADA (la muestra llega a 24)."""
    o = int(o)
    if not 0 <= o <= A_MAX_FORMA_CERRADA:
        raise ValueError(f"O fuera del alcance del modelo: {o}")
    s = o + 0.5
    bajo, alto = 0.0, s + 20 * math.sqrt(s) + 20
    for _ in range(200):
        medio = (bajo + alto) / 2
        if _p_semientera(o, medio) < NIVEL_IC025:
            bajo = medio
        else:
            alto = medio
    return math.log2(s / ((bajo + alto) / 2))


def _delta_ecuacion_13(o):
    """Solo para la mutación `ic025_aproximado`: ecuación 13 de Norén et al. (2013)."""
    return 3.3 * (o + 0.5) ** -0.5 + 2 * (o + 0.5) ** -1.5


def _oro(plata, r, claves=("drugname_norm",)):
    claves = list(claves)
    d = plata["drug_curado"]
    if claves != ["drugname_norm"]:
        d = _unidad_pa(d, r)
    d = d.loc[d["rol"].isin(r["roles"]), ["primaryid"] + claves]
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
        t = pares.groupby(claves + ["pt_norm"])["primaryid"].nunique().rename("a").reset_index()
        nf = pares.groupby(claves)["primaryid"].nunique().rename("nf").reset_index()
        nr = pares.groupby("pt_norm")["primaryid"].nunique().rename("nr")
    else:
        t = pares.groupby(claves + ["pt_norm"]).size().rename("a").reset_index()
        nf = pares.groupby(claves).size().rename("nf").reset_index()
        nr = pares.groupby("pt_norm").size().rename("nr")
    t = t.merge(nf, on=claves, how="left").join(nr, on="pt_norm")
    t = t[t["a"] >= r["casos_min"]].sort_values(claves + ["pt_norm"]).reset_index(drop=True)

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
    # 1.4: BCPNN con las casillas reales (o, con la mutación, las corregidas).
    nf, nr = t["nf"].astype(float), t["nr"].astype(float)
    if r["ic_celdas_corregidas"]:
        o_ic, e_ic = a, (a + b) * (a + c) / n
    else:
        o_ic, e_ic = a_real, nf * nr / n
    alfa = r["ic_alfa"]
    ic = np.log2((o_ic + alfa) / (e_ic + alfa))
    desplazamiento = _delta_ecuacion_13 if r["ic025_ecuacion_13"] else delta_ic025
    ic025 = ic - t["a"].map(lambda o: desplazamiento(int(o))).astype(float)
    ic_sig = ic025 > r["ic025_umbral"]
    filas = []
    for i in range(len(t)):
        clave_fila_ = {k: t.at[i, k] for k in claves}
        if clave_fila_.get("rxcui_pa") == "":
            clave_fila_["rxcui_pa"] = None
        filas.append({**clave_fila_, "pt_norm": t.at[i, "pt_norm"],
                      "a": float(a[i]), "b": float(b[i]), "c": float(c[i]), "d": float(dd[i]),
                      "prr": float(prr[i]), "ror": float(ror[i]), "ror_ic_inf": float(ic_inf[i]),
                      "ror_ic_sup": float(ic_sup[i]), "chi2": float(chi2[i]),
                      "es_senal": bool(es_senal[i]), "ror_significativo": bool(ror_sig[i]),
                      "ic": float(ic[i]), "ic025": float(ic025[i]), "ic_significativo": bool(ic_sig[i])})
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


def _casos_pa(drug):
    """1.1: filas con prod_ai, con principio activo o con un drugname_norm que se llama como
    un principio activo, agrupadas por [rol, drugname_norm, prod_ai_norm, pa_origen,
    rxcui_pa, principio_activo]."""
    nombres_pa = set(drug["principio_activo"].dropna())
    dentro = drug["prod_ai"].notna() | (drug["pa_origen"] != "sin_pa") | drug["drugname_norm"].isin(nombres_pa)
    columnas = ["rol", "drugname_norm", "prod_ai_norm", "pa_origen", "rxcui_pa", "principio_activo"]
    claves = [json.dumps([_python(v) for v in fila], ensure_ascii=False)
              for fila in drug.loc[dentro, columnas].itertuples(index=False, name=None)]
    conteo = pd.Series(claves, dtype=object).value_counts()
    return [[json.loads(k), int(conteo[k])] for k in sorted(conteo.index)]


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
                        "drugname_norm_relleno": _relleno(drug["drugname_norm"], RELLENO_FARMACO),
                        "prod_ai_norm": _dist(drug["prod_ai_norm"]), "rxcui_pa": _dist(drug["rxcui_pa"]),
                        "principio_activo": _dist(drug["principio_activo"]),
                        "pa_origen": _dist(drug["pa_origen"]), "pa_casos": _casos_pa(drug)},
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
    demo, geo = p["demo_curado"], p["demo_geo"]
    vacio = geo[geo["reporter_country"] == ""]
    raros = demo[demo["age_cod"].notna() & ~demo["age_cod"].isin(list(FACTOR_EDAD))]
    return [
        {"id": "d_menos_1", "en_la_muestra": {
            "d_corregida": r["d_corregida"], "n": n,
            "suma_casillas_corregidas": sorted({f["a"] + f["b"] + f["c"] + f["d"] for f in filas})}},
        {"id": "pais_solo_espacios", "en_la_muestra": {
            "filas": len(vacio), "nivel_geografico": sorted(set(vacio["nivel_geografico"]))}},
        {"id": "age_cod_sin_normalizar", "en_la_muestra": {
            "age_cod": sorted(set(raros["age_cod"])), "filas": len(raros),
            "age_years_nulos": int(raros["age_years"].isna().sum())}},
    ]


def _resumen_oro(n, filas):
    return {"n": int(n), "combinaciones": len(filas),
            "senales": sum(f["es_senal"] for f in filas),
            "ror_significativas": sum(f["ror_significativo"] for f in filas),
            "senal_y_ror": sum(f["es_senal"] and f["ror_significativo"] for f in filas),
            **resumen_bcpnn(filas),
            "filas": filas}


def resumen_bcpnn(filas):
    """1.4: señales según criterio BCPNN y cruce con el criterio PRR, por sus dos marcas."""
    def cuantas(senal, ic):
        return sum(f["es_senal"] == senal and f["ic_significativo"] == ic for f in filas)
    return {"ic_significativas": sum(f["ic_significativo"] for f in filas),
            "cruce_ic_prr": {"senal_e_ic": cuantas(True, True), "senal_sin_ic": cuantas(True, False),
                             "ic_sin_senal": cuantas(False, True), "ninguna": cuantas(False, False)}}


def clave_fila(f):
    """Clave de una fila de oro: «fármaco | reacción» por grafía y, por principio activo,
    «tipo: unidad | reacción» sin RxCUI (sin_pa) o «tipo: unidad (rxcui) | reacción»."""
    if "drugname_norm" in f:
        return f"{f['drugname_norm']} | {f['pt_norm']}"
    rxcui = f" ({f['rxcui_pa']})" if f.get("rxcui_pa") is not None else ""
    return f"{f['unidad_tipo']}: {f['unidad']}{rxcui} | {f['pt_norm']}"


COLUMNAS_CLAVE_ORO = ("caso", "drugname_norm", "unidad_tipo", "unidad", "rxcui_pa", "pt_norm")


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
    for clave in ("prr_min", "chi2_min", "ror_ic_inf_umbral", "casos_min", "trimestres_recodificados",
                  "ic025_umbral"):
        if r[clave] is None:
            r[clave] = umbrales[clave]
    bronce = {t: _leer(muestra, t) for t in TABLAS}
    lineas, vacias = _leer_eliminados(muestra)
    eliminados = {i for i, _ in lineas if i is not None}
    plata = _plata(bronce, r, eliminados)
    n, filas = _oro(plata, r)
    n_pa, filas_pa = _oro(plata, r, ("unidad_tipo", "unidad", "rxcui_pa"))
    return {
        "d_corregida": r["d_corregida"],
        "umbrales": {"senal": {"prr_min": float(r["prr_min"]), "casos_min": int(r["casos_min"]),
                               "chi2_min": float(r["chi2_min"]),
                               "ror_ic_inf_umbral": float(r["ror_ic_inf_umbral"]),
                               "ic025_umbral": float(r["ic025_umbral"])},
                     "geografia": {"trimestres_recodificados": list(r["trimestres_recodificados"])}},
        "bronce": {**{t.lower(): {"filas": len(df), "por_trimestre": _dist(df["trimestre"])}
                      for t, df in bronce.items()},
                   "deleted": {"filas": len(lineas),
                               "por_trimestre_lista": _dist(pd.Series([q for _, q in lineas], dtype=object))}},
        "eliminados": _resumen_eliminados(lineas, vacias, bronce["DEMO"], plata["demo_curado"]),
        "plata": _resumen_plata(plata),
        "oro": {"senales_prr_ror": _resumen_oro(n, filas),
                "senales_principio_activo": _resumen_oro(n_pa, filas_pa)},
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
            x = {**x, "filas": {clave_fila(f): {k: v for k, v in f.items() if k not in COLUMNAS_CLAVE_ORO}
                                for f in x["filas"]}}
        return {k: proyectar(v) for k, v in x.items()}
    if isinstance(x, list) and x and all(isinstance(e, list) and len(e) == 2 for e in x):
        return {json.dumps(k): proyectar(v) for k, v in x}
    return x


def diferencias(obtenido, esperado, rtol, ruta=""):
    """Rutas en que difieren: enteros, booleanos y textos exactos; float con rtol, salvo
    ic e ic025 (1.4), con la tolerancia absoluta TOLERANCIA_IC, porque cruzan el cero."""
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
        if ruta.rsplit(".", 1)[-1] in COLUMNAS_IC:
            iguales = math.isclose(obtenido, esperado, rel_tol=0.0, abs_tol=TOLERANCIA_IC)
        else:
            iguales = obtenido == esperado or math.isclose(obtenido, esperado, rel_tol=rtol)
        return [] if iguales else [ruta]
    return [] if (type(obtenido) is type(esperado) and obtenido == esperado) else [ruta]
