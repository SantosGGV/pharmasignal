"""
calcular_esperado.py

Calcula tests/referencia/esperado.json, las cifras que la prueba de referencia
(tarea 0.5) espera del pipeline sobre la muestra sintética.

- Solo biblioteca estándar. No importa src/, pyspark ni scripts/, ni el
  generador de la muestra: lee los ficheros de la muestra partiendo cada línea
  por `$`.
- Bronce y plata salen de la especificación de tests/referencia/LEEME.md
  («Especificación de plata», reglas I1-I4, D1-D7, A1, R1-R8, PA1-PA4, P1, O1, N1, T1,
  S1, G1 y G2). Oro sale solo de docs/criterio.md («Tabla 2x2 y corrección» y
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
- Desde la 1.0 aplica las decisiones del dictamen previo
  (docs/ciencia/2026-12-11_1.0-dictamen-previo.md), calculadas aquí sin el código
  del pipeline: los casos de las listas de eliminados salen en todas sus versiones
  y antes de deduplicar (D1, D2 y D4); la deduplicación desempata por caseversion,
  trimestre, primaryid y hash de la fila, todos descendentes (D7); `HR` se pasa a años
  con 8760 horas por año (D5); un `age_cod` nulo deja `age_years` nula (D6).
- Desde la 1.1 aplica el dictamen previo de la 1.1
  (docs/ciencia/2026-12-17_1.1-dictamen-previo.md), también sin el código del
  pipeline: R2, R5 y R6 corregidas en el orden de D7 (paréntesis cerrados y el
  primero sin cerrar, minúsculas y recorte, cola que no es letra ni número,
  espacios internos y recorte final); R8, `prod_ai_norm`; y PA1-PA4, la cascada
  por principio activo de D3 con el diccionario sintético de `muestra/rxnorm/`
  (huella sha256 de la clave), que deja `rxcui_pa`, `principio_activo` y
  `pa_origen` (`prod_ai`, `nombre`, `nombre_sin_forma`, `conflicto`, `ambiguo` o
  `sin_pa`). Agrupar por principio activo no dice nada de causalidad.
- Desde la 1.1 (paso 7) calcula también `senales_principio_activo` con la misma
  fórmula y otra unidad (D1 y D2 del dictamen previo de la 1.1, regla PA5 del
  LEEME): el principio activo si la fila lo tiene y, si no, la grafía, con
  `unidad_tipo` (`principio_activo` o `sin_pa`) para que no se fundan aunque se
  llamen igual y `rxcui_pa` (nulo en `sin_pa`) para que no se fundan dos
  principios activos con el mismo nombre y distinto RxCUI (revisión de método de
  la 1.1). La contrasta con la tabla «Oro por principio activo» del LEEME.
- Desde la 1.4 (dictamen previo, docs/ciencia/2026-12-26_1.4-dictamen-previo.md, y
  ADR 0103) calcula el IC y el IC025 del BCPNN (Bate et al. 1998, Eur J Clin
  Pharmacol 54:315-321; Norén et al. 2006, Stat Med 25:3740-3757; Norén, Hopstadius
  y Bate 2013, Stat Methods Med Res 22:57-69, §3.1, ec. 11-13, con α = ½): O = a
  real, E = (a + b)(a + c) / N con las casillas reales, IC = log2[(O + ½)/(E + ½)] e
  IC025 = IC − δ(O), con δ(O) = log2(O + ½) − log2 G⁻¹(0,025; O + ½, 1). G⁻¹ sale
  de la forma cerrada de la gamma de forma semientera, P(n + ½, x) = erf(√x) −
  Σ_{k<n} e^−x x^{k+½} / Γ(k + 3/2) (dictamen previo, §4), en Decimal y por Newton;
  el generador usa la misma forma por bisección y el modelo en pandas, otra.
  `ic_significativo` = IC025 > `senal.ic025_umbral` de criterio.md. Es un criterio
  aparte: no toca `es_senal`.
- Reproduce el comportamiento actual, también los fallos conocidos de
  criterio.md que la muestra ejercita; cada uno queda en `fallos_fijados` con el
  inicio literal de su fila en «Fallos conocidos». Los dos de `drugname_norm`
  (espacio final y puntuación final) los corrige la 1.1 y ya no se fijan.

Los datos son sintéticos: una señal de la muestra es un artefacto de su diseño y
no significa nada clínico. Una señal no es causalidad.

Uso:
    python tests/referencia/calcular_esperado.py                 escribe esperado.json
    python tests/referencia/calcular_esperado.py --d-corregida   lo imprime con d real + 0,5 y no escribe
"""

