"""
duplicados_reglas.py

Reglas de los candidatos a duplicado entre remitentes distintos (tarea 1.7):
normalizaciones, reglas estricta (S1) y relajada (S2), bloques, cruce, control
de azar, casi-candidatos y muestra. Los valores salen de [curacion.duplicados],
preregistrados en docs/ciencia/2026-12-29_1.7-dictamen-previo.md (§ citados
aquí), y de [curacion.duplicados_tecnico].

Importarlo no hace nada: no abre sesión de Spark ni lee datos. Las expresiones
se construyen al llamar a cada función.

Son candidatos, no duplicados, hasta que haya etiquetas. Una señal no es una
prueba de causalidad y una tasa de notificación no es una incidencia.

Cruce en dos pasadas. Cada pasada une la tabla larga (una fila por caso y clave
de bloque) consigo misma:

- Pasada 1, misma fecha: clave del dictamen (rxcui_pa, pt_norm, zona y fecha).
- Pasada 2, de 1 a 7 días: la fecha ya es un fallo, así que se exigen sexo igual
  no nulo y edad estricta, y el sexo va en la clave.

Bloques (§3): el tope se cuenta sobre la clave literal (en la ventana, casos a
±7 días) antes de cruzar y solo después se parte por sexo y tramo de edad. Las
dos exclusiones (filas sin sexo o sin edad de un bloque partido, y sub-bloques
que aún superan el tope) son filtros de filas; partir por sexo y edad no pierde
ningún otro par, porque las reglas ya rechazan M frente a F y las edades fuera de
tolerancia.

Las dos pasadas cuentan la diferencia de fecha respecto a un desfase («centro»):
0 para lo observado y 182 o 357 días para el control de azar (§4), con las mismas
exclusiones.
"""

import hashlib
import operator
import re
from functools import reduce
from pathlib import Path

from pyspark.sql import Window
from pyspark.sql import functions as F

from src import config

ESTRICTA = "S1"
RELAJADA = "S2"
CASI = "casi"
ZONA_EEE = "EEE"
# init_fda_dt nula: va al final del orden (es mayor que cualquier día).
ORDEN_SIN_FECHA = 2147483647
ANIO_SIN_FECHA = "nula"

COLUMNAS_PARES = ("caseid", "primaryid", "caseid_precedente", "primaryid_precedente", "regla",
                  "dif_fecha_dias", "jaccard_farmacos", "jaccard_reacciones", "marca_eu_eu")
COLUMNAS_SOBRANTES = ("caseid", "primaryid", "caseid_precedente", "primaryid_precedente", "estrato")
COLUMNAS_MUESTRA = ("ficha", "estrato", "caseid", "primaryid", "caseid_precedente",
                    "primaryid_precedente")

# Ficheros de la revisión a mano, con los nombres de src/analisis/duplicados_revision.py.
FICHAS_HTML = "fichas.html"
ETIQUETAS_TSV = "etiquetas.tsv"
COPIA_ETIQUETAS = "docs/ciencia/2026-12-29_1.7-anexo-etiquetas.tsv"

# Casos afectados por los bloques (anexo A2): partir_ventana no cuenta para el tope
# porque de 1 a 7 días un nulo sería el segundo fallo y no se pierde ningún par.
GRUPOS_AFECTADOS = ("partir_dia", "partir_ventana", "excluir_dia", "excluir_ventana")
GRUPOS_TOPE = ("partir_dia", "excluir_dia", "excluir_ventana")


def comprobar_supuestos():
    """Las dos pasadas suponen que la estricta no admite fallos, que la relajada
    admite uno y que cualquier diferencia de fecha es un fallo."""
    if (config.CURACION_DUPLICADOS_FECHA_DIF_MAX_DIAS != 0
            or config.CURACION_DUPLICADOS_FALLOS_MAX != 0
            or config.CURACION_DUPLICADOS_FALLOS_MAX_RELAJADA != 1):
        raise ValueError("duplicados: el cruce en dos pasadas supone fecha_dif_max_dias = 0, "
                         "fallos_max = 0 y fallos_max_relajada = 1")


# ── Normalizaciones (§3) ──────────────────────────────────────────────────────

