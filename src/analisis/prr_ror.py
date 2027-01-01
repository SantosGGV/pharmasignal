"""
prr_ror.py

Sección de detección estadística de señales de farmacovigilancia mediante
las medidas de desproporción PRR (Proportional Reporting Ratio) y
ROR (Reporting Odds Ratio)

Fundamento de la metodología usada
Ambas medidas se construyen sobre una tabla de contingencia 2x2
que cruza la presencia del fármaco con la presencia de una reacción ante este

            Reacción R          No reacción R
Fármaco D       a                     b
Otros fármacos  c                     d

Donde:
a = reportes que contienen un fármaco D y la reacción R
b = reportes que contienen el fármaco D pero no la reacción R
c = reportes que contienen la reacción R pero no el fármaco D
d = reportes que no contienen ni el fármaco D ni la reacción R

PRR = [a / (a+b)] / [c / (c+d)]
ROR = (a * d) / (b * c)

El PRR compara la proporción de la reacción R entre los reportes
del fármaco D frente a la proporción de esa misma reacción en el resto
de la BBDD. El ROR expresa la misma relación en forma de odds.

Criterio tomado para la señal
Se considera que existe una señal estadística cuando se cumplen de forma simultanea:
- PRR >= 2
- a >= 3
- Chi-cuadrado >= 4

Criterio BCPNN (1.4), aparte y sin entrar en es_senal
Columnas ic, ic025 e ic_significativo (IC025 > [senal] ic025_umbral), del BCPNN de
Bate et al. (1998) con la actualización de Norén et al. (2006) y las ecuaciones 11-13
de Norén et al. (2013), α = ½, con δ exacta (ADR 0103); se calculan en
desproporcion.py. En la consola: «señales según criterio BCPNN (IC025 > 0)», nunca
«confirmadas». Es un límite de credibilidad bayesiano, no una prueba de causalidad.

Advertencia metodológica
Una señal estadística es una hipótesis de trabajo, ni mucho menos una confirmación
de causalidad. Los datos de notificación espontánea presentan sesgos conocidos y no
proceden de estudios controlados. Los resultados requieren interpretación por criterio experto.

Dos tablas de oro (1.1, paso 7; dictamen previo de la 1.1, D1 y D2)
- senales_prr_ror: una fila por (drugname_norm, pt_norm), como hasta la 1.0.
- senales_principio_activo: una fila por (unidad_tipo, unidad, rxcui_pa, pt_norm),
  con la unidad igual al principio activo RxNorm (IN o combinación) o, si la fila
  no lo tiene, a la grafía; unidad_tipo («principio_activo» o «sin_pa») evita que
  una grafía sin emparejar se funda con un principio activo del mismo nombre, y
  rxcui_pa (nulo en «sin_pa») que se fundan dos principios activos con el mismo
  nombre y distinto RxCUI.
Las dos salen de la misma función (src/analisis/desproporcion.py: PRR de Evans
et al. 2001, ROR de Rothman et al. 2004), con el mismo criterio y la misma N,
que se comprueba antes de escribir la segunda.

"""

from pyspark.sql import SparkSession
from pyspark.sql.functions import col
from delta import configure_spark_with_delta_pip
import sys
from pathlib import Path

# Raíz del repositorio en el sys.path para importar la configuración común.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import config
from src import sello
from src.analisis import desproporcion

# Sello de la ejecución (0.4): sin el lanzador, el script no escribe nada.
ejecucion = sello.Ejecucion.desde_lanzador(__file__)

builder = SparkSession.builder \
    .appName("PharmaSignal-PRR-ROR") \
    .master("local[*]") \
    .config("spark.driver.memory", "16g") \
    .config("spark.executor.memory", "8g") \
    .config("spark.sql.shuffle.partitions", "200") \
    .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension") \
    .config("spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog")

spark = configure_spark_with_delta_pip(builder).getOrCreate()
spark.sparkContext.setLogLevel("ERROR")

PLATA_PATH = config.RUTAS_PLATA
ORO_PATH = config.RUTAS_ORO

# Umbrales de señal según el criterio marcado por Evans et al. (2001)
UMBRAL_PRR = config.SENAL_PRR_MIN
MIN_CASOS = config.SENAL_CASOS_MIN
UMBRAL_CHI2 = config.SENAL_CHI2_MIN


