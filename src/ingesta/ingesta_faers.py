"""
ingesta_faers.py

Pipeline de ingesta completa de los datos FAERS 2020-2025.
Leerá los 24 trimestres de las 7 tablas ASCII de FAERS y escribe
cada una consolidada en formato Delta Lake para su posterior curación.

Las 7 tablas de FAERS son:
- DEMO: datos demográficos del paciente (tabla maestra)
- DRUG: fármacos implicados en el evento adverso
- REAC: reacciones adversas notificadas (terminología MedDRA)
- OUTC: desenlaces clínicos del evento
- INDI: indicaciones terapéuticas de los fármacos
- THER: información de la terapia (dosis, fechas)
- RPSR: fuente de la notificación

Además (1.0), las listas de casos eliminados que la FDA publica cada trimestre
(carpetas Deleted o DELETED) pasan a la tabla de bronce `deleted`, una fila por
línea con un id; la lectura está en src/ingesta/eliminados.py.

"""

from pyspark.sql import SparkSession
from pyspark.sql.functions import lit
from pyspark.sql.types import (
    BooleanType, IntegerType, StringType, StructField, StructType
)
from delta import configure_spark_with_delta_pip
import glob
import sys
from pathlib import Path

# Raíz del repositorio en el sys.path para importar la configuración común.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import config
from src import sello
from src.ingesta import eliminados

# Sello de la ejecución (0.4): sin el lanzador, el script no escribe nada.
ejecucion = sello.Ejecucion.desde_lanzador(__file__)

builder = SparkSession.builder \
    .appName("PharmaSignal-Ingesta") \
    .master("local[*]") \
    .config("spark.driver.memory", "16g") \
    .config("spark.executor.memory", "8g") \
    .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension") \
    .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")

spark = configure_spark_with_delta_pip(builder).getOrCreate()

spark.sparkContext.setLogLevel("ERROR")

RAW_PATH = config.RUTAS_RAW
BRONCE_PATH = config.RUTAS_BRONCE

# Trimestres leídos de cada tabla, para su sello.
TRIMESTRES_LEIDOS = {}

# Definimos las 7 tablas con su nombre y patrón de fichero
TABLAS_FAERS = [
    ("demo", "DEMO*.txt"),
    ("drug", "DRUG*.txt"),
    ("reac", "REAC*.txt"),
    ("outc", "OUTC*.txt"),
    ("indi", "INDI*.txt"),
    ("ther", "THER*.txt"),
    ("rpsr", "RPSR*.txt"),
]

def ingestar_tabla(nombre_tabla, patron_fichero):
    """
    Leerá una tabla FAERS de todos los trimestres disponibles,
    añade una columna 'trimestre' para trazabilidad temporal
    y devolverá un DataFrame consolidado.
    """
    ficheros = sorted(glob.glob(
        f"{RAW_PATH}/faers_ascii_*/ASCII/{patron_fichero}"
    ))

    print(f"\n{'='*50}")
    print(f"INGESTA: {nombre_tabla.upper()} — {len(ficheros)} trimestres")
    print(f"{'='*50}")

    if not ficheros:
        print(f"  ERROR: no se encontraron ficheros para {nombre_tabla}")
        return None

    dfs = []
    total_filas = 0
    TRIMESTRES_LEIDOS[nombre_tabla] = []

    for fichero in ficheros:
        # Extraemos el identificador del trimestre del nombre de la carpeta
        trimestre = fichero.split("/")[-3].replace("faers_ascii_", "")
        TRIMESTRES_LEIDOS[nombre_tabla].append(trimestre)

        df = spark.read \
            .option("header", "true") \
            .option("sep", "$") \
            .csv(fichero)

        # Añadimos columna trimestre para poder filtrar temporalmente después
        df = df.withColumn("trimestre", lit(trimestre))
        filas = df.count()
        total_filas += filas
        dfs.append(df)
        print(f"  {trimestre}: {filas:,} filas")

    # Consolidamos todos los trimestres en un único DataFrame
    # unionByName permite que las tablas con columnas distintas entre trimestres
    # se unan correctamente rellenando con null las columnas que falten
    consolidado = dfs[0]
    for df in dfs[1:]:
        consolidado = consolidado.unionByName(df, allowMissingColumns=True) # nota mental: uso allowMissingColumns porque FAERS cambia columnas entre trimestres

    print(f"\n  Total {nombre_tabla.upper()}: {total_filas:,} filas")
    return consolidado

# Esquema de bronce/deleted, explícito: nada de inferir tipos.
ESQUEMA_DELETED = StructType([
    StructField("caseid", StringType(), True),
    StructField("id_original", StringType(), True),
    StructField("trimestre_lista", StringType(), False),
    StructField("fichero", StringType(), False),
    StructField("linea", IntegerType(), False),
    StructField("formato", StringType(), False),
    StructField("valido", BooleanType(), False),
])


def ingestar_eliminados():
    """
    Lee las listas de casos eliminados de todos los trimestres (una por trimestre)
    y devuelve un DataFrame con una fila por línea con un id. Si algún trimestre no
    tiene exactamente un fichero con un formato de nombre conocido, para.
    """
    print(f"\n{'='*50}")
    print("INGESTA: DELETED (casos eliminados por la FDA)")
    print(f"{'='*50}")
    try:
        filas, descartadas, trimestres = eliminados.leer_eliminados(RAW_PATH)
    except eliminados.ErrorEliminados as e:
        print(f"  ERROR: {e}")
        spark.stop()
        sys.exit(2)
    TRIMESTRES_LEIDOS["deleted"] = trimestres
    no_validas = sum(1 for f in filas if not f["valido"])
    print(f"  {len(trimestres)} trimestres, {len(filas):,} líneas con un id "
          f"({no_validas:,} no válidas) y {descartadas:,} líneas vacías descartadas")
    datos = [tuple(f[c] for c in eliminados.COLUMNAS) for f in filas]
    # Una tabla pequeña (unos pocos MB): una sola partición.
    return spark.createDataFrame(datos, schema=ESQUEMA_DELETED).coalesce(1)


def guardar_tabla(df, nombre_tabla):
    """
    Persistirá el DataFrame consolidado en formato Delta Lake.
    El modo 'overwrite' nos permite reejecutar el pipeline
    desde cero obteniendo siempre los mismos resultados
    """
    ruta = f"{BRONCE_PATH}/{nombre_tabla}"
    df.write \
        .format("delta") \
        .options(**ejecucion.opciones_escritura(TRIMESTRES_LEIDOS[nombre_tabla])) \
        .mode("overwrite") \
        .option("overwriteSchema", "true") \
        .save(ruta)
    print(f"Guardado en: {ruta}")


# Las listas de eliminados van primero: si falta una, se para antes de escribir nada.
df_deleted = ingestar_eliminados()

# Procesamos las 7 tablas en orden
for nombre, patron in TABLAS_FAERS:
    df = ingestar_tabla(nombre, patron)
    if df is not None:
        guardar_tabla(df, nombre)

guardar_tabla(df_deleted, "deleted")

print("\n" + "="*50)
print("INGESTA COMPLETA — todas las tablas procesadas")
print("="*50)

spark.stop()


