def pais_valido(c):
    """Código en mayúsculas, o nulo si está vacío o es «no especificado»."""
    v = F.upper(F.trim(c))
    return F.when((v != "") & ~v.isin(*config.CURACION_DUPLICADOS_PAISES_NULOS), v)


def pais_norm(ocurrencia, notificador):
    """occr_country y, si falta, reporter_country."""
    return F.coalesce(pais_valido(ocurrencia), pais_valido(notificador))


def paises_ue():
    """El agregado europeo y los códigos del EEE, que comparten zona de bloque."""
    return [config.CURACION_DUPLICADOS_PAIS_AGREGADO_UE, *config.CURACION_DUPLICADOS_PAISES_EEE]


def zona(pais):
    return F.when(pais.isin(*paises_ue()), ZONA_EEE).otherwise(pais)


def pais_compatible(a, b):
    """Mismo código, o el agregado europeo con uno del EEE."""
    ue = config.CURACION_DUPLICADOS_PAIS_AGREGADO_UE
    eee = config.CURACION_DUPLICADOS_PAISES_EEE
    return (a == b) | ((a == ue) & b.isin(*eee)) | ((b == ue) & a.isin(*eee))


def remitente_norm(c):
    """Remitente normalizado, o nulo.

    Mayúsculas; & y + pasan a AND; fuera la puntuación; fuera, como palabras
    sueltas, las de la lista y el AND final. Si queda vacío, el nombre sin quitar
    palabras. Precisión de «fuera la puntuación» (fijada antes de ver datos): el
    punto tras una letra suelta y los apóstrofos se quitan sin dejar hueco
    («S.A.» es SA) y el resto de signos separa palabras («CO.,LTD» son CO y LTD).
    """
    v = F.upper(c)
    for signo in config.CURACION_DUPLICADOS_REMITENTE_SIGNOS_AND:
        v = F.regexp_replace(v, re.escape(signo), " AND ")
    v = F.regexp_replace(v, r"(?<![\p{L}\p{N}])(\p{L})\.", "$1")
    v = F.regexp_replace(v, "['’`]", "")
    completo = F.trim(F.regexp_replace(v, r"[^\p{L}\p{N}]+", " "))
    sueltas = F.filter(F.split(completo, " "),
                       lambda p: ~p.isin(*config.CURACION_DUPLICADOS_REMITENTE_PALABRAS))
    sin = F.regexp_replace(F.array_join(sueltas, " "), r"(^| )AND( AND)*$", "")
    nulo = (completo == "") | completo.isin(*config.CURACION_DUPLICADOS_REMITENTES_NULOS)
    return F.when(~nulo, F.when(sin == "", completo).otherwise(sin))


def edad_meses(age_years, age_cod):
    """round(age_years · 12); nula si la unidad es una década (DEC)."""
    es_decada = F.coalesce(
        F.upper(F.trim(age_cod)).isin(*config.CURACION_DUPLICADOS_EDAD_COD_NULOS), F.lit(False))
    return F.when(~es_decada, F.round(age_years * 12).cast("int"))


def casos_normalizados(demo):
    """Un caso por fila de demo_curado con los campos que comparan las reglas."""
    inicio = F.expr("try_to_date(init_fda_dt, 'yyyyMMdd')")
    epoca = F.lit("1970-01-01").cast("date")
    return demo.select(
        F.col("caseid").cast("long").alias("caso"),
        "caseid",
        "primaryid",
        F.xxhash64(remitente_norm(F.col("mfr_sndr"))).alias("rem_hash"),
        remitente_norm(F.col("mfr_sndr")).isNotNull().alias("con_rem"),
        pais_norm(F.col("occr_country"), F.col("reporter_country")).alias("pais"),
        F.datediff(F.col("event_dt_parsed"), epoca).alias("dia"),
        F.col("sex").alias("sexo"),
        edad_meses(F.col("age_years"), F.col("age_cod")).alias("meses"),
        F.coalesce(F.datediff(inicio, epoca), F.lit(ORDEN_SIN_FECHA)).alias("orden_fecha"),
        F.coalesce(F.year(inicio).cast("string"), F.lit(ANIO_SIN_FECHA)).alias("anio_init"),
        (F.trim(F.coalesce(F.col("lit_ref"), F.lit(""))) != "").alias("con_lit_ref"),
    ).withColumn("rem", F.when(F.col("con_rem"), F.col("rem_hash"))).drop("rem_hash", "con_rem")