import argparse
import datetime
import hashlib
import json
import re
import sys
import unicodedata
from decimal import Decimal, getcontext, localcontext
from fractions import Fraction
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CARPETA = Path(__file__).resolve().parent
MUESTRA = CARPETA / "muestra"
DICCIONARIO = MUESTRA / "rxnorm"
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
# 1.4, BCPNN (Norén et al. 2013, §3.1), a mano: α1 = α2 = ½ y el percentil 2,5 %.
ALFA_BCPNN = Fraction(1, 2)
NIVEL_IC025 = Fraction(25, 1000)
# Newton en Decimal: iteraciones máximas; si no converge, falla (dictamen previo, §7).
ITER_MAX_CUANTIL = 200
# Dictamen de la 1.0, D5: 8760 horas por año (365 días). Aquí a mano, sin leer config.toml.
HORAS_POR_ANIO = 8760
# 1.1, R8: largo máximo de prod_ai_norm ([rxnorm] clave_max_caracteres), a mano; y las
# comillas de borde que se quitan (dictamen de la 1.1, D3, paso 1).
CLAVE_MAX_CARACTERES = 200
COMILLAS = "\"'`\u201c\u201d\u2018\u2019"
SEPARADOR_PROD_AI = "\\"
# 1.1, PA1-PA4: valores de pa_origen y métodos del diccionario por campo.
ORIGENES = ("prod_ai", "nombre", "nombre_sin_forma", "conflicto", "ambiguo", "sin_pa")
# 1.1, PA5 (paso 7): valores de unidad_tipo en senales_principio_activo (D2).
TIPOS_UNIDAD = ("principio_activo", "sin_pa")
METODOS = {"prod_ai": {"prod_ai", "prod_ai_norm", "ambiguo"},
           "drugname_norm": {"nombre", "nombre_norm", "nombre_sin_forma", "nombre_sin_forma_norm", "ambiguo"}}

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
     "destino": "1.5"},
    {"id": "pais_solo_espacios",
     "regla": "D4 y G1: un reporter_country de solo espacios queda como texto vacío y es NACIONAL",
     "inicio": "Un `reporter_country` de solo espacios queda como `\"\"` y acaba en nivel `NACIONAL`",
     "destino": "3.1"},
    {"id": "age_cod_sin_normalizar",
     "regla": "D2: age_cod se compara tal cual; «yr» y « YR» dan age_years nula (desde la 1.0, HR se "
              "convierte con 8760 horas por año y ya no es parte de este fallo)",
     "inicio": "`age_cod` se compara sin normalizar: «yr» o « YR» dan edad nula",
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
        "ic025_umbral": Fraction(valores["senal.ic025_umbral"]),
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


def leer_eliminados(muestra=MUESTRA):
    """Listas de casos eliminados (1.0, E1 y D4): (filas, líneas descartadas).

    Cada fila es {caseid, trimestre_lista, linea, valido}. Las carpetas se llaman
    `Deleted` o `DELETED` y el nombre del fichero tiene uno de tres formatos; tiene
    que haber uno por trimestre. Por línea: se recorta espacio, tabulador y CR, se
    descartan las que quedan vacías y se compara por cadena (sin ceros a la izquierda).
    """
    formatos = [re.compile(r"DELETE\d{2}Q\d\.txt"),
                re.compile(r"\d{2}Q\dDeletedCases\.txt"), re.compile(r"ADR\d{2}Q\dDeletedCases\.txt")]
    filas, descartadas = [], 0
    for carpeta in sorted(Path(muestra).glob("faers_ascii_*")):
        trimestre = carpeta.name.removeprefix("faers_ascii_")
        ficheros = [f for d in carpeta.iterdir() if d.is_dir() and d.name.lower() == "deleted"
                    for f in sorted(d.iterdir()) if f.is_file()]
        if len(ficheros) != 1 or not any(m.fullmatch(ficheros[0].name) for m in formatos):
            raise ValueError(f"{trimestre}: se espera un fichero de eliminados con un formato conocido, hay {ficheros}")
        lineas = ficheros[0].read_bytes().decode("ascii").split("\n")
        if lineas[-1] == "":
            lineas.pop()  # lo que queda tras el último fin de línea no es una línea
        for n, linea in enumerate(lineas, start=1):
            id_ = linea.strip(" \t\r")
            if id_ == "":
                descartadas += 1
                continue
            valido = re.fullmatch(r"[0-9]{1,9}", id_) is not None
            filas.append({"caseid": id_ if valido else None, "trimestre_lista": trimestre,
                          "linea": n, "valido": valido})
    return filas, descartadas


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
              "WK": Fraction(1, 52), "DY": Fraction(1, 365),
              "HR": Fraction(1, HORAS_POR_ANIO)}.get(age_cod)  # HR: D5 de la 1.0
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


_ESPACIOS_R5 = " \t\n\x0b\x0c\r"
_APERTURA_R5 = {"]": "[", "}": "{", "^": "^"}


def _protegido(s, i):
    """R5 revisada (dictamen final de la 1.1, 5a): ¿el carácter s[i] de la cola se conserva?

    Un «%» precedido de un dígito, con o sin espacios en medio, o un «]», «}» o «^» de
    cierre cuya apertura («[», «{» u otro «^») aparece antes en el nombre."""
    c = s[i]
    if c == "%":
        j = i - 1
        while j >= 0 and s[j] in _ESPACIOS_R5:
            j -= 1
        return j >= 0 and unicodedata.category(s[j]).startswith("N")
    return c in _APERTURA_R5 and _APERTURA_R5[c] in s[:i]


