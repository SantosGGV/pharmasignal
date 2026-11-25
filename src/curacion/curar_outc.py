"""
curar_outc.py

Curación de la tabla OUTC de FAERS.
Normaliza los códigos de desenlace y elimina duplicados por primaryid.

"""

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, trim, upper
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
    .appName("PharmaSignal-Curación-OUTC") \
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

# Cargamos OUTC desde Delta Lake
outc = ejecucion.leer_delta(spark, f"{BRONCE_PATH}/outc")
total_inicial = outc.count()
print(f"\nRegistros iniciales OUTC: {total_inicial:,}")

# Cargamos DEMO curado para alinear por primaryid
demo_curado = ejecucion.leer_delta(spark, f"{PLATA_PATH}/demo_curado")
primaryids_validos = demo_curado.select("primaryid").distinct()

# Regla 1. Alineación con DEMO curado
outc_alineado = outc.join(primaryids_validos, on="primaryid", how="inner")
total_alineado = outc_alineado.count()
print(f"Tras alineación con DEMO curado: {total_alineado:,} "
      f"({total_inicial - total_alineado:,} registros eliminados)")

# Regla 2. Normalización del código desenlace
outc_norm = outc_alineado.withColumn(
    "outc_cod_norm", upper(trim(col("outc_cod")))
)

# Regla 3. Eliminación de registros sin código de desenlace
sin_outc = outc_norm.filter(
    col("outc_cod").isNull() | (trim(col("outc_cod")) == "")
).count()

outc_limpio = outc_norm.filter(
    col("outc_cod_norm").isNotNull() & (col("outc_cod_norm") != "")
)

print(f"\nRegistros sin código de desenlace eliminados: {sin_outc:,}")

total_final = outc_limpio.count()
print(f"\nRegistros finales OUTC curado: {total_final:,}")
print(f"Reducción total respecto al original: "
      f"{total_inicial - total_final:,} registros")


# Regla 4. Distribución por tipo de desenlace
print("\nDistribución por código de desenlace:")
outc_limpio.groupBy("outc_cod_norm").count() \
    .orderBy(col("count").desc()) \
    .show(truncate=False)

# Guardamos OUTC curado en Delta Lake
ruta_salida = f"{PLATA_PATH}/outc_curado"
outc_limpio.write \
    .format("delta") \
    .options(**ejecucion.opciones_escritura()) \
    .mode("overwrite") \
    .option("overwriteSchema", "true") \
    .save(ruta_salida)

print(f"\nOUTC curado guardado en: {ruta_salida}")
print("\n=== SCHEMA OUTC CURADO ===")
outc_limpio.printSchema()

spark.stop()