def conjuntos(hijas, columna, nombre):
    """Conjunto sin repetidos de hashes de 64 bits de «columna» por primaryid."""
    return hijas.where(F.col(columna).isNotNull() & (F.col(columna) != "")) \
        .select("primaryid", F.xxhash64(F.col(columna)).alias("v")) \
        .groupBy("primaryid").agg(F.array_sort(F.collect_set("v")).alias(nombre))


def evaluables(casos, farmacos, reacciones):
    """E (§2): fecha completa, país, remitente, ≥ 1 fármaco, ≥ 1 reacción y edad o sexo."""
    return casos.where(
        F.col("dia").isNotNull() & F.col("pais").isNotNull() & F.col("rem").isNotNull()
        & (F.col("meses").isNotNull() | F.col("sexo").isNotNull())
    ).join(farmacos, "primaryid").join(reacciones, "primaryid")


def tabla_larga(casos_e):
    """Una fila por caso y clave de bloque (rxcui_pa, pt_norm y zona, en 64 bits)."""
    return casos_e.select("caso", "dia", "rem", "pais", "sexo", "meses",
                          F.explode("farmacos").alias("f"), "reacciones") \
        .select("caso", "dia", "rem", "pais", "sexo", "meses", "f",
                F.explode("reacciones").alias("r")) \
        .select("caso", F.xxhash64("f", "r", zona(F.col("pais"))).alias("clave"),
                "dia", "rem", "pais", "sexo", "meses")


# ── Reglas (§3) ───────────────────────────────────────────────────────────────

def edad_dentro(a, b, maximo, maximo_menores):
    """Las dos edades informadas y su diferencia dentro de la tolerancia, que es
    la de menores si los dos tienen menos de edad_menores_meses."""
    menores = ((a < config.CURACION_DUPLICADOS_EDAD_MENORES_MESES)
               & (b < config.CURACION_DUPLICADOS_EDAD_MENORES_MESES))
    tope = F.when(menores, F.lit(maximo_menores)).otherwise(F.lit(maximo))
    return F.coalesce(F.abs(a - b) <= tope, F.lit(False))


def edad_estricta(a, b):
    return edad_dentro(a, b, config.CURACION_DUPLICADOS_EDAD_DIF_MAX_MESES,
                       config.CURACION_DUPLICADOS_EDAD_DIF_MAX_MESES_MENORES)


def sexo_igual(a, b):
    return F.coalesce(a == b, F.lit(False))


def demografia(dif, meses_a, meses_b, sexo_a, sexo_b):
    """(estricta, relajada) en fecha, edad y sexo. «dif» es la diferencia en días."""
    fecha_ok = dif <= config.CURACION_DUPLICADOS_FECHA_DIF_MAX_DIAS
    edad_ok = edad_estricta(meses_a, meses_b)
    sexo_ok = sexo_igual(sexo_a, sexo_b)
    edad_admisible = meses_a.isNull() | meses_b.isNull() | edad_dentro(
        meses_a, meses_b, config.CURACION_DUPLICADOS_EDAD_DIF_MAX_MESES_RELAJADA,
        config.CURACION_DUPLICADOS_EDAD_DIF_MAX_MESES_MENORES_RELAJADA)
    sexo_admisible = sexo_a.isNull() | sexo_b.isNull() | sexo_ok
    admisible = ((dif <= config.CURACION_DUPLICADOS_FECHA_DIF_MAX_DIAS_RELAJADA)
                 & edad_admisible & sexo_admisible)
    fallos = sum((F.when(ok, 0).otherwise(1) for ok in (fecha_ok, edad_ok, sexo_ok)), F.lit(0))
    return (admisible & (fallos <= config.CURACION_DUPLICADOS_FALLOS_MAX),
            admisible & (fallos <= config.CURACION_DUPLICADOS_FALLOS_MAX_RELAJADA))


def solapamiento(x):
    """Añade comunes, Jaccard y tamaño del menor de fármacos y reacciones."""
    for nombre, corto in (("farmacos", "f"), ("reacciones", "r")):
        a, b = F.col(f"{nombre}_a"), F.col(f"{nombre}_b")
        x = x.withColumn(f"com_{corto}", F.size(F.array_intersect(a, b))) \
            .withColumn(f"menor_{corto}", F.least(F.size(a), F.size(b))) \
            .withColumn(f"jaccard_{nombre}",
                        F.col(f"com_{corto}") / (F.size(a) + F.size(b) - F.col(f"com_{corto}")))
    return x