def drugname_norm(nombre):
    """R2-R6 de la 1.1, en el orden del dictamen previo de la 1.1 (D7). None si el nombre es nulo.

    R2: cada paréntesis cerrado con su contenido y los espacios que lo preceden; después,
    desde el primer «(» que no tiene «)» detrás hasta el final, con los espacios que lo
    preceden, solo si queda texto antes. R3 y R4: minúsculas y recorte. R5: la cola de
    caracteres que no son letra ni número (`[^\\p{L}\\p{N}]+$`, espacios incluidos), que se
    detiene en un carácter protegido (`_protegido`: «%» tras un dígito y cierres con su
    apertura antes; dictamen final de la 1.1, 5a). R6:
    cada tramo de espacios pasa a uno y se recorta otra vez.
    """
    if nombre is None:
        return None
    s = re.sub(r"\s*\(.*?\)", "", nombre, flags=re.ASCII)  # R2, paréntesis cerrados
    abierto = re.search(r"\s*\([^)]*$", s, flags=re.ASCII)  # R2, el primero sin cerrar
    if abierto is not None and abierto.start() > 0:
        s = s[:abierto.start()]
    s = s.lower().strip(" ")                               # R3 y R4 (trim: solo el espacio ASCII)
    fin = len(s)
    while fin > 0 and not s[fin - 1].isalnum() and not _protegido(s, fin - 1):  # R5: \p{L} y \p{N}
        fin -= 1
    return _recortar(_colapsar(s[:fin]))                   # R6, con el recorte final


def prod_ai_norm(prod_ai):
    """R8 (1.1): clave de prod_ai para la cascada. None si no queda clave.

    Por componente (separados por «\\»): minúsculas, tramos de espacios a uno, recorte,
    comillas de borde fuera y recorte otra vez. Un componente vacío se descarta; uno con
    un carácter de control anula la clave. Los componentes van ordenados y sin repetir,
    para que el orden de la combinación no cambie la clave, y la clave entera no pasa de
    CLAVE_MAX_CARACTERES.
    """
    if prod_ai is None:
        return None
    partes = set()
    for parte in prod_ai.split(SEPARADOR_PROD_AI):
        p = _recortar(_recortar(_colapsar(parte.lower())).strip(COMILLAS))
        if any(ord(c) < 32 or ord(c) == 127 for c in p):
            return None
        if p:
            partes.add(p)
    clave = SEPARADOR_PROD_AI.join(sorted(partes))
    return clave if clave and len(clave) <= CLAVE_MAX_CARACTERES else None


def leer_diccionario(carpeta=DICCIONARIO):
    """Diccionario de equivalencias: ({(huella, campo): (rxcui_pa, metodo)}, {rxcui_pa: unidad}, largo).

    Lee los 16 equivalencias_<h>.tsv y unidades.tsv partiendo por tabulador; el largo de
    la huella sale de meta.json.
    """
    carpeta = Path(carpeta)
    meta = json.loads((carpeta / "meta.json").read_text(encoding="utf-8"))
    largo = meta["huella_hex"]
    filas = {}
    for h in "0123456789abcdef":
        lineas = (carpeta / f"equivalencias_{h}.tsv").read_text(encoding="utf-8").split("\n")
        assert lineas[0] == "huella\tcampo\trxcui_pa\tmetodo" and lineas[-1] == "", h
        for linea in lineas[1:-1]:
            huella_, campo, rxcui, metodo = linea.split("\t")
            assert len(huella_) == largo and huella_[0] == h and rxcui.isdigit(), linea
            assert metodo in METODOS[campo], f"método {metodo} con el campo {campo}"
            assert (metodo == "ambiguo") == (rxcui == "0"), linea
            assert (huella_, campo) not in filas, linea
            filas[(huella_, campo)] = (rxcui, metodo)
    lineas = (carpeta / "unidades.tsv").read_text(encoding="utf-8").split("\n")
    assert lineas[0] == "rxcui_pa\tunidad" and lineas[-1] == ""
    unidades = dict(linea.split("\t") for linea in lineas[1:-1])
    faltan = {r for r, m in filas.values() if m != "ambiguo"} - set(unidades)
    assert not faltan, f"rxcui_pa sin unidad: {sorted(faltan)}"
    return filas, unidades, largo


def principio_activo(nombre, clave_prod_ai, diccionario):
    """PA1-PA4 (1.1, D3): (rxcui_pa, principio_activo, pa_origen) de una fila.

    PA1: prod_ai_norm exacto en el campo `prod_ai`. PA2 y PA3: drugname_norm exacto en el
    campo `drugname_norm` (el diccionario ya dice si salió sin palabras de forma). Gana la
    primera que da un principio activo; un «ambiguo» no da principio activo y la cascada
    sigue. Si prod_ai y el nombre dan principios activos distintos, gana prod_ai y la fila
    es `conflicto`. PA4: sin principio activo, `ambiguo` si alguna clave era ambigua y
    `sin_pa` si no.
    """
    filas, unidades, largo = diccionario

    def buscar(clave, campo):
        if clave is None:
            return None
        return filas.get((hashlib.sha256(clave.encode("utf-8")).hexdigest()[:largo], campo))

    por_pa, por_nombre = buscar(clave_prod_ai, "prod_ai"), buscar(nombre, "drugname_norm")
    pa = por_pa if por_pa is not None and por_pa[1] != "ambiguo" else None
    no = por_nombre if por_nombre is not None and por_nombre[1] != "ambiguo" else None
    if pa is not None:
        origen = "conflicto" if no is not None and no[0] != pa[0] else "prod_ai"
        return pa[0], unidades[pa[0]], origen
    if no is not None:
        origen = "nombre_sin_forma" if no[1].startswith("nombre_sin_forma") else "nombre"
        return no[0], unidades[no[0]], origen
    return None, None, "ambiguo" if (por_pa or por_nombre) else "sin_pa"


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