def cruce_bcpnn(tabla):
    """{(es_senal, ic_significativo): combinaciones}, contado agrupando por las dos marcas
    (como mucho seis grupos), sin filtrar por la booleana (F6 de la 1.0)."""
    return {(r["es_senal"], r["ic_significativo"]): r["count"]
            for r in tabla.groupBy("es_senal", "ic_significativo").count().collect()}


def imprimir_bcpnn(cuentas):
    """Señales según criterio BCPNN y su cruce con el criterio PRR (1.4)."""
    bcpnn = sum(n for (_, ic), n in cuentas.items() if ic)
    print(f"Señales según criterio BCPNN (IC025 > {config.SENAL_IC025_UMBRAL:g}): {bcpnn:,}")
    print(f"  Cruce con el criterio PRR: las dos {cuentas.get((True, True), 0):,}; "
          f"solo PRR {cuentas.get((True, False), 0):,}; solo BCPNN {cuentas.get((False, True), 0):,}; "
          f"ninguna {cuentas.get((False, False), 0):,}")
    sin_valor = sum(n for (_, ic), n in cuentas.items() if ic is None)
    if sin_valor:
        print(f"  AVISO: {sin_valor:,} combinaciones sin IC025 (revisar la tabla de δ)")


print("\nCargando datos curados...")

drug = ejecucion.leer_delta(spark, f"{PLATA_PATH}/drug_curado")
reac = ejecucion.leer_delta(spark, f"{PLATA_PATH}/reac_curado")

print("Construyendo pares fármaco-reacción...")

# Pares (reporte, fármaco, reacción) distintos, solo con el sospechoso principal
# (desproporcion.pares_por_caso).
pares = desproporcion.pares_por_caso(drug, reac, desproporcion.CLAVE_PRR)

pares.cache()

# N = número total de reportes en la base analítica
N = desproporcion.contar_n(pares)
print(f"\nTotal de reportes en la base analítica: {N:,}")

total_pares = pares.count()
print(f"Total de pares fármaco-reacción únicos: {total_pares:,}")

print("\nCalculando la tabla de contingencia 2x2, PRR, ROR e intervalos de confianza...")

senales = desproporcion.calcular_senales(pares, desproporcion.CLAVE_PRR, N)

senales.cache()

total_combinaciones = senales.count()
total_senales = senales.filter(col("es_senal")).count()
total_ror_sig = senales.filter(col("ror_significativo")).count()
ambos = senales.filter(col("es_senal") & col("ror_significativo")).count()

print("\n")
print("RESULTADOS DE LA DETECCIÓN DE SEÑALES")
print("\n")
print(f"Combinaciones fármaco-reacción evaluadas (a>={MIN_CASOS}): "
      f"{total_combinaciones:,}")
print(f"Señales según criterio PRR (PRR>={UMBRAL_PRR}, chi2>={UMBRAL_CHI2}): "
      f"{total_senales:,}")
print(f"Combinaciones con IC95 inferior del ROR > 1: {total_ror_sig:,}")
print(f"Señales confirmadas por ambos criterios (PRR y ROR): {ambos:,}")
imprimir_bcpnn(cruce_bcpnn(senales))
print("Una señal es una hipótesis de trabajo, no una prueba de causalidad.")

print("\n")
print("TOP 25 SEÑALES POR PRR (mínimo 50 casos)")
print("\n")

# CORRECCION!
# Filtramos ademas con un farmaco concreto. El filtro actual de estas combinaciones
# producen valores de PRR desproporcionados por construcción.
# CORRECCION!
# Se exige un mínimo de 200 reportes totales del fármaco.
# El PRR compara la proporción de una reacción dentro del fármaco
# frente a la proporción en el resto de la base. Cuando un fármaco
# tiene muy pocos reportes y casi todos corresponden a la misma reacción,
# esa proporción se aproxima a 1 y el PRR se dispara sin que ello implique
# una mayor relevancia.
senales.filter(
        col("es_senal") &
        (col("a") >= 50) &
        (col("c") >= config.LISTADOS_TRIVIAL_MIN_C) &
        ((col("a") + col("b")) >= config.LISTADOS_TRIVIAL_MIN_REPORTES_FARMACO)
    ) \
    .select(
        "drugname_norm", "pt_norm",
        col("a").cast("int").alias("casos"),
        col("prr").cast("decimal(10,2)").alias("PRR"),
        col("ror").cast("decimal(10,2)").alias("ROR"),
        col("ror_ic_inf").cast("decimal(10,2)").alias("IC95_inf"),
        col("ror_ic_sup").cast("decimal(10,2)").alias("IC95_sup"),
        col("chi2").cast("decimal(12,1)").alias("Chi2")
    ) \
    .orderBy(col("PRR").desc()) \
    .show(25, truncate=False)

