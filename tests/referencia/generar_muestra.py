"""
generar_muestra.py

Genera la muestra sintética de la prueba de referencia (tarea 0.5) en formato
FAERS ASCII: dos trimestres (2025q2 y 2025q3) con las siete tablas.

- Solo biblioteca estándar, determinista y sin leer data/raw: las cabeceras se
  copiaron una vez con `head -n 1` y van aquí como constantes.
- Contenido inventado y solo ASCII. Una señal de esta muestra es un artefacto de
  su diseño, no una señal clínica, y una señal no es causalidad.
- Antes de escribir, comprueba el diseño de tests/referencia/LEEME.md:
  N, que las únicas combinaciones con a >= casos_min son las diseñadas, las
  casillas de cada una y la distancia de cada par a su umbral. Las casillas se
  derivan de la especificación de plata del LEEME y la fórmula de
  docs/criterio.md («Tabla 2x2 y corrección» y «Señal global»), sin importar
  nada de src/. Los umbrales se leen de la tabla criterio:valores de ese
  documento, que tests/test_criterio.py compara con config.toml.
- Aritmética exacta: Fraction en PRR y chi cuadrado y Decimal (50 cifras) en el
  límite inferior del IC95 del ROR, siguiendo a Evans et al. (2001) para PRR y
  chi cuadrado y a van Puijenbroek et al. (2002) para el ROR y su IC.

- Desde la 1.0 la muestra lleva también las listas de casos eliminados de la FDA
  (carpetas `DELETED` y `Deleted`, dos formatos de nombre, CRLF y LF, línea vacía,
  primera línea de espacios, un id de 7 cifras y uno con tabulador) y un empate de
  caseversion entre dos trimestres. Su semántica es la del dictamen previo de la
  1.0 (docs/ciencia/2026-12-11_1.0-dictamen-previo.md): el caseid eliminado sale
  en todas sus versiones y antes de deduplicar; la deduplicación desempata por
  caseversion, trimestre, primaryid y hash de la fila, todos descendentes.

- Desde la 1.1 (dictamen previo, docs/ciencia/2026-12-17_1.1-dictamen-previo.md):
  las variantes «FARMACO ALFA .», «FARMACO ALFA-» y «FARMACO ALFA (50 MG», que
  antes eran tres fármacos distintos, pasan a la A de ALFA con R2, R5 y R6
  corregidas; una variante con tabulador inicial prueba el recorte final de R6;
  20 reportes nuevos (que sustituyen a 20 de relleno, así que N no cambia)
  llevan `prod_ai` y los casos de la cascada por principio activo, y la muestra
  trae un diccionario de equivalencias sintético en `muestra/rxnorm/`, con el
  formato de data/diccionarios/rxnorm/ (huella sha256 de la clave, 16 hex). Los
  principios activos y sus RxCUI (99000x) son inventados.

- Desde el dictamen final de la 1.1 (condición C1, R5 revisada): nueve nombres con cola de
  signos (NOMBRES_R5) van como fármaco concomitante de otros tantos reportes de relleno, así
  que N, PS y las casillas no cambian.

Uso: python tests/referencia/generar_muestra.py [--tablas]
"""

import argparse
import hashlib
import json
import re
import sys
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
DESTINO = Path(__file__).resolve().parent / "muestra"
CRITERIO = RAIZ / "docs" / "criterio.md"

TRIMESTRES = ("2025q2", "2025q3")
TABLAS = ("DEMO", "DRUG", "REAC", "OUTC", "INDI", "THER", "RPSR")

# Cabeceras de data/raw/faers_ascii_2025q2 y 2025q3 (iguales en los dos),
# copiadas con `head -n 1` en solo lectura.
CABECERAS = {
    "DEMO": "primaryid$caseid$caseversion$i_f_code$event_dt$mfr_dt$init_fda_dt$fda_dt"
            "$rept_cod$auth_num$mfr_num$mfr_sndr$lit_ref$age$age_cod$age_grp$sex$e_sub"
            "$wt$wt_cod$rept_dt$to_mfr$occp_cod$reporter_country$occr_country",
    "DRUG": "primaryid$caseid$drug_seq$role_cod$drugname$prod_ai$val_vbm$route$dose_vbm"
            "$cum_dose_chr$cum_dose_unit$dechal$rechal$lot_num$exp_dt$nda_num$dose_amt"
            "$dose_unit$dose_form$dose_freq",
    "REAC": "primaryid$caseid$pt$drug_rec_act",
    "OUTC": "primaryid$caseid$outc_cod",
    "INDI": "primaryid$caseid$indi_drug_seq$indi_pt",
    "THER": "primaryid$caseid$dsg_drug_seq$start_dt$end_dt$dur$dur_cod",
    "RPSR": "primaryid$caseid$rpsr_cod",
}
# En los ficheros reales de esos dos trimestres DRUG usa CRLF y las demás LF.
FIN_DE_LINEA = {t: ("\r\n" if t == "DRUG" else "\n") for t in TABLAS}
TAMANO_MAX = 1024 * 1024

# Listas de casos eliminados (1.0): carpeta, nombre del fichero y fin de línea de
# cada trimestre, como los de data/raw (la carpeta es `DELETED` en 2020Q1 y 2020Q2
# y `Deleted` en el resto; los nombres, `DELETE<AA>Q<n>.txt`, `<AA>Q<n>DeletedCases.txt`
# o `ADR<AA>Q<n>DeletedCases.txt`).
ELIMINADOS = {
    "2025q2": ("DELETED", "DELETE25Q2.txt", "\r\n"),
    "2025q3": ("Deleted", "ADR25Q3DeletedCases.txt", "\n"),
}

# --- Parámetros del diseño (LEEME, «Diseño» y «Resolución declarada») ---------
N_OBJETIVO = 1030
# Dictamen previo, condición 7: cada miembro de un par, a entre 1e-6 y el 1 % de
# su umbral. La resolución declarada (0,5 %) tiene que superar esas distancias, y
# las demás combinaciones quedan a más del 5 % de cada umbral.
DISTANCIA_MIN = Fraction(1, 10**6)
DISTANCIA_MAX = Fraction(1, 100)
RESOLUCION = Fraction(1, 200)
MARGEN_OTROS = Fraction(1, 20)
# Fórmula de docs/criterio.md: corrección de 0,5 y el 1,96 del IC95.
CORRECCION = Fraction(1, 2)
Z_IC95 = Decimal("1.96")