def clave_de_desempate(f, columnas):
    """D7 de la 1.0: caseversion, trimestre, primaryid y hash de la fila, todos descendentes.

    El hash es el sha256 de las columnas de DEMO en el orden del fichero, con el vacío
    para un nulo y unidas con `$`, más el trimestre. Solo decide si coinciden las tres
    claves anteriores (dos filas del mismo trimestre y primaryid), cosa que la muestra no tiene.
    """
    texto = "$".join(["" if f[c] is None else f[c] for c in columnas] + [f["trimestre"]])
    return (int(f["caseversion"]), f["trimestre"], int(f["primaryid"]),
            hashlib.sha256(texto.encode("ascii")).hexdigest())


def curar(bronce, trimestres_recodificados, eliminados=(), diccionario=None):
    """Tablas de plata según la especificación: {tabla: [fila]}.

    `eliminados` son los caseid de las listas de la FDA (E1): salen todas sus versiones
    antes de deduplicar. `diccionario` es el de `leer_diccionario` (1.1, R8 y PA1-PA4).
    """
    if diccionario is None:
        diccionario = leer_diccionario()
    columnas = [c for c in bronce["DEMO"][0] if c != "trimestre"]
    # D1 y D7: una fila por caseid, la que gana por (caseversion, trimestre, primaryid, hash).
    ultima = {}
    for f in bronce["DEMO"]:
        if f["caseid"] in eliminados:
            continue
        previa = ultima.get(f["caseid"])
        if previa is None or clave_de_desempate(f, columnas) > clave_de_desempate(previa, columnas):
            ultima[f["caseid"]] = f
    demo = []
    for f in sorted(ultima.values(), key=lambda f: f["primaryid"]):
        g = dict(f)
        g["age_years"] = edad_en_anos(f["age"], f["age_cod"])                 # D2, D3 y, desde la 1.0, D5 (HR)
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
            f["prod_ai_norm"] = prod_ai_norm(f["prod_ai"])  # R8
            f["rxcui_pa"], f["principio_activo"], f["pa_origen"] = principio_activo(  # PA1-PA4, todos los roles
                f["drugname_norm"], f["prod_ai_norm"], diccionario)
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

def por_grafia(f):
    """Clave de senales_prr_ror: la grafía."""
    return (f["drugname_norm"],)


def por_principio_activo(f):
    """Clave de senales_principio_activo (PA5): (unidad_tipo, unidad, rxcui_pa); rxcui_pa
    es None sin principio activo."""
    if f["principio_activo"] is not None:
        return ("principio_activo", f["principio_activo"], f["rxcui_pa"])
    return ("sin_pa", f["drugname_norm"], None)


def pares(plata, clave=por_grafia):
    """(primaryid, clave, pt_norm) distintos, solo con el sospechoso primario."""
    farmacos, reacciones = {}, {}
    for f in plata["drug_curado"]:
        if f["rol"] == "PS":
            farmacos.setdefault(f["primaryid"], set()).add(clave(f))
    for f in plata["reac_curado"]:
        reacciones.setdefault(f["primaryid"], set()).add(f["pt_norm"])
    return {(p, d, r) for p in farmacos.keys() & reacciones.keys()
            for d in farmacos[p] for r in reacciones[p]}


def _decimal(x):
    return Decimal(x.numerator) / Decimal(x.denominator)


# --- BCPNN (1.4): forma cerrada de la gamma de forma semientera, en Decimal ----------

# Por encima de este x, erf(√x) sale de 1 − erfc(√x) (fracción continua) y no de la serie.
X_MAX_SERIE_ERF = 30


def _pi():
    """π en Decimal con la precisión del contexto (receta de la documentación de `decimal`)."""
    with localcontext() as ctx:
        ctx.prec += 2
        anterior, t, s, n, na, d, da = 0, Decimal(3), Decimal(3), 1, 0, 0, 24
        while s != anterior:
            anterior = s
            n, na = n + na, na + 8
            d, da = d + da, da + 32
            t = (t * n) / d
            s += t
    return +s


def _erf_raiz(x):
    """erf(√x) en Decimal, x > 0.

    Con x ≤ X_MAX_SERIE_ERF, la serie de Maclaurin, Σ (−1)^k z^(2k+1) / (k! (2k + 1)), con
    cifras de más por la cancelación (los términos llegan a e^x). Con x mayor, 1 − erfc(√x),
    con la fracción continua de Laplace, √π e^(z²) erfc(z) = 1 / (z + ½/(z + 1/(z + 3/2/(z + …)))),
    evaluada hacia atrás y doblando la profundidad hasta que no cambia.
    """
    prec = getcontext().prec
    if x <= X_MAX_SERIE_ERF:
        with localcontext() as ctx:
            ctx.prec = prec + 20
            z = x.sqrt()
            cota = Decimal(10) ** -(prec + 10)
            total, termino, k = Decimal(0), z, 0
            while k <= x or abs(termino) > cota:
                total += termino / (2 * k + 1)
                k += 1
                termino = -termino * x / k
            resultado = 2 * total / _pi().sqrt()
        return +resultado
    with localcontext() as ctx:
        ctx.prec = prec + 10
        z = x.sqrt()
        anterior, profundidad = None, 64
        while True:
            t = z
            for j in range(profundidad, 0, -1):
                t = z + Decimal(j) / 2 / t
            erfc = (-x).exp() / (_pi().sqrt() * t)
            if anterior is not None and abs(erfc - anterior) <= abs(erfc) * Decimal(10) ** -(prec + 5):
                break
            if profundidad > 10 ** 6:
                raise ArithmeticError(f"erfc(√{x}) sin converger")
            anterior, profundidad = erfc, profundidad * 2
        resultado = 1 - erfc
    return +resultado