def conjuntos_estrictos():
    return ((F.col("jaccard_farmacos") >= config.CURACION_DUPLICADOS_JACCARD_FARMACOS_MIN)
            & (F.col("jaccard_reacciones") >= config.CURACION_DUPLICADOS_JACCARD_REACCIONES_MIN))


def conjuntos_relajados():
    return ((F.col("com_f") / F.col("menor_f")
             >= config.CURACION_DUPLICADOS_SOLAPE_FARMACOS_MIN_RELAJADA)
            & (F.col("com_r") >= config.CURACION_DUPLICADOS_REACCIONES_COMUNES_MIN_RELAJADA))


# ── Bloques (§3) ──────────────────────────────────────────────────────────────

def _tramo(meses):
    return F.floor(meses / config.CURACION_DUPLICADOS_TECNICO_TRAMO_EDAD_MESES)


def bloques_grandes(larga):
    """(clave, dia) que superan el tope el mismo día (partido_dia) o en la ventana
    de ± 7 días (partido_ventana), contados sobre la clave literal."""
    tope = config.CURACION_DUPLICADOS_BLOQUE_MAX_CASOS
    dias = config.CURACION_DUPLICADOS_FECHA_DIF_MAX_DIAS_RELAJADA
    ventana = Window.partitionBy("clave").orderBy("dia").rangeBetween(-dias, dias)
    return larga.groupBy("clave", "dia").agg(F.count("*").alias("n")) \
        .withColumn("n_ventana", F.sum("n").over(ventana)) \
        .where((F.col("n") > tope) | (F.col("n_ventana") > tope)) \
        .select("clave", "dia", (F.col("n") > tope).alias("partido_dia"),
                (F.col("n_ventana") > tope).alias("partido_ventana"))


def subbloques_excluidos(larga, grandes):
    """(clave, dia, sexo, tramo) de los bloques partidos que aún superan el tope."""
    tope = config.CURACION_DUPLICADOS_BLOQUE_MAX_CASOS
    dias = config.CURACION_DUPLICADOS_FECHA_DIF_MAX_DIAS_RELAJADA
    ventana = Window.partitionBy("clave", "sexo", "tramo").orderBy("dia").rangeBetween(-dias, dias)
    sub = larga.join(grandes.select("clave").distinct(), "clave", "left_semi") \
        .where(F.col("sexo").isNotNull() & F.col("meses").isNotNull()) \
        .groupBy("clave", "sexo", _tramo(F.col("meses")).alias("tramo"), "dia") \
        .agg(F.count("*").alias("n")) \
        .withColumn("n_ventana", F.sum("n").over(ventana))
    return sub.join(grandes, ["clave", "dia"]) \
        .select("clave", "dia", "sexo", "tramo",
                (F.col("partido_dia") & (F.col("n") > tope)).alias("excluido_dia"),
                (F.col("partido_ventana") & (F.col("n_ventana") > tope)).alias("excluido_ventana")) \
        .where(F.col("excluido_dia") | F.col("excluido_ventana"))


def marcar_bloques(larga, grandes, excluidos):
    """La tabla larga con el estado de su bloque en cada fila."""
    marcas = ["partido_dia", "partido_ventana", "excluido_dia", "excluido_ventana"]
    return larga.withColumn("tramo", _tramo(F.col("meses"))) \
        .join(grandes, ["clave", "dia"], "left") \
        .join(excluidos, ["clave", "dia", "sexo", "tramo"], "left") \
        .fillna(False, subset=marcas) \
        .select("caso", "clave", "dia", "rem", "pais", "sexo", "meses", *marcas)