# Combinaciones diseñadas: código, letra del fármaco y la reacción, A, B, C reales,
# casillas de C que no salen del relleno, umbral del par (o None) y qué aísla.
COMBINACIONES = [
    # 1.1: las tres variantes de C que R2, R5 y R6 de la 1.0 dejaban aparte pasan a A
    # (10 → 13 y C 4 → 1); el reporte de relleno con REACCION ALFA sigue igual.
    ("S1", "ALFA", 13, 4, 1, 0, None, "señal clara; lleva los casos de curación"),
    ("S2", "BETA", 3, 1, 1, 0, None, "a = 3 justo, señal por PRR y chi2"),
    ("S3", "GAMMA", 4, 6, 300, 0, None, "PRR < 2 con a >= 3"),
    ("S4", "DELTA", 3, 1, 319, 0, None, "PRR >= 2 y chi2 < 4"),
    ("S5", "EPSILON", 3, 1, 283, 0, None, "es_senal sin ror_significativo"),
    ("S6", "ETA", 24, 6, 550, 0, None, "ror_significativo sin es_senal"),
    ("S7", "THETA", 2, 1, 1, 0, None, "a = 2: fuera de la tabla, señal por PRR y chi2"),
    ("B0", "IOTA", 4, 0, 3, 0, None, "b real = 0"),
    ("C0", "KAPPA", 4, 3, 0, 0, None, "c real = 0"),
    ("P+", "LAMBDA", 13, 1, 456, 0, "prr", "PRR justo por encima de 2"),
    ("P-", "MU", 13, 1, 457, 0, "prr", "PRR justo por debajo de 2"),
    ("X+", "NU", 3, 1, 298, 0, "chi2", "chi2 justo por encima de 4"),
    ("X-", "XI", 3, 1, 299, 0, "chi2", "chi2 justo por debajo de 4"),
    ("I+", "OMICRON", 11, 2, 546, 0, "ic", "IC inferior justo por encima de 1"),
    ("I-", "PI", 11, 2, 547, 0, "ic", "IC inferior justo por debajo de 1"),
    # 1.0 (H5): sin ningún caso eliminado en a, a + b ni a + c; lleva un HR y un
    # age_cod nulo con edad. Los eliminados rodean a ALFA, BETA y GAMMA, no a esta.
    ("H5", "OMEGA", 3, 1, 1, 0, None, "a = 3 sin eliminados cerca (H5); lleva un HR y una edad sin unidad"),
    # 1.4 (D9, dictamen previo, §6): par I0±, mismo O = a y distinto C (solo cambia E). El
    # IC025 exacto (BCPNN, Norén 2013, alfa = 1/2) cae a +0,009 y a -0,009 de cero; los dos
    # miembros dan es_senal y ror_significativo iguales, así que el par prueba solo el IC025.
    ("I0+", "ALEPH", 6, 26, 58, 0, "ic025", "IC025 del BCPNN justo por encima de 0"),
    ("I0-", "GIMEL", 6, 26, 59, 0, "ic025", "IC025 del BCPNN justo por debajo de 0"),
]
# Edades fijas de los primeros reportes con el par de una combinación (1.0): 36 horas
# (HR, 36 / 8760 años) y una edad de 7 sin unidad (nula, regla R6 del dictamen).
EDAD_FIJA = {("OMEGA", 0): ("36", "HR"), ("OMEGA", 1): ("7", "")}
# Resultado que tiene que dar cada combinación según su papel en el diseño:
# (entra en la tabla con a >= casos_min, es_senal, ror_significativo). S7 no
# entra; sus dos últimos valores son los que daría si entrara.
RESULTADO_DISENADO = {
    "S1": (True, True, True), "S2": (True, True, True), "S3": (True, False, False),
    "S4": (True, False, False), "S5": (True, True, False), "S6": (True, False, True),
    "S7": (False, False, True), "B0": (True, True, True), "C0": (True, True, True),
    "P+": (True, True, True), "P-": (True, False, True), "X+": (True, True, False),
    "X-": (True, False, False), "I+": (True, False, True), "I-": (True, False, False),
    "H5": (True, True, True), "I0+": (True, True, True), "I0-": (True, True, True),
}
# 1.4 (dictamen previo, §6): el IC025 exacto de cada miembro del par I0± tiene que caer en
# estas bandas (positiva y negativa), y ninguna otra combinación puede estar a menos de
# MARGEN_IC025_OTROS de cero (la más cercana, según el dictamen, está a +0,081).
BANDA_IC025 = {"I0+": (Fraction(5, 1000), Fraction(20, 1000)), "I0-": (Fraction(-20, 1000), Fraction(-5, 1000))}
MARGEN_IC025_OTROS = Fraction(5, 100)
ALFA_IC = Fraction(1, 2)       # Norén 2013: alfa1 = alfa2 = 1/2
COLA_IC025 = Fraction(25, 1000)
PI_DECIMAL = "3.14159265358979323846264338327950288419716939937510582097494459"
# Testigo de los roles: «FARMACO RHO» como PS en 2 reportes y como SS y C en otros
# 2 con la misma reacción (a = 2; con todos los roles serían 4).
TESTIGO = ("RHO", 2)

# Ciclos de DEMO, OUTC, INDI, THER y RPSR (valores de FAERS o inventados).
EDADES = [("45", "YR"), ("4", "DEC"), ("18", "MON"), ("26", "WK"), ("73", "DY"),
          ("130", "YR"), ("13", "DEC"), ("40", ""), ("", ""), ("5", "HR"),
          ("30", "yr"), ("0", "YR"), ("120", "YR"), ("121", "YR"), ("-1", "YR"),
          ("50", " YR"), ("67", "YR"), ("3", "DEC")]
SEXOS = ["F", "M", "MALE", "FEMALE", "1", "2", "", " m ", "UNK", "f"]
PAISES = {
    "2025q2": ["US", " us ", "ES", " es ", "FR", "DE", "JP", "COUNTRY NOT SPECIFIED",
               "", "   ", "A1", "a1", "NA", "EU", "GB", "CA"],
    "2025q3": ["US", " us ", "FR", "DE", "JP", "COUNTRY NOT SPECIFIED", "", "   ",
               "A1", "a1", "NA", "EU", "GB", "CA"],
}
FECHAS_EVENTO = ["20250101", "20250214,20250215", "", "202503", "20241130"]
FECHAS_FDA = {"2025q2": ["20250402", "20250517", "20250623"],
              "2025q3": ["20250708", "20250819", "20250926"]}
TIPOS_REPORTE = ["EXP", "PER", "DIR"]
OCUPACIONES = ["MD", "CN", "HP", "PH", "LW"]
DESENLACES = ["DE", "LT", "HO", "DS", "CA", "RI", "OT", " ho ", "ot", ""]
FUENTES = ["FGN", "SDY", "LIT", "CSM", "HP", "UF", "CR", "HW", "DT", " lit ", ""]
INDICACIONES = ["INDICACION ALFA", "indicacion  alfa", "  Indicacion Beta  ",
                "INDICACION GAMMA", "", "   "]
# Duraciones de 10, negativa, 9132, 7300 y 7301 días, inicio parcial, vacía,
# 0 días y fin vacío.
TERAPIAS = [("20250101", "20250111"), ("20250301", "20250201"), ("20000101", "20250101"),
            ("20050101", "20241227"), ("20050101", "20241228"), ("2025", "20250110"),
            ("", ""), ("20250105", "20250105"), ("20250210", "")]

