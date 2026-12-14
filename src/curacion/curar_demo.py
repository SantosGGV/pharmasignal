"""
curar_demo.py

Curación de la tabla DEMO de FAERS
Se quitan los casos que la FDA ha eliminado (bronce/deleted), se deduplica
quedándose con la última versión de cada caso (caseversion), se pasa la edad
a años, y se normalizan sexo, país y fechas.

"""

from pyspark.sql import SparkSession, Window
from pyspark.sql.functions import (
    col, max as spark_max, when, trim, upper,
    regexp_replace, expr, row_number,
    broadcast, coalesce, concat_ws, lit, sha2
)
from delta import configure_spark_with_delta_pip
import sys
from pathlib import Path

# Raíz del repositorio en el sys.path para importar la configuración común.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import config
from src import sello

# Sello de la ejecución (0.4): sin el lanzador, el script no escribe nada.
ejecucion = sello.Ejecucion.desde_lanzador(__file__)

builder = SparkSession.builder \
    .appName("PharmaSignal-Curación-DEMO") \
    .master("local[*]") \
    .config("spark.driver.memory", "16g") \
    .config("spark.executor.memory", "8g") \
    .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension") \
    .config("spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog")

spark = configure_spark_with_delta_pip(builder).getOrCreate()
spark.sparkContext.setLogLevel("ERROR")

BRONCE_PATH = config.RUTAS_BRONCE
PLATA_PATH = config.RUTAS_PLATA

# Cargamos DEMO desde Delta Lake
demo = ejecucion.leer_delta(spark, f"{BRONCE_PATH}/demo")
total_inicial = demo.count()
print(f"\nRegistros iniciales DEMO: {total_inicial:,}")

# Regla 0 - Casos eliminados por la FDA (1.0)
# La FDA publica cada trimestre la lista de los casos que retira (duplicados o
# retirados por el notificador o por el titular). Un caseid eliminado sale en todas
# sus versiones y trimestres, estén o no en la lista del trimestre de la fila, y
# se quita ANTES de deduplicar (anti-join): así se cuentan limpias las filas y los
# casos que salen, y la deduplicación no gasta su desempate en casos que no van a
# salir. Los que reaparecen en un trimestre posterior a su lista también salen.
# La comparación es por cadena, sin ceros a la izquierda, y el caseid de DEMO se
# recorta como el de las listas (espacio, tabulador y CR). Los ids no válidos
# (valido = false) no entran: no hay caseid que comparar y lo vigila un control.
eliminados = ejecucion.leer_delta(spark, f"{BRONCE_PATH}/deleted") \
    .filter(col("valido") & col("caseid").isNotNull()) \
    .select(col("caseid").alias("caseid_eliminado")).distinct()
demo_con_clave = demo.withColumn(
    "caseid_recortado", regexp_replace(col("caseid"), r"^[ \t\r]+|[ \t\r]+$", ""))
demo_eliminado = demo_con_clave.join(
    broadcast(eliminados), col("caseid_recortado") == col("caseid_eliminado"), "left_semi")
n_filas_eliminadas = demo_eliminado.count()
n_casos_eliminados = demo_eliminado.select("caseid_recortado").distinct().count()
demo = demo_con_clave.join(
    broadcast(eliminados), col("caseid_recortado") == col("caseid_eliminado"), "left_anti") \
    .drop("caseid_recortado")
print(f"Filas de DEMO de casos eliminados por la FDA: {n_filas_eliminadas:,} "
      f"({n_casos_eliminados:,} casos)")

# Regla 1 - Deduplicación por caseversion
# Tras ejecutar la validación de la curación me topo con 144 primaryid duplicados
# Se modifica bloque deduplicación caseversion
# FAERS puede contener varias versiones del mismo reporte (caseid).
# Nos quedamos solo con la versión más reciente de cada caso.
# Si hay un empate en caseversion (el mismo reporte aparece en dos trimestres)
# el primaryid también coincide, porque es caseid + caseversion. El orden por
# primaryid no desempata y la fila que queda es arbitraria, no la de la carga
# más reciente (fallo conocido, ver docs/criterio.md).
# Corregido en la 1.0: el orden es total, caseversion, trimestre (la carga más
# reciente; "aaaaqn" ordena como texto igual que en el calendario), primaryid y,
# como último recurso, un hash de la fila entera, todos descendentes. Así ninguna
# ejecución depende del orden de las particiones.
columnas_fila = demo.columns
hash_fila = sha2(concat_ws("$", *[coalesce(col(c).cast("string"), lit("")) for c in columnas_fila]), 256)
ventana_dedup = Window.partitionBy("caseid").orderBy(
    col("caseversion_int").desc(),
    col("trimestre").desc(),
    col("primaryid").cast("long").desc(),
    col("hash_fila").desc()
)