print("\n")
print("SEÑALES GLP-1 (semaglutide, ozempic, wegovy, mounjaro)")
print("\n")

GLP1 = ["semaglutide", "ozempic", "wegovy", "mounjaro",
        "tirzepatide", "saxenda", "liraglutide", "rybelsus"]

senales.filter(
        col("drugname_norm").isin(GLP1) &
        col("es_senal") &
        (col("a") >= 20)
    ) \
    .select(
        "drugname_norm", "pt_norm",
        col("a").cast("int").alias("casos"),
        col("prr").cast("decimal(10,2)").alias("PRR"),
        col("ror").cast("decimal(10,2)").alias("ROR")
    ) \
    .orderBy(col("PRR").desc()) \
    .show(25, truncate=False)

# Guardamos el ranking completo de señales en Delta Lake
ruta_salida = f"{ORO_PATH}/senales_prr_ror"
senales.select(
        *desproporcion.CLAVE_PRR, "pt_norm", *desproporcion.COLUMNAS_MEDIDAS
    ) \
    .write \
    .format("delta") \
    .options(**ejecucion.opciones_escritura()) \
    .mode("overwrite") \
    .option("overwriteSchema", "true") \
    .save(ruta_salida)

print(f"\nRanking de señales guardado en: {ruta_salida}")

# Se libera la memoria de la primera tabla antes de calcular la segunda:
# las dos no conviven en caché.
senales.unpersist()
pares.unpersist()


def resumen(tabla):
    """Combinaciones, señales según criterio PRR, ROR significativo y los dos a la vez."""
    return (tabla.count(),
            tabla.filter(col("es_senal")).count(),
            tabla.filter(col("ror_significativo")).count(),
            tabla.filter(col("es_senal") & col("ror_significativo")).count())


# Tabla paralela por principio activo (1.1, paso 7; D1 y D2 del dictamen previo).
# Misma función y mismo criterio; la unidad es el principio activo RxNorm (con su
# RxCUI) o, sin él, la grafía, separadas por unidad_tipo.
print("\nSEÑALES POR PRINCIPIO ACTIVO")
print("\n")

pares_pa = desproporcion.pares_por_caso(
    desproporcion.con_unidad_pa(drug), reac, desproporcion.CLAVE_PA)
pares_pa.cache()

# H4: N tiene que ser la misma que la de senales_prr_ror; si no, no se escribe.
N_pa = desproporcion.contar_n(pares_pa)
desproporcion.comprobar_n(N, N_pa)
print(f"Total de reportes en la base analítica: {N_pa:,} (igual que por grafía)")

senales_pa = desproporcion.calcular_senales(pares_pa, desproporcion.CLAVE_PA, N_pa)
senales_pa.cache()

combinaciones_pa, senales_n_pa, ror_sig_pa, ambos_pa = resumen(senales_pa)
print(f"Combinaciones unidad-reacción evaluadas (a>={MIN_CASOS}): {combinaciones_pa:,}")
print(f"Señales según criterio PRR: {senales_n_pa:,}")
print(f"Combinaciones con IC95 inferior del ROR > 1: {ror_sig_pa:,}")
print(f"Señales confirmadas por ambos criterios (PRR y ROR): {ambos_pa:,}")
imprimir_bcpnn(cruce_bcpnn(senales_pa))
print("Una señal es una hipótesis de trabajo, no una prueba de causalidad.")

ruta_salida_pa = f"{ORO_PATH}/senales_principio_activo"
senales_pa.select(
        *desproporcion.CLAVE_PA, "pt_norm", *desproporcion.COLUMNAS_MEDIDAS
    ) \
    .write \
    .format("delta") \
    .options(**ejecucion.opciones_escritura()) \
    .mode("overwrite") \
    .option("overwriteSchema", "true") \
    .save(ruta_salida_pa)

print(f"\nSeñales por principio activo guardadas en: {ruta_salida_pa}")

spark.stop()