# --- 1.1: principio activo (LEEME, «Casos de principio activo») ----------------
# Un reporte por caso, con su reacción y sus filas de DRUG (rol, drugname, prod_ai).
# Ningún par fármaco-reacción pasa de a = 2 por nombre; por principio activo, la
# reacción «REACCION PA UNO» junta 5 casos de «principio uno» (para la 1.1, paso 7).
PRINCIPIO_LARGO = "PRINCIPIO UNO " + "A" * 190  # 204 caracteres: más que el tope de 200
CASOS_PA = [
    ("U1", "REACCION PA UNO", [("PS", "FARMACO MARCA UNO", ""), ("SS", "FARMACO ACOMPANANTE PA", "PRINCIPIO DOS")]),
    ("U2", "REACCION PA UNO", [("PS", "FARMACO MARCA UNO TABLET", "")]),
    ("U3", "REACCION PA UNO", [("PS", "FARMACO DESCONOCIDO UNO", " Principio  Uno ")]),
    ("U4", "REACCION PA UNO", [("PS", "FARMACO MARCA DOS", "PRINCIPIO UNO")]),
    ("U5", "REACCION PA UNO", [("PS", "FARMACO MARCA UNO", ""), ("PS", "FARMACO DESCONOCIDO CUATRO", "PRINCIPIO UNO")]),
    ("D1", "REACCION PA DOS", [("PS", "FARMACO MARCA DOS", "'PRINCIPIO DOS'")]),
    ("D2", "REACCION PA DOS", [("PS", "FARMACO MARCA COMBINADA", "")]),
    ("D3", "REACCION PA DOS", [("PS", "FARMACO DESCONOCIDO DOS", "principio dos\\PRINCIPIO UNO\\ \\Principio Uno")]),
    ("D4", "REACCION PA DOS", [("PS", "FARMACO DESCONOCIDO TRES", "PRINCIPIO UNO\\PRINCIPIO DESCONOCIDO")]),
    ("T1", "REACCION PA TRES", [("PS", "FARMACO MARCA AMBIGUA", "   ")]),
    ("T2", "REACCION PA TRES", [("PS", "FARMACO DESCONOCIDO CINCO", "PRINCIPIO MIXTO")]),
    ("T3", "REACCION PA TRES", [("PS", "FARMACO MARCA UNO", "PRINCIPIO MIXTO")]),
    ("T4", "REACCION PA TRES", [("PS", "FARMACO MARCA AMBIGUA", "PRINCIPIO UNO")]),
    ("T5", "REACCION PA TRES", [("PS", "FARMACO MARCA TRES", "")]),
    ("T6", "REACCION PA TRES", [("PS", "FARMACO DESCONOCIDO SEIS", "PRINCIPIO TRES")]),
    ("T7", "REACCION PA TRES", [("PS", "FARMACO MARCA DOS", PRINCIPIO_LARGO)]),
    ("C1", "REACCION PA CUATRO", [("PS", "FARMACO COLISION", "")]),
    ("C2", "REACCION PA CUATRO", [("PS", "FARMACO COLISION", "")]),
    ("C3", "REACCION PA CUATRO", [("PS", "FARMACO DESCONOCIDO SIETE", "PRINCIPIO CUATRO")]),
    ("C4", "REACCION PA CUATRO", [("PS", "FARMACO DESCONOCIDO OCHO", "PRINCIPIO CUATRO")]),
]

# 1.1, R5 revisada (dictamen final de la 1.1, 5a, condición C1): nombres con una cola que la
# regla 1.1 anterior quitaba entera y ahora se conserva en parte. Van como fármaco C de nueve
# reportes de relleno: no tocan N, ni PS, ni ninguna casilla. El nombre ya normalizado es el
# de calcular_esperado.py y calculo_independiente.py (dos oráculos, sin el código del pipeline).
NOMBRES_R5 = [
    "FARMACO R5 GEL, 0.1%",                  # «%» tras dígito: se conserva
    "FARMACO R5 0.05 %",                     # «%» tras dígito con un espacio en medio
    "FARMACO R5 [MESALAZINA]",               # cierre con su apertura
    "FARMACO R5 INJ. 50MG ^NK^",             # «^» de cierre con otro «^» antes
    "FARMACO R5 [MESALAZINA].",              # se conserva el cierre y se quita el punto
    "FARMACO R5 CIERRE]",                    # cierre sin apertura: se quita
    "FARMACO R5 SOLO%",                      # «%» sin dígito: se quita
    "FARMACO R5 TAB 5MG TAB)",               # «)» no se protege: se quita
    "FARMACO R5 BONDIL?",                    # signo cualquiera: se quita
]

# Diccionario sintético de equivalencias: (clave, campo, rxcui_pa, metodo). La clave es
# la ya normalizada (R8 para prod_ai, R2-R6 para drugname_norm); en disco solo va su
# huella. `metodo` dice qué paso de la cascada de construcción la resolvió (D3):
# «_norm», solo con la búsqueda normalizada de cadena; «nombre_sin_forma», tras quitar
# una palabra de forma (`tablet`); «ambiguo» (con rxcui_pa = 0), más de un principio
# activo. «principio dos\principio uno» es la combinación (MIN). La última fila es un
# señuelo: una clave de prod_ai igual al drugname_norm de U3, que solo empareja si la
# curación mezcla los dos campos.
DICCIONARIO = [
    ("principio uno", "prod_ai", "990001", "prod_ai"),
    ("principio dos", "prod_ai", "990002", "prod_ai"),
    ("principio dos\\principio uno", "prod_ai", "990012", "prod_ai"),
    ("principio tres", "prod_ai", "990003", "prod_ai_norm"),
    ("principio cuatro", "prod_ai", "990004", "prod_ai"),
    ("principio mixto", "prod_ai", "0", "ambiguo"),
    ("farmaco marca uno", "drugname_norm", "990001", "nombre"),
    ("farmaco marca dos", "drugname_norm", "990002", "nombre"),
    ("farmaco marca uno tablet", "drugname_norm", "990001", "nombre_sin_forma"),
    ("farmaco marca tres", "drugname_norm", "990003", "nombre_norm"),
    ("farmaco marca combinada", "drugname_norm", "990012", "nombre"),
    ("farmaco marca ambigua", "drugname_norm", "0", "ambiguo"),
    ("farmaco desconocido uno", "prod_ai", "990002", "prod_ai"),
]
# Nombres de los IN de cada principio activo. 990004 se llama como un drugname_norm
# sin principio activo de la muestra («farmaco colision», C1 y C2): la clave de una
# grafía sin emparejar no puede fundirse con un principio activo real (D2). 990003 se
# llama igual que 990001 («principio uno»): dos RxCUI con el mismo nombre, como
# «betamethasone» (1514 y 1007039) en RxNorm 07-Dec-2026, que en oro son dos unidades
# (revisión de método de la 1.1). Fundidas, «principio uno» con «REACCION PA TRES»
# juntaría T3 a T6 (a = 4) y entraría en la tabla.
UNIDADES = {"990001": ["principio uno"], "990002": ["principio dos"], "990003": ["principio uno"],
            "990004": ["farmaco colision"], "990012": ["principio uno", "principio dos"]}
VERSION_RXNORM = "sintetica"
FECHA_DICCIONARIO = "2026-12-17"
HUELLA_HEX = 16  # [rxnorm] huella_hex; tests/test_referencia.py lo compara con config.toml
DICCIONARIO_CARPETA = "rxnorm"