def afectados(marcada):
    """Casos distintos afectados por los bloques (anexo A2 del dictamen): los cuatro
    grupos (sin sexo o sin edad en un bloque partido, y en un sub-bloque excluido,
    el mismo día o en la ventana), «partir» y «excluir» (día o ventana), la unión
    de los cuatro y la unión que decide el tope."""
    sin_dato = F.col("sexo").isNull() | F.col("meses").isNull()
    filtros = {"partir_dia": F.col("partido_dia") & sin_dato,
               "partir_ventana": F.col("partido_ventana") & sin_dato,
               "excluir_dia": F.col("excluido_dia"),
               "excluir_ventana": F.col("excluido_ventana")}
    por_caso = marcada.where(reduce(operator.or_, filtros.values())).groupBy("caso") \
        .agg(*[F.max(filtros[g]).alias(g) for g in GRUPOS_AFECTADOS])
    uniones = {**{g: (g,) for g in GRUPOS_AFECTADOS},
               "partir": ("partir_dia", "partir_ventana"),
               "excluir": ("excluir_dia", "excluir_ventana"),
               "union_cuatro": GRUPOS_AFECTADOS,
               "union_tope": GRUPOS_TOPE}
    fila = por_caso.agg(*[
        F.count(F.when(reduce(operator.or_, (F.col(g) for g in grupos)), 1)).alias(nombre)
        for nombre, grupos in uniones.items()]).first()
    return fila.asDict()


# ── Cruce ─────────────────────────────────────────────────────────────────────

def _lado(df, sufijo):
    return df.select([F.col(c).alias(f"{c}_{sufijo}") for c in df.columns])


def _con_tramos(df, tolerancia):
    """Una fila por tramo de edad en el que puede estar la pareja de cada una."""
    ancho = config.CURACION_DUPLICADOS_TECNICO_TRAMO_EDAD_MESES
    return df.withColumn("tramo", F.explode(F.sequence(
        F.floor((F.col("meses") - tolerancia) / ancho),
        F.floor((F.col("meses") + tolerancia) / ancho))))


def _unir(a, b, claves, condicion):
    """Pares (caso_a, caso_b) que cumplen las claves y la condición."""
    iguales = [F.col(f"{c}_a") == F.col(f"{c}_b") for c in claves]
    comun = [F.col("rem_a") != F.col("rem_b"), pais_compatible(F.col("pais_a"), F.col("pais_b"))]
    return _lado(a, "a").join(_lado(b, "b"), on=iguales + comun + [condicion]) \
        .select("caso_a", "caso_b")


def pasada_misma_fecha(marcada, centro=0):
    """Pares con dia_b = dia_a + centro. Con centro 0, cada par una vez (caso_a < caso_b)."""
    informado = F.col("sexo").isNotNull() & F.col("meses").isNotNull()
    filas = marcada.where(~F.col("excluido_dia") & (~F.col("partido_dia") | informado)) \
        .select("caso", "clave", "dia", "rem", "pais", "sexo", "meses", "partido_dia")
    a = filas.withColumn("destino", F.col("dia") + centro)
    b = filas.withColumn("destino", F.col("dia"))
    _, relajada = demografia(F.lit(0), F.col("meses_a"), F.col("meses_b"),
                             F.col("sexo_a"), F.col("sexo_b"))
    condicion = relajada
    if centro == 0:
        condicion = condicion & (F.col("caso_a") < F.col("caso_b"))
    claves = ["clave", "destino"]
    partido, entero = F.col("partido_dia"), ~F.col("partido_dia")
    pares = _unir(a.where(entero), b.where(entero), claves, condicion)
    # Bloques partidos: por sexo y tramo de edad, con los vecinos.
    tolerancia = config.CURACION_DUPLICADOS_EDAD_DIF_MAX_MESES_RELAJADA
    ancho = config.CURACION_DUPLICADOS_TECNICO_TRAMO_EDAD_MESES
    a_tramo = a.where(informado).withColumn("tramo", F.floor(F.col("meses") / ancho))
    b_tramos = _con_tramos(b.where(informado), tolerancia)
    claves_partidas = claves + ["sexo", "tramo"]
    pares = pares.union(_unir(a_tramo.where(partido), b_tramos, claves_partidas, condicion))
    # Con desfase, los dos lados son de días distintos y pueden tener distinto estado.
    if centro != 0:
        pares = pares.union(_unir(a_tramo.where(entero), b_tramos.where(partido),
                                  claves_partidas, condicion))
    return pares