demo_dedup = demo \
    .withColumn("caseversion_int", col("caseversion").cast("integer")) \
    .withColumn("hash_fila", hash_fila) \
    .withColumn("fila", row_number().over(ventana_dedup)) \
    .filter(col("fila") == 1) \
    .drop("fila", "caseversion_int", "hash_fila")

# Regla 2. Normalización de edad a años
# Convertimos todas las unidades a años para poder filtrar y analizar.
# Unidades: YR (años), MON (meses), DEC (décadas), WK (semanas), DY (días) y HR (horas,
# desde la 1.0: se divide por [curacion] horas_por_anio, 365 días de 24 horas).
# Una edad informada sin unidad (age_cod nulo) o con una unidad desconocida no se
# convierte: queda nula (otherwise), porque asignarle una unidad sería inventarla.
demo_edad = demo_dedup.withColumn(
    "age_years",
    when(col("age_cod") == "YR",  col("age").cast("double"))
    .when(col("age_cod") == "DEC", col("age").cast("double") * 10)
    .when(col("age_cod") == "MON", col("age").cast("double") / 12)
    .when(col("age_cod") == "WK",  col("age").cast("double") / 52)
    .when(col("age_cod") == "DY",  col("age").cast("double") / 365)
    .when(col("age_cod") == "HR",  col("age").cast("double") / config.CURACION_HORAS_POR_ANIO)
    .otherwise(None)
)

# Regla 3. Filtro de edades fuera de rango 0-120 años
con_edad = demo_edad.filter(col("age_years").isNotNull())
edad_valida = demo_edad.filter(
    col("age_years").isNotNull() &
    (col("age_years") >= 0) &
    (col("age_years") <= 120)
)
sin_edad = demo_edad.filter(col("age_years").isNull()).count()
sin_unidad = demo_edad.filter(
    col("age_cod").isNull() & col("age").isNotNull() & (trim(col("age")) != "")).count()
fuera_rango = con_edad.count() - edad_valida.count()

print(f"\nCalidad de edad:")
print(f"  Sin edad informada: {sin_edad:,}")
print(f"  Con edad informada y sin unidad (age_cod nulo): {sin_unidad:,} — age_years nulo")
print(f"  Con edad fuera de rango (0-120): {fuera_rango:,} — marcados como nulos")

# Los registros fuera de rango se mantienen pero con age_years = null
demo_edad_limpia = demo_edad.withColumn(
    "age_years",
    when(
        (col("age_years") >= 0) & (col("age_years") <= 120),
        col("age_years")
    ).otherwise(None)
)

# Regla 4. Normalización de campos de texto
# reporter_country, occr_country y sex se normalizan para evitar variantes.
# Se añade modificación a sex, se mapea a valores estándar M/F para evitar variantes como "MALE", "FEMALE", "1", "2",
# que aparecen en trimestres antiguos de FAERS.
demo_texto = demo_edad_limpia \
    .withColumn("reporter_country", upper(trim(col("reporter_country")))) \
    .withColumn("occr_country",     upper(trim(col("occr_country")))) \
    .withColumn("sex",
        when(upper(trim(col("sex"))).isin("M", "MALE", "1"), "M")
        .when(upper(trim(col("sex"))).isin("F", "FEMALE", "2"), "F")
        .otherwise(None)
    )

# Regla 5. Conversión de fechas
# Los campos de fecha vienen como string tipo "20200110",
# tambien parciales con solo año+mes (200210) o solo año (2008).
# try_to_date devuelve NULL en vez de lanzar error para formatos no válidos.
# En event_dt se eliminan primero los valores duplicados separados por coma.
demo_fechas = demo_texto \
    .withColumn("fda_dt_parsed",
        expr("try_to_date(fda_dt, 'yyyyMMdd')")) \
    .withColumn("event_dt_parsed",
        expr("try_to_date(regexp_replace(event_dt, ',.*', ''), 'yyyyMMdd')"))

total_final = demo_fechas.count()
print(f"\nRegistros finales DEMO curado: {total_final:,}")
print(f"Reducción total respecto al original: "
      f"{total_inicial - total_final:,} registros")

# Guardamos DEMO curado en Delta Lake
ruta_salida = f"{PLATA_PATH}/demo_curado"
demo_fechas.write \
    .format("delta") \
    .options(**ejecucion.opciones_escritura()) \
    .mode("overwrite") \
    .option("overwriteSchema", "true") \
    .save(ruta_salida)

print(f"\nDEMO curado guardado en: {ruta_salida}")
print("\n=== SCHEMA DEMO CURADO ===")
demo_fechas.printSchema()

spark.stop()
