class Reporte:
    """Un reporte (una versión de un caso) con sus filas en cada tabla."""

    def __init__(self, caseid, caseversion, trimestre, farmacos, reacciones, pais=None, sexo=None,
                 todas=False, edad=None):
        self.caseid = caseid
        self.caseversion = caseversion
        self.trimestre = trimestre
        self.farmacos = list(farmacos)      # [(role_cod, drugname)] o [(role_cod, drugname, prod_ai)]
        self.reacciones = list(reacciones)  # [pt]
        self.pais = pais
        self.sexo = sexo
        self.todas = todas  # con filas en OUTC, INDI, THER y RPSR sí o sí
        self.edad = edad    # (age, age_cod) fijos; None: los del ciclo EDADES

    @property
    def primaryid(self):
        return f"{self.caseid}{self.caseversion}"


class Constructor:
    """Va creando reportes con caseid correlativos y trimestres alternos."""

    def __init__(self):
        self.reportes = []
        self.siguiente_caseid = 90000001
        self.unicas = 0

    def caseid(self):
        c = str(self.siguiente_caseid)
        self.siguiente_caseid += 1
        return c

    def reaccion_unica(self):
        self.unicas += 1
        return f"REACCION UNICA {self.unicas:04d}"

    def nuevo(self, farmacos, reacciones, trimestre=None, caseid=None, caseversion=1, **demo):
        if trimestre is None:
            trimestre = TRIMESTRES[len(self.reportes) % 2]
        r = Reporte(caseid or self.caseid(), caseversion, trimestre, farmacos, reacciones, **demo)
        self.reportes.append(r)
        return r


def construir():
    """Crea todos los reportes del diseño. Devuelve (reportes, huérfanas, eliminados).

    `eliminados` es {trimestre: [línea]} con el texto de cada línea de las listas de
    casos eliminados, sin su fin de línea.
    """
    k = Constructor()
    en_n = 0  # reportes que el diseño mete en N, para calcular el relleno

    # Combinaciones diseñadas: A reportes con el par y B con el fármaco y una
    # reacción única. ALFA tiene sus casos de curación aparte.
    for _, letra, a, b, *_ in COMBINACIONES:
        if letra == "ALFA":
            continue
        farmaco, reaccion = f"FARMACO {letra}", f"REACCION {letra}"
        for i in range(a):
            k.nuevo([("PS", farmaco)], [reaccion], edad=EDAD_FIJA.get((letra, i)))
        for _ in range(b):
            k.nuevo([("PS", farmaco)], [k.reaccion_unica()])
        en_n += a + b

    # ALFA (S1): A = 10 reportes con las variantes de nombre, rol y PT.
    ps = [("PS", "FARMACO ALFA")]
    k.nuevo(ps, ["REACCION ALFA"])
    k.nuevo([("PS", "FARMACO ALFA (50 MG).")], ["reaccion  alfa"])
    k.nuevo([("PS", "farmaco  alfa")], ["  Reaccion Alfa  "])
    k.nuevo([(" ps ", "  Farmaco Alfa  ")], ["REACCION ALFA"])
    k.nuevo([("PS", "FARMACO ALFA"), ("PS", "FARMACO ALFA;")], ["REACCION ALFA", "REACCION  ALFA"])
    k.nuevo([("PS", "FARMACO ALFA (COMPRIMIDOS) (10 MG)"), ("SS", "FARMACO ACOMPANANTE"),
             ("C", "FARMACO CONCOMITANTE")], ["REACCION ALFA"])
    # caseversion 9 en 2025q2 (otra reacción) y 10 en 2025q3: queda la 10.
    caso = k.caseid()
    k.nuevo(ps, [k.reaccion_unica()], "2025q2", caso, 9, pais="FR", sexo="F", todas=True)
    k.nuevo([("PS", "FARMACO ALFA,")], ["REACCION ALFA"], "2025q3", caso, 10, pais="DE", sexo="M")
    # v1 con otro PS en 2025q2 y v2 en 2025q3.
    caso = k.caseid()
    k.nuevo([("PS", "FARMACO ZETA")], ["REACCION ALFA"], "2025q2", caso, 1, pais="US", todas=True)
    k.nuevo(ps, ["REACCION ALFA"], "2025q3", caso, 2, pais="US")
    # ES v1 en 2025q2 y EU v2 en 2025q3.
    caso = k.caseid()
    k.nuevo(ps, ["REACCION ALFA"], "2025q2", caso, 1, pais="ES", todas=True)
    k.nuevo(ps, ["REACCION ALFA"], "2025q3", caso, 2, pais="EU")
    # 1.1: tabulador inicial; el recorte (solo el espacio) no lo quita, el colapso lo
    # pasa a un espacio y el recorte final de R6 lo quita.
    k.nuevo([("PS", "\tFarmaco Alfa")], ["REACCION ALFA"], "2025q3")
    # B = 4.
    for _ in range(4):
        k.nuevo(ps, [k.reaccion_unica()])
    # Hasta la 1.0, tres fármacos aparte (C de ALFA); con R6, R5 y R2 de la 1.1, A de ALFA.
    for nombre in ("FARMACO ALFA .", "FARMACO ALFA-", "FARMACO ALFA (50 MG"):
        k.nuevo([("PS", nombre)], ["REACCION ALFA"])
    en_n += 13 + 4  # A y B de ALFA; comprobar() los contrasta con COMBINACIONES

    # 1.0: empate de caseversion entre dos trimestres (mismo caseid, caseversion y
    # primaryid), con filas hijas en los dos. Gana el trimestre más reciente (2025q3).
    caso = k.caseid()
    k.nuevo([("PS", "FARMACO EMPATE")], ["REACCION EMPATE"], "2025q2", caso, 3, pais="FR", sexo="F",
            edad=("30", "YR"), todas=True)
    k.nuevo([("PS", "FARMACO EMPATE")], ["REACCION EMPATE"], "2025q3", caso, 3, pais="DE", sexo="M",
            edad=("31", "YR"), todas=True)
    en_n += 1

    # Testigo RHO: PS en 2 reportes (el SS y el C van en el relleno).
    letra_testigo, a_testigo = TESTIGO
    for _ in range(a_testigo):
        k.nuevo([("PS", f"FARMACO {letra_testigo}")], [f"REACCION {letra_testigo}"])
    en_n += a_testigo

    # 1.1: casos de principio activo, dentro de N (sustituyen a otros tantos de relleno).
    for _, reaccion, farmacos in CASOS_PA:
        k.nuevo(farmacos, [reaccion])
    en_n += len(CASOS_PA)

    # Fuera de N.
    for nombre in ("(50 MG)", ".", "(10 MG).", "   ", ""):
        k.nuevo([("PS", nombre)], ["REACCION SIGMA"])
    k.nuevo([("PS", "FARMACO TAU")], [])
    k.nuevo([("SS", "FARMACO UPSILON")], ["REACCION UPSILON"])
    k.nuevo([("PS", "FARMACO PHI")], ["", "   "])
    k.nuevo([], [])

    # Relleno: un fármaco y una reacción propios por reporte, hasta N.
    n_relleno = N_OBJETIVO - en_n
    relleno = [k.nuevo([("PS", f"FARMACO RELLENO {i:04d}")], [f"REACCION RELLENO {i:04d}"])
               for i in range(1, n_relleno + 1)]
    # Cada combinación toma su C del relleno, en tramos consecutivos y circulares.
    inicio = 0
    for _, letra, _, _, c, c_fijo, _, _ in COMBINACIONES:
        for j in range(c - c_fijo):
            relleno[(inicio + j) % n_relleno].reacciones.append(f"REACCION {letra}")
        inicio += c - c_fijo
    # Testigo: la misma reacción con FARMACO RHO como SS y como C.
    for j, rol in enumerate(("SS", "C")):
        r = relleno[(inicio + j) % n_relleno]
        r.farmacos.append((rol, f"FARMACO {letra_testigo}"))
        r.reacciones.append(f"REACCION {letra_testigo}")
    inicio += 2
    # Roles I y UNK en tres reportes más.
    for j, (rol, nombre) in enumerate((("I", "FARMACO CHI"), ("X", "FARMACO PSI"), ("", "FARMACO PSI"))):
        relleno[(inicio + j) % n_relleno].farmacos.append((rol, nombre))
    inicio += 3
    # 1.1, R5 revisada: un fármaco concomitante con cada cola de NOMBRES_R5 en nueve reportes más.
    for j, nombre in enumerate(NOMBRES_R5):
        relleno[(inicio + j) % n_relleno].farmacos.append(("C", nombre))

    # 1.0: casos que la FDA eliminó. Ninguno entra en N (sus pares rodean a ALFA, BETA y
    # GAMMA y moverían sus casillas si no se quitaran). Se crean al final para no mover
    # los caseid de lo anterior.
    e1 = k.caseid()   # dos versiones, v1 en 2025q2 y v2 en 2025q3; en la lista de 2025q3
    k.nuevo(ps, ["REACCION ALFA"], "2025q2", e1, 1, todas=True)
    k.nuevo(ps, ["REACCION ALFA"], "2025q3", e1, 2)
    e2 = "1234567"    # id de 7 cifras, en las dos listas
    k.nuevo([("PS", "FARMACO BETA")], [k.reaccion_unica()], "2025q2", e2, 1, todas=True)
    e3 = k.caseid()   # en la lista de 2025q3 con un tabulador al final
    k.nuevo([("PS", "FARMACO GAMMA")], ["REACCION BETA"], "2025q2", e3, 1)
    r = k.caseid()    # reaparecido: en la lista de 2025q2 y con DEMO solo en 2025q3
    k.nuevo(ps, ["REACCION ALFA"], "2025q3", r, 1)
    e4 = "98765432"   # eliminado sin DEMO en ningún trimestre
    eliminados = {
        # CRLF, primera línea de un espacio y una línea vacía
        "2025q2": [" ", e2, "", r],
        # LF, primera línea de espacios, una vacía y un id con tabulador
        "2025q3": ["   ", e1, e2, "", e3 + "\t", e4],
    }

    huerfano = "999999011"
    huerfanas = {
        "DRUG": [[huerfano, "99999901", "1", "PS", "FARMACO THETA"]],
        "REAC": [[huerfano, "99999901", "REACCION THETA"]],
        "OUTC": [[huerfano, "99999901", "DE"]],
        "INDI": [[huerfano, "99999901", "1", "INDICACION ALFA"]],
        "THER": [[huerfano, "99999901", "1", "20250101", "20250111"]],
        "RPSR": [[huerfano, "99999901", "FGN"]],
    }
    return k.reportes, huerfanas, eliminados