def pasada_ventana(marcada, centro=0):
    """Pares con la fecha distinta: |dia_b - dia_a - centro| entre 1 y la ventana.

    Con centro 0, a es el de fecha anterior, así que cada par sale una vez. La
    fecha va en la clave como cubo del ancho de la ventana: la fila de b se repite
    en los dos cubos donde puede caer su pareja y después se filtra por días.
    """
    dias = config.CURACION_DUPLICADOS_FECHA_DIF_MAX_DIAS_RELAJADA
    minimo = 1 if centro == 0 else -dias
    amplitud = dias - minimo
    ancho = amplitud + 1
    filas = marcada.where(~F.col("excluido_ventana") & F.col("sexo").isNotNull()
                          & F.col("meses").isNotNull()) \
        .select("caso", "clave", "dia", "rem", "pais", "sexo", "meses")
    a = filas.withColumn("cubo", F.floor((F.col("dia") + centro + minimo) / ancho)) \
        .withColumn("tramo", F.floor(F.col("meses")
                                     / config.CURACION_DUPLICADOS_TECNICO_TRAMO_EDAD_MESES))
    b = _con_tramos(filas, config.CURACION_DUPLICADOS_EDAD_DIF_MAX_MESES) \
        .withColumn("cubo", F.explode(F.sequence(F.floor((F.col("dia") - amplitud) / ancho),
                                                 F.floor(F.col("dia") / ancho))))
    desvio = F.col("dia_b") - F.col("dia_a") - centro
    condicion = (desvio.between(minimo, dias) & (desvio != 0)
                 & edad_estricta(F.col("meses_a"), F.col("meses_b")))
    return _unir(a, b, ["clave", "sexo", "tramo", "cubo"], condicion)


def cruzar(marcada, centro=0):
    """Pares distintos (caso_a, caso_b) que pueden cumplir alguna regla."""
    comprobar_supuestos()
    return pasada_misma_fecha(marcada, centro).union(pasada_ventana(marcada, centro)).distinct()


def evaluar(pares, casos_e, centro=0):
    """Deja los pares que cumplen la regla relajada, con «regla» (S1 o S2), la
    diferencia de fecha respecto al centro y los solapamientos."""
    x = pares.join(_lado(casos_e, "a"), "caso_a").join(_lado(casos_e, "b"), "caso_b")
    x = solapamiento(x).withColumn("dif_fecha_dias",
                                   F.abs(F.col("dia_b") - F.col("dia_a") - centro))
    estricta, relajada = demografia(F.col("dif_fecha_dias"), F.col("meses_a"), F.col("meses_b"),
                                    F.col("sexo_a"), F.col("sexo_b"))
    distinto = ((F.col("rem_a") != F.col("rem_b"))
                & pais_compatible(F.col("pais_a"), F.col("pais_b")))
    return x.where(distinto & relajada & conjuntos_relajados()) \
        .withColumn("regla", F.when(estricta & conjuntos_estrictos(), ESTRICTA).otherwise(RELAJADA))


def _anterior_a_b():
    """a va antes que b en el orden: init_fda_dt y, si empata, caseid numérico."""
    return F.struct("orden_fecha_a", "caso_a") < F.struct("orden_fecha_b", "caso_b")


def orientar(evaluados):
    """Tabla de pares: «caseid» es el posterior y «caseid_precedente», el anterior."""
    a_antes = _anterior_a_b()
    ue = config.CURACION_DUPLICADOS_PAIS_AGREGADO_UE

    def elegir(columna, posterior):
        primero, segundo = ("b", "a") if posterior else ("a", "b")
        return F.when(a_antes, F.col(f"{columna}_{primero}")).otherwise(F.col(f"{columna}_{segundo}"))

    return evaluados.select(
        elegir("caseid", True).alias("caseid"),
        elegir("primaryid", True).alias("primaryid"),
        elegir("caseid", False).alias("caseid_precedente"),
        elegir("primaryid", False).alias("primaryid_precedente"),
        "regla", "dif_fecha_dias", "jaccard_farmacos", "jaccard_reacciones",
        ((F.col("pais_a") == ue) & (F.col("pais_b") == ue)).alias("marca_eu_eu"),
    )


def _mejor_por_caso(candidatos, orden):
    ventana = Window.partitionBy("caseid").orderBy(*orden)
    return candidatos.withColumn("_fila", F.row_number().over(ventana)) \
        .where(F.col("_fila") == 1).drop("_fila")