def gamma_semientera(n, x):
    """(P(n + ½, x), densidad de la gamma de forma n + ½ en x), escala inversa 1, en Decimal.

    Forma cerrada (dictamen previo de la 1.4, §4): P(½, x) = erf(√x) y
    P(s + 1, x) = P(s, x) − x^s e^−x / Γ(s + 1), así que
    P(n + ½, x) = erf(√x) − Σ_{k=0}^{n−1} t_k, con t_k = e^−x x^(k+½) / Γ(k + 3/2).
    La densidad en x de la forma n + ½ es t_{n−1} (con n = 0, e^−x / √(πx)).
    """
    raiz_pi = _pi().sqrt()
    termino = (-x).exp() * x.sqrt() / (raiz_pi / 2)     # t_0, con Γ(3/2) = √π / 2
    suma, densidad = Decimal(0), (-x).exp() / (raiz_pi * x.sqrt())
    for k in range(n):
        suma += termino
        densidad = termino
        termino = termino * x / (Decimal(2 * k + 3) / 2)  # Γ(k + 5/2) = (k + 3/2) Γ(k + 3/2)
    return _erf_raiz(x) - suma, densidad


def cuantil_gamma_semientera(n, p):
    """G⁻¹(p; n + ½, 1) en Decimal, por Newton sobre la forma cerrada, con salvaguarda de
    bisección. Falla si no converge (nunca devuelve un valor sin converger)."""
    with localcontext() as ctx:
        ctx.prec = PRECISION + 10
        p = _decimal(Fraction(p))
        s = Decimal(n) + Decimal(1) / 2
        bajo, alto = Decimal(0), s + 10 * s.sqrt() + 10
        assert gamma_semientera(n, alto)[0] > p
        x = max(s - 2 * s.sqrt(), s / 4)
        for _ in range(ITER_MAX_CUANTIL):
            prob, densidad = gamma_semientera(n, x)
            if prob < p:
                bajo = x
            else:
                alto = x
            siguiente = x - (prob - p) / densidad
            if not bajo < siguiente < alto:
                siguiente = (bajo + alto) / 2
            if abs(siguiente - x) <= x * Decimal(10) ** -PRECISION:
                return siguiente
            x = siguiente
    raise ArithmeticError(f"cuantil {p} de la gamma de forma {n} + ½ sin converger")


def delta_ic025(a):
    """δ(a) = log2(a + ½) − log2 G⁻¹(0,025; a + ½, 1), en Decimal (ADR 0103)."""
    with localcontext() as ctx:
        ctx.prec = PRECISION + 10
        s = _decimal(Fraction(a) + ALFA_BCPNN)
        return (s / cuantil_gamma_semientera(a, NIVEL_IC025)).ln() / Decimal(2).ln()


def bcpnn(n, a_real, b_real, c_real, u):
    """IC, IC025 e ic_significativo del BCPNN (Norén et al. 2013, §3.1, α = ½) con las
    casillas reales: O = a, E = (a + b)(a + c) / N exacta en Fraction."""
    e = Fraction((a_real + b_real) * (a_real + c_real), n)
    with localcontext() as ctx:
        ctx.prec = PRECISION
        ic = (_decimal(Fraction(a_real) + ALFA_BCPNN) / _decimal(e + ALFA_BCPNN)).ln() / Decimal(2).ln()
        ic025 = ic - delta_ic025(a_real)
        ic_sig = ic025 > _decimal(u["ic025_umbral"])
    return {"ic": ic, "ic025": ic025, "ic_significativo": ic_sig}