def _fila(tabla, valores):
    columnas = CABECERAS[tabla].split("$")
    valores = list(valores) + [""] * (len(columnas) - len(valores))
    assert len(valores) == len(columnas), tabla
    return "$".join(valores)


def generar():
    """Devuelve {ruta relativa: bytes} de los 14 ficheros de la muestra."""
    reportes, huerfanas, eliminados = construir()
    filas = {(q, t): [] for q in TRIMESTRES for t in TABLAS}
    por_trimestre = {q: 0 for q in TRIMESTRES}
    for r in reportes:
        q = r.trimestre
        j = por_trimestre[q]
        por_trimestre[q] += 1
        edad, unidad = r.edad if r.edad is not None else EDADES[j % len(EDADES)]
        pais = r.pais if r.pais is not None else PAISES[q][j % len(PAISES[q])]
        ocurrencia = PAISES[q][(j + 1) % len(PAISES[q])]
        sexo = r.sexo if r.sexo is not None else SEXOS[j % len(SEXOS)]
        fda = FECHAS_FDA[q][j % len(FECHAS_FDA[q])]
        filas[(q, "DEMO")].append(_fila("DEMO", [
            r.primaryid, r.caseid, str(r.caseversion), "I" if r.caseversion == 1 else "F",
            FECHAS_EVENTO[j % len(FECHAS_EVENTO)], "", fda, fda,
            TIPOS_REPORTE[j % len(TIPOS_REPORTE)], "", "", "", "", edad, unidad, "", sexo,
            "Y", "", "", fda, "", OCUPACIONES[j % len(OCUPACIONES)], pais, ocurrencia]))
        for s, (rol, nombre, *prod_ai) in enumerate(r.farmacos, start=1):
            filas[(q, "DRUG")].append(_fila("DRUG", [r.primaryid, r.caseid, str(s), rol, nombre,
                                                     prod_ai[0] if prod_ai else "", "1"]))
        for pt in r.reacciones:
            filas[(q, "REAC")].append(_fila("REAC", [r.primaryid, r.caseid, pt]))
        # Desenlace, fuente, indicación y terapia en una parte de los reportes y
        # en todas las versiones que la deduplicación quita.
        if j % 4 == 0 or r.todas:
            filas[(q, "OUTC")].append(_fila("OUTC", [r.primaryid, r.caseid, DESENLACES[(j // 4) % len(DESENLACES)]]))
        if j % 3 == 0 or r.todas:
            filas[(q, "RPSR")].append(_fila("RPSR", [r.primaryid, r.caseid, FUENTES[(j // 3) % len(FUENTES)]]))
        if (j % 5 == 0 or r.todas) and r.farmacos:
            filas[(q, "INDI")].append(_fila("INDI", [r.primaryid, r.caseid, "1",
                                                     INDICACIONES[(j // 5) % len(INDICACIONES)]]))
        if (j % 6 == 0 or r.todas) and r.farmacos:
            inicio, fin = TERAPIAS[(j // 6) % len(TERAPIAS)]
            filas[(q, "THER")].append(_fila("THER", [r.primaryid, r.caseid, "1", inicio, fin]))
    for tabla, lista in huerfanas.items():
        filas[("2025q3", tabla)].extend(_fila(tabla, v) for v in lista)

    ficheros = {}
    for (q, t), lineas in filas.items():
        sufijo = q[2:4] + "Q" + q[-1]
        fin = FIN_DE_LINEA[t]
        texto = fin.join([CABECERAS[t]] + lineas) + fin
        ficheros[f"faers_ascii_{q}/ASCII/{t}{sufijo}.txt"] = texto.encode("ascii")
    for q, lineas in eliminados.items():
        carpeta, nombre, fin = ELIMINADOS[q]
        ficheros[f"faers_ascii_{q}/{carpeta}/{nombre}"] = (fin.join(lineas) + fin).encode("ascii")
    for nombre, contenido in diccionario().items():
        ficheros[f"{DICCIONARIO_CARPETA}/{nombre}"] = contenido
    return ficheros


def huella(clave):
    """sha256 del UTF-8 de la clave, primeros HUELLA_HEX hexadecimales."""
    return hashlib.sha256(clave.encode("utf-8")).hexdigest()[:HUELLA_HEX]


def diccionario():
    """{nombre: bytes} del diccionario sintético, en el formato de data/diccionarios/rxnorm/.

    16 equivalencias_<h>.tsv (huella, campo, rxcui_pa, metodo; ordenadas por huella y
    campo; el fichero lo decide el primer carácter de la huella), unidades.tsv
    (rxcui_pa, unidad: los IN ordenados y unidos por « / ») y meta.json (claves
    ordenadas, sangría 2 y sha256 de cada fichero). tests/test_referencia.py comprueba
    que es byte a byte lo que escribe src/ingesta/fuentes/equivalencias.py.
    """
    def tsv(cabecera, filas):
        return ("\n".join(["\t".join(cabecera)] + ["\t".join(f) for f in filas]) + "\n").encode("utf-8")

    filas = sorted((huella(clave), campo, rxcui, metodo) for clave, campo, rxcui, metodo in DICCIONARIO)
    assert len({(h, c) for h, c, _, _ in filas}) == len(filas), "huella y campo repetidos"
    assert len({huella(c) for c, *_ in DICCIONARIO}) == len({c for c, *_ in DICCIONARIO}), "colisión de huella"
    contenidos = {f"equivalencias_{h}.tsv": tsv(("huella", "campo", "rxcui_pa", "metodo"),
                                                [f for f in filas if f[0][0] == h])
                  for h in "0123456789abcdef"}
    contenidos["unidades.tsv"] = tsv(("rxcui_pa", "unidad"),
                                     [(r, " / ".join(sorted(set(UNIDADES[r])))) for r in sorted(UNIDADES)])
    meta = {"version_rxnorm": VERSION_RXNORM, "fecha": FECHA_DICCIONARIO, "huella_hex": HUELLA_HEX,
            "sha256": {n: hashlib.sha256(d).hexdigest() for n, d in sorted(contenidos.items())}}
    contenidos["meta.json"] = (json.dumps(meta, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return contenidos


# --- Comprobación del diseño -------------------------------------------------

def umbrales_del_criterio(ruta=CRITERIO):
    """Umbrales de [senal] de la tabla criterio:valores de docs/criterio.md."""
    texto = Path(ruta).read_text(encoding="utf-8")
    tabla = texto.split("<!-- criterio:valores:inicio -->", 1)[1].split("<!-- criterio:valores:fin -->", 1)[0]
    valores = dict(re.findall(r"^\|\s*`senal\.([a-z_0-9]+)`\s*\|\s*`([^`]+)`", tabla, re.M))
    return {"prr_min": Fraction(valores["prr_min"]), "casos_min": int(valores["casos_min"]),
            "chi2_min": Fraction(valores["chi2_min"]), "ror_ic_inf_umbral": Fraction(valores["ror_ic_inf_umbral"])}


def leer(ficheros, tabla):
    """Filas de una tabla en los dos trimestres como dict, con '' como nulo (I2)."""
    filas = []
    for q in TRIMESTRES:
        sufijo = q[2:4] + "Q" + q[-1]
        texto = ficheros[f"faers_ascii_{q}/ASCII/{tabla}{sufijo}.txt"].decode("ascii")
        lineas = texto.split(FIN_DE_LINEA[tabla])
        assert lineas[0] == CABECERAS[tabla] and lineas[-1] == "", tabla
        columnas = lineas[0].split("$")
        for linea in lineas[1:-1]:
            valores = linea.split("$")
            assert len(valores) == len(columnas), (tabla, linea)
            fila = dict(zip(columnas, valores))
            fila["trimestre"] = q
            filas.append(fila)
    return filas


def leer_eliminados(ficheros):
    """Ids de las listas de eliminados: (válidos {caseid: [trimestre_lista]}, líneas descartadas).

    Dictamen de la 1.0, D4: se recortan espacios, tabuladores y \\r, se descartan las
    líneas que quedan vacías y se compara por cadena, sin rellenar con ceros.
    """
    validos, descartadas = {}, 0
    for q in TRIMESTRES:
        carpeta, nombre, _ = ELIMINADOS[q]
        texto = ficheros[f"faers_ascii_{q}/{carpeta}/{nombre}"].decode("ascii")
        for linea in texto.split("\n"):
            id_ = linea.strip(" \t\r")
            if not id_:
                descartadas += 1
            else:
                assert re.fullmatch(r"[0-9]{1,9}", id_), f"id de eliminado no válido: {id_!r}"
                validos.setdefault(id_, []).append(q)
    # El texto acaba en fin de línea: el último «trozo» vacío no es una línea.
    return validos, descartadas - len(TRIMESTRES)


def clave_de_desempate(fila):
    """Clave de la deduplicación (1.0, D7): caseversion, trimestre, primaryid y hash de la
    fila, todos descendentes (se toma el máximo). El hash es el sha256 de las columnas de
    DEMO en orden, unidas con `$`, más el trimestre; solo decide si dos filas coinciden
    en las tres claves anteriores, y la muestra no lo ejercita."""
    columnas = CABECERAS["DEMO"].split("$") + ["trimestre"]
    texto = "$".join(fila[c] for c in columnas)
    return (int(fila["caseversion"]), fila["trimestre"], int(fila["primaryid"]),
            hashlib.sha256(texto.encode("ascii")).hexdigest())


def _recortar(s):
    # trim de Spark: solo el espacio ASCII (la muestra no tiene otros).
    return s.strip(" ")


def drugname_norm(nombre):
    """R2 a R6 del LEEME (1.1), en el orden del dictamen previo de la 1.1 (D7)."""
    s = re.sub(r"\s*\(.*?\)", "", nombre)
    m = re.search(r"\s*\([^)]*$", s)        # el primer «(» sin «)» detrás
    if m and m.start() > 0:
        s = s[:m.start()]
    s = _recortar(s.lower())
    while s and not s[-1].isalnum():         # cola que no es letra ni número
        s = s[:-1]
    return _recortar(re.sub(r"\s+", " ", s))


def pt_norm(pt):
    """P1 del LEEME."""
    return _recortar(re.sub(r"\s+", " ", pt).lower())


def pares_segun_especificacion(ficheros, roles=("PS",)):
    """Pares (primaryid, drugname_norm, pt_norm) distintos según E1 (eliminados), D1, A1, R1-R7 y P1."""
    eliminados, _ = leer_eliminados(ficheros)
    ultima = {}
    for f in leer(ficheros, "DEMO"):
        if f["caseid"].strip(" ") in eliminados:  # 1.0: el caseid sale en todas sus versiones, antes de deduplicar
            continue
        clave = clave_de_desempate(f)
        previa = ultima.get(f["caseid"])
        if previa is None or clave > previa[0]:
            ultima[f["caseid"]] = (clave, f["primaryid"])
    validos = {pid for _, pid in ultima.values()}
    farmacos, reacciones = {}, {}
    for f in leer(ficheros, "DRUG"):
        rol = _recortar(f["role_cod"]).upper()
        rol = rol if rol in ("PS", "SS", "C", "I") else "UNK"
        nombre = drugname_norm(f["drugname"]) if f["drugname"] else ""
        if f["primaryid"] in validos and rol in roles and nombre:
            farmacos.setdefault(f["primaryid"], set()).add(nombre)
    for f in leer(ficheros, "REAC"):
        pt = pt_norm(f["pt"]) if f["pt"] else ""
        if f["primaryid"] in validos and pt:
            reacciones.setdefault(f["primaryid"], set()).add(pt)
    return {(pid, d, r) for pid in farmacos.keys() & reacciones.keys()
            for d in farmacos[pid] for r in reacciones[pid]}


def casillas(pares):
    """N y {(fármaco, reacción): (A, B, C)} reales, según «Tabla 2x2 y corrección»."""
    n = len({p for p, _, _ in pares})
    por_par, por_farmaco, por_reaccion = {}, {}, {}
    for p, d, r in pares:
        por_par.setdefault((d, r), set()).add(p)
        por_farmaco.setdefault(d, set()).add(p)
        por_reaccion.setdefault(r, set()).add(p)
    tabla = {}
    for (d, r), reps in por_par.items():
        a = len(reps)
        tabla[(d, r)] = (a, len(por_farmaco[d]) - a, len(por_reaccion[r]) - a)
    return n, tabla


def medidas(n, a_real, b_real, c_real):
    """PRR y chi2 en Fraction y límite inferior del IC95 del ROR en Decimal.

    Corrección de docs/criterio.md: +0,5 en a, b y c y d = N - a - b - c + 0,5
    con a, b y c ya corregidas (d real - 1, fallo conocido con destino 1.5, ADR 0107).
    """
    a, b, c = (Fraction(x) + CORRECCION for x in (a_real, b_real, c_real))
    d = n - a - b - c + CORRECCION
    prr = (a / (a + b)) / (c / (c + d))
    chi2 = n * (a * d - b * c) ** 2 / ((a + b) * (c + d) * (a + c) * (b + d))
    with localcontext() as ctx:
        ctx.prec = 50
        da, db, dc, dd = (Decimal(x.numerator) / Decimal(x.denominator) for x in (a, b, c, d))
        se = (1 / da + 1 / db + 1 / dc + 1 / dd).sqrt()
        ic_inf = ((da * dd / (db * dc)).ln() - Z_IC95 * se).exp()
    return prr, chi2, ic_inf


def _erf_sqrt(x):
    """erf(sqrt(x)) en Decimal, con la serie de Maclaurin (x pequeño: la forma de las `a` de la muestra)."""
    pi = Decimal(PI_DECIMAL)
    z = x.sqrt()
    total, termino, n = Decimal(0), z, 0
    while abs(termino) > Decimal(10) ** -90:
        total += termino / (2 * n + 1)
        n += 1
        termino = -termino * x / n
    return 2 * total / pi.sqrt()


def _gamma_inferior_regularizada(a, x):
    """P(a + 1/2, x) con a entero, por la forma cerrada con erf: erf(sqrt(x)) menos la suma de
    e^-x x^(k+1/2) / Gamma(k + 3/2) para k de 0 a a - 1 (oráculo de la 1.4, dictamen previo §4)."""
    pi = Decimal(PI_DECIMAL)
    gamma = pi.sqrt() / 2                      # Gamma(3/2)
    resta = Decimal(0)
    for k in range(a):
        resta += (-x).exp() * x.sqrt() * x ** k / gamma
        gamma *= Decimal(2 * k + 3) / 2          # Gamma(k + 5/2) = Gamma(k + 3/2) (k + 3/2)
    return _erf_sqrt(x) - resta


def delta_exacta(a):
    """δ(a) = log2(a + 1/2) - log2 G^-1(0,025; a + 1/2, 1), en Decimal a 50 cifras y por bisección."""
    with localcontext() as ctx:
        ctx.prec = 100
        objetivo = Decimal(COLA_IC025.numerator) / Decimal(COLA_IC025.denominator)
        bajo, alto = Decimal("1e-12"), Decimal(a) + 60 + 10 * Decimal(a + 1).sqrt()
        for _ in range(400):
            medio = (bajo + alto) / 2
            if _gamma_inferior_regularizada(a, medio) < objetivo:
                bajo = medio
            else:
                alto = medio
        cuantil = (bajo + alto) / 2
        return ((Decimal(a) + Decimal("0.5")) / cuantil).ln() / Decimal(2).ln()


def ic025_exacto(n, a_real, b_real, c_real):
    """(IC, IC025) del BCPNN de Norén 2013 con alfa = 1/2: O = a y E = (a + b)(a + c) / N con las
    casillas reales, sin corregir; IC025 = IC - δ(a). Decimal a 50 cifras."""
    with localcontext() as ctx:
        ctx.prec = 60
        medio = Decimal("0.5")
        e = Decimal((a_real + b_real) * (a_real + c_real)) / Decimal(n)
        ic = ((Decimal(a_real) + medio) / (e + medio)).ln() / Decimal(2).ln()
        return ic, ic - delta_exacta(a_real)


def comprobar(ficheros):
    """Comprueba el diseño sobre los ficheros generados; devuelve el resumen.

    Lanza AssertionError con el motivo si algo no se cumple.
    """
    u = umbrales_del_criterio()
    for ruta, contenido in ficheros.items():
        assert len(contenido) <= TAMANO_MAX, f"{ruta} pasa de 1024 KB"
    claves = [(f["caseid"], f["caseversion"]) for f in leer(ficheros, "DEMO")]
    repetidas = sorted({c for c in claves if claves.count(c) > 1})
    assert len(repetidas) == 1 and claves.count(repetidas[0]) == 2, \
        f"solo se declara un empate de (caseid, caseversion) entre dos trimestres: {repetidas}"
    trimestres = {f["trimestre"] for f in leer(ficheros, "DEMO") if (f["caseid"], f["caseversion"]) == repetidas[0]}
    assert trimestres == set(TRIMESTRES), "el empate tiene que estar en los dos trimestres"

    n, tabla = casillas(pares_segun_especificacion(ficheros))
    assert n == N_OBJETIVO, f"N = {n}, no {N_OBJETIVO}"
    disenadas = {(f"farmaco {l.lower()}", f"reaccion {l.lower()}"): (cod, a, b, c, par)
                 for cod, l, a, b, c, _, par, _ in COMBINACIONES}
    evaluadas = {k for k, v in tabla.items() if v[0] >= u["casos_min"]}
    esperadas = {k for k, v in disenadas.items() if v[1] >= u["casos_min"]}
    assert evaluadas == esperadas, f"combinaciones con a >= {u['casos_min']} no diseñadas: {sorted(evaluadas ^ esperadas)}"

    letra, a_testigo = TESTIGO
    testigo = (f"farmaco {letra.lower()}", f"reaccion {letra.lower()}")
    assert tabla[testigo][0] == a_testigo < u["casos_min"], "testigo de roles"
    _, con_todos = casillas(pares_segun_especificacion(ficheros, roles=("PS", "SS", "C", "I", "UNK")))
    assert con_todos[testigo][0] >= u["casos_min"], "el testigo no cruza a >= casos_min con todos los roles"

    umbral = {"prr": u["prr_min"], "chi2": u["chi2_min"], "ic": u["ror_ic_inf_umbral"]}
    resumen = []
    for clave, (cod, a, b, c, par) in disenadas.items():
        assert tabla[clave] == (a, b, c), f"{cod}: casillas {tabla[clave]}, no {(a, b, c)}"
        prr, chi2, ic = medidas(n, a, b, c)
        distancias = {"prr": (prr - umbral["prr"]) / umbral["prr"],
                      "chi2": (chi2 - umbral["chi2"]) / umbral["chi2"],
                      "ic": Fraction(ic - Decimal(umbral["ic"].numerator) / umbral["ic"].denominator)
                      / umbral["ic"]}
        for nombre, dist in distancias.items():
            if nombre == par:
                assert DISTANCIA_MIN <= abs(dist) <= DISTANCIA_MAX, f"{cod}: {nombre} a {float(dist):.3g}"
                assert abs(dist) < RESOLUCION, f"{cod}: {nombre} no cabe en la resolución"
            else:
                assert abs(dist) >= MARGEN_OTROS, f"{cod}: {nombre} a {float(dist):.3g} del umbral"
        es_senal = prr >= u["prr_min"] and a >= u["casos_min"] and chi2 >= u["chi2_min"]
        ror_sig = ic > Decimal(umbral["ic"].numerator) / umbral["ic"].denominator
        ic_bcpnn, ic025 = ic025_exacto(n, a, b, c) if a >= u["casos_min"] else (None, None)
        if cod in BANDA_IC025:
            inferior, superior = BANDA_IC025[cod]
            assert Fraction(ic025) >= inferior and Fraction(ic025) <= superior, f"{cod}: IC025 = {float(ic025):.6f}"
        elif ic025 is not None:
            assert abs(Fraction(ic025)) >= MARGEN_IC025_OTROS, f"{cod}: IC025 = {float(ic025):.4f}, demasiado cerca de 0"
        obtenido = (a >= u["casos_min"], es_senal, ror_sig)
        assert obtenido == RESULTADO_DISENADO[cod], f"{cod}: da {obtenido}, no {RESULTADO_DISENADO[cod]}"
        resumen.append({"codigo": cod, "farmaco": clave[0], "reaccion": clave[1], "a": a, "b": b, "c": c,
                        "d": n - a - b - c, "prr": prr, "chi2": chi2, "ic_inf": ic, "distancias": distancias,
                        "par": par, "es_senal": es_senal, "ror_significativo": ror_sig,
                        "ic": ic_bcpnn, "ic025": ic025})
    # Dentro de cada par, el umbral del par cambia de lado y nada más.
    for par in ("prr", "chi2", "ic"):
        m = [r for r in resumen if r["par"] == par]
        assert len(m) == 2 and (m[0]["distancias"][par] > 0) != (m[1]["distancias"][par] > 0), par
        decide = "ror_significativo" if par == "ic" else "es_senal"
        otro = "es_senal" if par == "ic" else "ror_significativo"
        assert m[0][decide] != m[1][decide] and m[0][otro] == m[1][otro], par
    # 1.4: el par I0± comparte A, B, es_senal y ror_significativo; cambia C en una unidad y el
    # IC025 cambia de lado de cero, con el mismo δ(a).
    mas, menos = (next(r for r in resumen if r["codigo"] == c) for c in ("I0+", "I0-"))
    assert (mas["a"], mas["b"]) == (menos["a"], menos["b"]) and menos["c"] == mas["c"] + 1
    assert mas["ic025"] > 0 > menos["ic025"] and mas["es_senal"] == menos["es_senal"]
    assert mas["ror_significativo"] == menos["ror_significativo"]
    # S2 y S7 son señal por PRR y chi2: solo decide a.
    for r in resumen:
        if r["codigo"] in ("S2", "S7"):
            assert r["distancias"]["prr"] > 0 and r["distancias"]["chi2"] > 0, r["codigo"]
    return {"n": n, "combinaciones": resumen}


def tablas_markdown(resumen):
    """Tablas de diseño y de resolución para el LEEME."""
    def si(x):
        return "sí" if x else "no"
    descripcion = {cod: texto for cod, _, _, _, _, _, _, texto in COMBINACIONES}
    lineas = ["| Caso | Fármaco / reacción | Qué aísla | A | B | C | D | `es_senal` | `ror_significativo` |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in resumen["combinaciones"]:
        en_tabla = r["a"] >= 3
        lineas.append(f"| {r['codigo']} | {r['farmaco'].split()[1].upper()} | {descripcion[r['codigo']]} | "
                      f"{r['a']} | {r['b']} | {r['c']} | {r['d']} | "
                      f"{si(r['es_senal']) if en_tabla else '— (fuera)'} | "
                      f"{si(r['ror_significativo']) if en_tabla else '— (fuera)'} |")
    res = ["| Umbral | Par | Valor exacto | Distancia relativa |", "| --- | --- | --- | --- |"]
    nombres = {"prr": "PRR ≥ 2", "chi2": "χ² ≥ 4", "ic": "IC inf > 1"}
    for par in ("prr", "chi2", "ic"):
        for r in resumen["combinaciones"]:
            if r["par"] == par:
                valor = {"prr": r["prr"], "chi2": r["chi2"], "ic": r["ic_inf"]}[par]
                res.append(f"| {nombres[par]} | {r['codigo']} ({r['farmaco'].split()[1].upper()}) | "
                           f"{float(valor):.9f} | {float(r['distancias'][par]):+.4%} |")
    return "\n".join(lineas), "\n".join(res)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Genera la muestra sintética de la prueba de referencia.")
    parser.add_argument("--tablas", action="store_true", help="imprime las tablas del LEEME y no escribe")
    args = parser.parse_args(argv)
    ficheros = generar()
    resumen = comprobar(ficheros)
    if args.tablas:
        diseno, resolucion = tablas_markdown(resumen)
        print(diseno + "\n\n" + resolucion)
        return 0
    for ruta, contenido in ficheros.items():
        destino = DESTINO / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(contenido)
    total = sum(len(c) for c in ficheros.values())
    print(f"Muestra escrita en {DESTINO.relative_to(RAIZ)}: {len(ficheros)} ficheros, "
          f"{total:,} bytes, N = {resumen['n']}, {len(resumen['combinaciones'])} combinaciones diseñadas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