def _orden_precedente():
    """Mayor suma de Jaccard, menor diferencia de fecha y el más antiguo (§2). La
    suma se redondea para que el último bit de coma flotante no desempate."""
    return [F.round(F.col("jaccard_farmacos") + F.col("jaccard_reacciones"), 12).desc(),
            F.col("dif_fecha_dias").asc(), F.col("orden_precedente").asc(),
            F.col("caseid_precedente").cast("long").asc()]


def con_orden_precedente(pares, casos_e):
    return pares.join(casos_e.select(F.col("caseid").alias("caseid_precedente"),
                                     F.col("orden_fecha").alias("orden_precedente")),
                      "caseid_precedente")


def sobrantes(pares, casos_e):
    """Un precedente por caso sobrante: primero los de la regla estricta (§2)."""
    orden = [F.col("regla").asc(), *_orden_precedente()]
    return _mejor_por_caso(con_orden_precedente(pares, casos_e), orden) \
        .select("caseid", "primaryid", "caseid_precedente", "primaryid_precedente",
                F.col("regla").alias("estrato"))


# ── Casi-candidatos (§5) ──────────────────────────────────────────────────────

def casi_candidatos(lote, marcada, casos_e, difundir):
    """Para cada caso del lote con casi-candidatos anteriores, su precedente.

    Casi-candidato: otro remitente, estricta en edad, sexo y país, con fármacos y
    reacciones comunes y la fecha de 8 a 30 días. No aplican los topes de bloque.
    Con «difundir», las filas del lote van en difusión: solo si el lote es pequeño.
    """
    desvio = F.abs(F.col("dia_a") - F.col("dia_b"))
    condicion = (desvio.between(config.CURACION_DUPLICADOS_CASI_FECHA_DIF_MIN_DIAS,
                                config.CURACION_DUPLICADOS_CASI_FECHA_DIF_MAX_DIAS)
                 & sexo_igual(F.col("sexo_a"), F.col("sexo_b"))
                 & edad_estricta(F.col("meses_a"), F.col("meses_b")))
    columnas = ["caso", "clave", "dia", "rem", "pais", "sexo", "meses"]
    del_lote = marcada.join(F.broadcast(lote.select("caso")), "caso", "left_semi").select(columnas)
    lado_lote = _lado(del_lote, "b")
    pares = _lado(marcada.select(columnas), "a").join(
        F.broadcast(lado_lote) if difundir else lado_lote,
        on=[F.col("clave_a") == F.col("clave_b"), F.col("rem_a") != F.col("rem_b"),
            pais_compatible(F.col("pais_a"), F.col("pais_b")), condicion]
    ).select("caso_a", "caso_b").distinct()
    # b es el caso del lote; a, su posible precedente, que tiene que ir antes.
    x = pares.join(_lado(casos_e, "a"), "caso_a").join(_lado(casos_e, "b"), "caso_b")
    x = solapamiento(x).where(
        _anterior_a_b()
        & (F.col("com_f") >= config.CURACION_DUPLICADOS_CASI_FARMACOS_COMUNES_MIN)
        & (F.col("com_r") >= config.CURACION_DUPLICADOS_CASI_REACCIONES_COMUNES_MIN))
    candidatos = x.select(
        F.col("caseid_b").alias("caseid"), F.col("primaryid_b").alias("primaryid"),
        F.col("caseid_a").alias("caseid_precedente"),
        F.col("primaryid_a").alias("primaryid_precedente"),
        F.col("orden_fecha_a").alias("orden_precedente"),
        F.abs(F.col("dia_a") - F.col("dia_b")).alias("dif_fecha_dias"),
        "jaccard_farmacos", "jaccard_reacciones")
    return _mejor_por_caso(candidatos, _orden_precedente()) \
        .select("caseid", "primaryid", "caseid_precedente", "primaryid_precedente")


# ── Control de azar, muestra y etiquetas (sin Spark) ─────────────────────────

def diferencias_con_azar():
    """Días de M(d) que se cuentan: los observados y los de cada desfase."""
    ventana = config.CURACION_DUPLICADOS_FECHA_DIF_MAX_DIAS_RELAJADA
    dias = list(range(ventana + 1))
    for centro in config.CURACION_DUPLICADOS_DESPLAZAMIENTOS_DIAS:
        dias.extend(range(centro - ventana, centro + ventana + 1))
    return dias