def medidas(n, a_real, b_real, c_real, u, d_corregida=False):
    """Fila de la tabla 2x2 corregida y sus medidas, exactas.

    criterio.md: +0,5 en a, b y c; d = N − a − b − c + 0,5 con a, b y c ya
    corregidas (d real − 1, fallo conocido con destino 1.5, ADR 0107). Con
    d_corregida=True, d = d real + 0,5. χ² lleva N en los dos casos. Desde la 1.4,
    también ic, ic025 e ic_significativo (bcpnn), con las casillas reales: no
    dependen de la corrección ni de d.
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
            "ror_ic_sup": ic_sup, "chi2": chi2, "es_senal": es_senal, "ror_significativo": ror_sig,
            **bcpnn(n, a_real, b_real, c_real, u)}


COLUMNAS_CLAVE = {por_grafia: ("drugname_norm",), por_principio_activo: ("unidad_tipo", "unidad", "rxcui_pa")}
# Marcas de cada fila que las tablas del LEEME declaran («sí», «no» o «fuera»).
COLUMNAS_MARCA = ("es_senal", "ror_significativo", "ic_significativo")


def oro(plata, u, d_corregida=False, clave=por_grafia):
    """N y las filas de senales_prr_ror o, con clave=por_principio_activo, de
    senales_principio_activo (combinaciones con a ≥ casos_min)."""
    todos = pares(plata, clave)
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
            filas.append({**dict(zip(COLUMNAS_CLAVE[clave], farmaco)), "pt_norm": reaccion,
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
        if len(celdas) != 10 or not celdas[3].isdigit():
            continue
        letra = celdas[1].lower()
        filas[(f"farmaco {letra}", f"reaccion {letra}")] = {
            "caso": celdas[0], "abcd": tuple(int(x) for x in celdas[3:7]),
            "es_senal": celdas[7], "ror_significativo": celdas[8], "ic_significativo": celdas[9]}
    return n, filas


def contrastar(n, casillas, filas, u, ruta=LEEME):
    """Falla si las cifras calculadas no son las de la tabla de diseño del LEEME."""
    n_diseno, tabla = diseno(ruta)
    errores = []
    if n != n_diseno:
        errores.append(f"N = {n}, el LEEME dice {n_diseno}")
    evaluadas = {(f["drugname_norm"], f["pt_norm"]): f for f in filas}
    casillas = {(k[0], r): v for (k, r), v in casillas.items()}
    esperadas = {k for k, v in tabla.items() if v["abcd"][0] >= u["casos_min"]}
    if set(evaluadas) != esperadas:
        errores.append(f"combinaciones con a ≥ casos_min distintas del diseño: {sorted(set(evaluadas) ^ esperadas)}")
    for clave, v in tabla.items():
        a, b, c = casillas.get(clave, (0, 0, 0))
        if (a, b, c, n - a - b - c) != v["abcd"]:
            errores.append(f"{v['caso']}: casillas {(a, b, c, n - a - b - c)}, el LEEME dice {v['abcd']}")
        if clave in evaluadas:
            for columna in COLUMNAS_MARCA:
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


def casos_pa(drug):
    """1.1: filas de drug_curado con prod_ai, con principio activo o cuyo drugname_norm se
    llama como un principio activo de la muestra (D2), agrupadas por
    [rol, drugname_norm, prod_ai_norm, pa_origen, rxcui_pa, principio_activo]."""
    nombres_pa = {f["principio_activo"] for f in drug if f["principio_activo"] is not None}
    conteo = {}
    for f in drug:
        if f["prod_ai"] is not None or f["pa_origen"] != "sin_pa" or f["drugname_norm"] in nombres_pa:
            clave = json.dumps([f["rol"], f["drugname_norm"], f["prod_ai_norm"], f["pa_origen"],
                                f["rxcui_pa"], f["principio_activo"]], ensure_ascii=False)
            conteo[clave] = conteo.get(clave, 0) + 1
    return [[json.loads(k), conteo[k]] for k in sorted(conteo)]


def diseno_pa(ruta=LEEME):
    """Tabla «Casos de principio activo» del LEEME: [(caso, rol, drugname_norm, prod_ai_norm,
    pa_origen, principio_activo)], con None en las celdas «—»."""
    filas = []
    for linea in _bloque(Path(ruta).read_text(encoding="utf-8"), "referencia:pa").splitlines():
        celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
        if len(celdas) != 8 or not re.fullmatch(r"[A-Z][0-9]", celdas[0]):
            continue
        valor = [None if c == "—" else c.strip("`") for c in celdas[4:]]
        filas.append((celdas[0], celdas[1], *valor))
    return filas


def diseno_oro_pa(ruta=LEEME):
    """Tabla «Oro por principio activo» del LEEME: {(unidad_tipo, unidad, rxcui_pa, reacción):
    fila}, con rxcui_pa None en la celda «—»."""
    filas = {}
    for linea in _bloque(Path(ruta).read_text(encoding="utf-8"), "referencia:oro_pa").splitlines():
        celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
        if len(celdas) != 12 or not celdas[5].isdigit():
            continue
        rxcui = None if celdas[3] == "—" else celdas[3].strip("`")
        clave = (celdas[1].strip("`"), celdas[2].strip("`"), rxcui, celdas[4].strip("`"))
        filas[clave] = {"caso": celdas[0], "abcd": tuple(int(x) for x in celdas[5:9]),
                        "es_senal": celdas[9], "ror_significativo": celdas[10],
                        "ic_significativo": celdas[11]}
    return filas


def contrastar_oro_pa(n, n_pa, casillas_pa, filas, filas_pa, u, ruta=LEEME):
    """Falla si senales_principio_activo no es lo que dice el LEEME (PA5): la misma N, las
    filas de la tabla «Oro por principio activo» con sus casillas y, el resto de filas, las
    de senales_prr_ror como grafías sin principio activo, con las mismas cifras."""
    tabla = diseno_oro_pa(ruta)
    errores = []
    if n_pa != n:
        errores.append(f"N por principio activo = {n_pa}, por grafía = {n}")
    evaluadas = {(f["unidad_tipo"], f["unidad"], f["rxcui_pa"], f["pt_norm"]): f for f in filas_pa}
    for (tipo, unidad, rxcui, reaccion), v in tabla.items():
        a, b, c = casillas_pa.get(((tipo, unidad, rxcui), reaccion), (0, 0, 0))
        if (a, b, c, n_pa - a - b - c) != v["abcd"]:
            errores.append(f"{v['caso']}: casillas {(a, b, c, n_pa - a - b - c)}, el LEEME dice {v['abcd']}")
        fila = evaluadas.get((tipo, unidad, rxcui, reaccion))
        for columna in COLUMNAS_MARCA:
            calculado = "fuera" if fila is None else ("sí" if fila[columna] else "no")
            if v[columna] != calculado:
                errores.append(f"{v['caso']}: {columna} {calculado}, el LEEME dice {v[columna]}")
    resto = {k: f for k, f in evaluadas.items() if k not in tabla}
    por_grafia_sin_pa = {("sin_pa", f["drugname_norm"], None, f["pt_norm"]): f for f in filas}
    if set(resto) != set(por_grafia_sin_pa):
        errores.append(f"filas fuera de la tabla del LEEME distintas de las de senales_prr_ror: "
                       f"{sorted(set(resto) ^ set(por_grafia_sin_pa))}")
    for k in set(resto) & set(por_grafia_sin_pa):
        quitar = ("unidad_tipo", "unidad", "rxcui_pa", "drugname_norm")
        if ({c: x for c, x in resto[k].items() if c not in quitar}
                != {c: x for c, x in por_grafia_sin_pa[k].items() if c not in quitar}):
            errores.append(f"{k}: cifras distintas de las de senales_prr_ror")
    if {f["unidad_tipo"] for f in filas_pa} - set(TIPOS_UNIDAD):
        errores.append("unidad_tipo fuera de PA5")
    if errores:
        raise AssertionError("senales_principio_activo no cuadra con el LEEME:\n  " + "\n  ".join(errores))
    return {k: v["caso"] for k, v in tabla.items()}


def contrastar_pa(drug, ruta=LEEME):
    """Falla si las filas de casos_pa no son, una a una, las de la tabla del LEEME."""
    obtenidas = sorted(json.dumps(k[:4] + k[5:]) for k, n in casos_pa(drug) for _ in range(n))
    esperadas = sorted(json.dumps(list(f[1:])) for f in diseno_pa(ruta))
    if obtenidas != esperadas:
        sobran = sorted(set(obtenidas) - set(esperadas))
        faltan = sorted(set(esperadas) - set(obtenidas))
        raise AssertionError("los casos de principio activo no cuadran con el LEEME:\n  "
                             f"de más: {sobran}\n  de menos: {faltan}")
    origenes = {f["pa_origen"] for f in drug}
    assert origenes <= set(ORIGENES), origenes - set(ORIGENES)


def resumen_plata(plata):
    demo, drug, reac = plata["demo_curado"], plata["drug_curado"], plata["reac_curado"]
    ther, geo = plata["ther_curado"], plata["demo_geo"]
    return {
        "demo_curado": {
            **_base(demo), "caseid_distintos": len({f["caseid"] for f in demo}),
            "caseversion": distribucion(demo, "caseversion"),
            "sex": distribucion(demo, "sex"),
            "age_years_nulos": sum(f["age_years"] is None for f in demo),
            # 1.0: HR convertidas (D5) y edad sin unidad (D6, control age_sin_unidad)
            "age_hr_convertidas": sum(f["age_cod"] == "HR" and f["age_years"] is not None for f in demo),
            "age_con_edad_sin_unidad": sum(f["age"] is not None and f["age_cod"] is None for f in demo),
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
            # 1.1: R8 y PA1-PA4
            "prod_ai_norm": distribucion(drug, "prod_ai_norm"),
            "rxcui_pa": distribucion(drug, "rxcui_pa"),
            "principio_activo": distribucion(drug, "principio_activo"),
            "pa_origen": distribucion(drug, "pa_origen"),
            "pa_casos": casos_pa(drug),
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


def resumen_eliminados(lineas, descartadas, bronce_demo, plata_demo):
    """Cifras de las listas de eliminados: lo que sale de bronce y de demo_curado (1.0)."""
    validas = [f for f in lineas if f["valido"]]
    ids = {f["caseid"] for f in validas}
    primera = {}
    for f in validas:
        primera[f["caseid"]] = min(primera.get(f["caseid"], f["trimestre_lista"]), f["trimestre_lista"])
    con_demo = {f["caseid"] for f in bronce_demo} & ids
    # Reaparecido: su DEMO más reciente es de un trimestre posterior al de su primera lista.
    reaparecidos = {i for i in con_demo
                    if max(f["trimestre"] for f in bronce_demo if f["caseid"] == i) > primera[i]}
    return {
        "lineas_descartadas_vacias": descartadas,
        "filas_deleted": len(lineas), "validas": len(validas), "invalidas": len(lineas) - len(validas),
        "caseid_distintos": len(ids), "caseid_con_demo": len(con_demo), "caseid_sin_demo": len(ids - con_demo),
        "reaparecidos": len(reaparecidos),
        "filas_demo_excluidas": sum(f["caseid"] in ids for f in bronce_demo),
        "casos_excluidos": len(con_demo),
        "casos_antes_de_excluir": len({f["caseid"] for f in bronce_demo}),
        "casos_despues_de_excluir": len({f["caseid"] for f in plata_demo}),
        "por_trimestre_lista": distribucion(validas, "trimestre_lista"),
    }


def fallos_fijados(plata, n, filas, d_corregida):
    """Los fallos de FALLOS con lo que dejan en la muestra."""
    demo, geo = plata["demo_curado"], plata["demo_geo"]
    en_muestra = {
        "d_menos_1": {"d_corregida": d_corregida, "n": n,
                      # Sin corregir d, las cuatro casillas suman N + 0,5 en todas las filas.
                      "suma_casillas_corregidas": sorted({float(f["a"] + f["b"] + f["c"] + f["d"])
                                                          for f in filas})},
        "pais_solo_espacios": {"filas": sum(f["reporter_country"] == "" for f in geo),
                               "nivel_geografico": sorted({f["nivel_geografico"] for f in geo
                                                           if f["reporter_country"] == ""})},
        "age_cod_sin_normalizar": {
            "age_cod": sorted({f["age_cod"] for f in demo if f["age_cod"] in ("yr", " YR")}),
            "filas": sum(f["age_cod"] in ("yr", " YR") for f in demo),
            "age_years_nulos": sum(f["age_cod"] in ("yr", " YR") and f["age_years"] is None for f in demo)},
    }
    return [{**f, "en_la_muestra": en_muestra[f["id"]]} for f in FALLOS]


def calcular(muestra=MUESTRA, d_corregida=False):
    """Devuelve el esperado como dict listo para JSON."""
    u = umbrales()
    bronce = leer_bronce(muestra)
    lineas, descartadas = leer_eliminados(muestra)
    ids_eliminados = {f["caseid"] for f in lineas if f["valido"]}
    plata = curar(bronce, u["trimestres_recodificados"], ids_eliminados, leer_diccionario())
    n, casillas, filas = oro(plata, u, d_corregida)
    n_pa, casillas_pa, filas_pa = oro(plata, u, d_corregida, por_principio_activo)
    casos = contrastar(n, casillas, filas, u) if not d_corregida else {}
    casos_pa = contrastar_oro_pa(n, n_pa, casillas_pa, filas, filas_pa, u) if not d_corregida else {}
    contrastar_pa(plata["drug_curado"])
    senales = sum(f["es_senal"] for f in filas)
    ror_sig = sum(f["ror_significativo"] for f in filas)
    ambas = sum(f["es_senal"] and f["ror_significativo"] for f in filas)
    return {
        "aviso": AVISO,
        "fuentes": {"muestra": "tests/referencia/muestra", "diccionario": "tests/referencia/muestra/rxnorm",
                    "plata": "tests/referencia/LEEME.md",
                    "oro": "docs/criterio.md", "umbrales": "docs/criterio.md (criterio:valores)"},
        "d_corregida": d_corregida,
        "umbrales": {
            "senal": {"prr_min": float(u["prr_min"]), "casos_min": u["casos_min"],
                      "chi2_min": float(u["chi2_min"]), "ror_ic_inf_umbral": float(u["ror_ic_inf_umbral"]),
                      "ic025_umbral": float(u["ic025_umbral"])},
            "geografia": {"trimestres_recodificados": u["trimestres_recodificados"]},
        },
        "bronce": {**{t.lower(): {"filas": len(bronce[t]), "por_trimestre": distribucion(bronce[t], "trimestre")}
                      for t in TABLAS},
                   # 1.0: tabla `deleted` de bronce, una fila por línea con un id (las vacías no cuentan)
                   "deleted": {"filas": len(lineas), "por_trimestre_lista": distribucion(lineas, "trimestre_lista")}},
        "eliminados": resumen_eliminados(lineas, descartadas, bronce["DEMO"], plata["demo_curado"]),
        "plata": resumen_plata(plata),
        "oro": {
            "senales_prr_ror": {
                "n": n, "combinaciones": len(filas), "senales": senales, "ror_significativas": ror_sig,
                "senal_y_ror": ambas, **resumen_bcpnn(filas),
                "filas": [{"caso": casos.get((f["drugname_norm"], f["pt_norm"])),
                           **{k: _valor(v) for k, v in f.items()}} for f in filas],
            },
            # 1.1, PA5: misma fórmula y misma N, por principio activo (D1 y D2).
            "senales_principio_activo": {
                "n": n_pa, "combinaciones": len(filas_pa),
                "senales": sum(f["es_senal"] for f in filas_pa),
                "ror_significativas": sum(f["ror_significativo"] for f in filas_pa),
                "senal_y_ror": sum(f["es_senal"] and f["ror_significativo"] for f in filas_pa),
                **resumen_bcpnn(filas_pa),
                "filas": [{"caso": casos_pa.get((f["unidad_tipo"], f["unidad"], f["rxcui_pa"], f["pt_norm"]),
                                                casos.get((f["unidad"], f["pt_norm"]))
                                                if f["unidad_tipo"] == "sin_pa" else None),
                           **{k: _valor(v) for k, v in f.items()}} for f in filas_pa],
            },
        },
        "fallos_fijados": fallos_fijados(plata, n, filas, d_corregida),
    }


def resumen_bcpnn(filas):
    """1.4: señales según criterio BCPNN (IC025 > umbral) y su cruce con el criterio PRR,
    contado por las dos marcas (dictamen previo de la 1.4, §6)."""
    def cuantas(senal, ic):
        return sum(f["es_senal"] is senal and f["ic_significativo"] is ic for f in filas)
    return {"ic_significativas": sum(f["ic_significativo"] for f in filas),
            "cruce_ic_prr": {"senal_e_ic": cuantas(True, True), "senal_sin_ic": cuantas(True, False),
                             "ic_sin_senal": cuantas(False, True), "ninguna": cuantas(False, False)}}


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
    for tabla in ("senales_prr_ror", "senales_principio_activo"):
        o = esperado["oro"][tabla]
        print(f"{ESPERADO.relative_to(RAIZ)}, {tabla}: N = {o['n']}, {o['combinaciones']} combinaciones, "
              f"{o['senales']} señales según el criterio PRR, {o['ror_significativas']} con ROR "
              f"significativo, {o['senal_y_ror']} con las dos y {o['ic_significativas']} señales "
              f"según el criterio BCPNN (IC025 > umbral).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