def pares_por_azar(m, desplazamientos, ventana):
    """Pares esperables por azar a partir de M(d) (§4), con m = {d: pares}.

    Misma fecha: la mitad de la media de M(c) en los desfases c, porque con la
    fecha desplazada hay el doble de combinaciones que con diferencia 0. A k días:
    la media de M(c − k) y M(c + k).
    """
    n = len(desplazamientos)
    total = sum(m.get(c, 0) for c in desplazamientos) / n / 2
    for k in range(1, ventana + 1):
        total += sum(m.get(c - k, 0) + m.get(c + k, 0) for c in desplazamientos) / (2 * n)
    return total


def proporcion_azar(m, desplazamientos, ventana):
    """λ = pares por azar / pares observados (M(0) a M(ventana)), o None sin pares."""
    observados = sum(m.get(d, 0) for d in range(ventana + 1))
    if not observados:
        return None
    return pares_por_azar(m, desplazamientos, ventana) / observados


def reparto_cupos(n1, n2, cupo1, cupo2):
    """Pares a revisar de cada estrato: el que no llena su cupo se revisa entero y
    lo que sobra pasa al otro (§5)."""
    q1, q2 = min(n1, cupo1), min(n2, cupo2)
    sobra1, sobra2 = cupo1 - q1, cupo2 - q2
    return min(n1, q1 + sobra2), min(n2, q2 + sobra1)


def texto_orden(*partes):
    return "|".join(str(p) for p in partes)


def huella_orden(*partes):
    """sha256 en hexadecimal de las partes unidas con «|», como F.sha2 en Spark."""
    return hashlib.sha256(texto_orden(*partes).encode()).hexdigest()


def cambios_orden_inverso(directo, inverso, maximo):
    """Cambio relativo de N1 y de N2 al invertir el orden (anexo A3), a partir de dos
    pares (n1, n2), y si hay que publicar el rango. Con N directo 0, cualquier N
    inverso mayor que 0 lo activa y el cambio queda en None."""
    cambios = {clave: abs(i - d) / d if d else (None if i else 0.0)
               for clave, d, i in zip(("n1", "n2"), directo, inverso)}
    publicar = any(c is None or c > maximo for c in cambios.values())
    return {**cambios, "publicar_rango": publicar}


def numerar_fichas(filas, semilla):
    """Numera desde 1 por sha256(semilla|ficha|caseid|caseid_precedente), para que el
    orden no delate el estrato. Devuelve filas nuevas, en el orden de la ficha."""
    ordenadas = sorted(filas, key=lambda f: huella_orden(semilla, "ficha", f["caseid"],
                                                         f["caseid_precedente"]))
    return [{"ficha": i, **{c: f[c] for c in COLUMNAS_MUESTRA if c != "ficha"}}
            for i, f in enumerate(ordenadas, 1)]


def huella_muestra(filas):
    """sha256 de la muestra: una línea por ficha, con las columnas de la tabla en su
    orden, separadas por tabulador y terminadas en salto de línea."""
    texto = "".join("\t".join(str(f[c]) for c in COLUMNAS_MUESTRA) + "\n"
                    for f in sorted(filas, key=lambda f: f["ficha"]))
    return hashlib.sha256(texto.encode()).hexdigest()


def preparar_carpeta(carpeta):
    """Crea la carpeta de revisión y la deja en 0700, también si ya existía."""
    carpeta = Path(carpeta)
    carpeta.mkdir(mode=0o700, parents=True, exist_ok=True)
    carpeta.chmod(0o700)


def revision_empezada(carpeta, raiz):
    """Ficheros por los que la muestra no se puede regenerar: la copia versionada de
    las etiquetas, si existe, y fichas.html o etiquetas.tsv, si tienen contenido
    (aunque sea sin etiquetas puestas)."""
    copia = Path(raiz) / COPIA_ETIQUETAS
    hechos = [copia] if copia.exists() else []
    for nombre in (FICHAS_HTML, ETIQUETAS_TSV):
        ruta = Path(carpeta) / nombre
        if ruta.exists() and ruta.stat().st_size:
            hechos.append(ruta)
    return hechos
