"""
curar_drug.py

Curación de la tabla DRUG de FAERS.
Reglas aplicadas:

1. Alineación con DEMO curado:
Se retienen únicamente los resgistros cuyo primaryid
existe en la tabla DEMO curada. Esto elimina automáticamente los fármacos de reportes
que no superaron la deduplicación en DEMO.

2. Filtro por rol del fármaco:
"PS" = Primary Suspect - fármaco principal sospechoso de causar la reacción.
"SS" = Seconday Suspect, "C" = Concomitant, "I" = Interacting. Cualquier otro valor pasa a "UNK".
Se conservan todos los roles pero se añade columna normalizada.
El cálculo de PRR y ROR usa exclusivamente el rol "PS"

3. Normalización de drugname:
El nombre del fármaco presenta alta variabilidad (nombres comerciales, genéricos, abreviaturas, errores
tipográficos, espacios, puntuación). Se aplica:
- Conversión a minúsculas y elinimación de espacios.
- Eliminación de puntuación final (puntos, comas, guiones).
- Eliminación contenido entre paréntesis para quedarse con el nombre principal del fármaco.
- Los registros sin nombre de fármaco se descartan.
- 1.1: se quita también el paréntesis sin cerrar (solo si queda texto antes), la cola
de signos que no son letra ni número (menos un «%» tras un dígito y un cierre «]», «}» o «^»
con su apertura antes en el nombre) y se recorta de nuevo tras colapsar los espacios.

4. Principio activo (1.1):
Se añade prod_ai_norm (prod_ai en minúsculas, sin comillas de borde, por componentes
ordenados y sin repetir) y, con el diccionario versionado de equivalencias de RxNorm, el
principio activo por la cascada prod_ai_norm y después drugname_norm: rxcui_pa (texto, nulo
si no hay o es ambiguo), principio_activo y pa_origen. Coincidencia exacta, sin aproximada.

"""

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.functions import (
    col, trim, lower, upper, regexp_replace, when
)
from delta import configure_spark_with_delta_pip
import sys
from pathlib import Path

# Raíz del repositorio en el sys.path para importar la configuración común.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import config
from src import sello

# El diccionario de equivalencias (1.1) importa `config` suelto: hace falta src/ en el path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ingesta.fuentes import equivalencias

# Sello de la ejecución (0.4): sin el lanzador, el script no escribe nada.
ejecucion = sello.Ejecucion.desde_lanzador(__file__)

builder = SparkSession.builder \
    .appName("PharmaSignal-Curación-DRUG") \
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

# Cargamos DRUG desde Delta Lake (dato crudo consolidado)
drug = ejecucion.leer_delta(spark, f"{BRONCE_PATH}/drug")
total_inicial = drug.count()
print(f"\nRegistros iniciales DRUG: {total_inicial:,}")

# Cargamos DEMO curado para alinearlo por primaryid
demo_curado = ejecucion.leer_delta(spark, f"{PLATA_PATH}/demo_curado")
primaryids_validos = demo_curado.select("primaryid").distinct()

# Regla 1. Alineación con DEMO curado
# Solo conservamos fármacos de reportes que superaron la curación de DEMO.
# Esto elimina automáticamente los duplicados de versiones antiguas.
drug_alineado = drug.join(primaryids_validos, on="primaryid", how="inner")
total_alineado = drug_alineado.count()
print(f"Tras alineación con DEMO curado: {total_alineado:,} "
      f"({total_inicial - total_alineado:,} registros eliminados)")

# Regla 2. Normalización del rol del fármaco
# Mapeamos drugcharacterization a etiqueta legible para facilitar filtros.
# Se realiza modificación
# role_cod ya viene como texto en FAERS ASCII:
# PS = Primary Suspect, SS = Secondary Suspect,
# C = Concominant, I = Interacting
drug_rol = drug_alineado.withColumn(
    "rol",
    when(upper(trim(col("role_cod"))) == "PS", "PS")
    .when(upper(trim(col("role_cod"))) == "SS", "SS")
    .when(upper(trim(col("role_cod"))) == "C",  "C")
    .when(upper(trim(col("role_cod"))) == "I",  "I")
    .otherwise("UNK")
)

# Conteo por rol para documentar la distribución
print("\nDistribución por rol del fármaco:")
drug_rol.groupBy("rol").count().orderBy("rol").show()

# Regla 3. Normalización de drugname
# Paso 1: eliminamos el contenido entre paréntesis para quedarnos con el nombre principal.
# Paso 1b (1.1): un paréntesis sin cerrar se quita hasta el final, solo si queda texto antes
# (con «(50 MG» a secas no hay nombre al que quedarse y no se toca).
# Paso 2: convertimos a minúsculas y eliminamos espacios extremos.
# Paso 3: eliminamos la cola de signos (lo que no es letra ni número, 1.1). La cola se
# detiene en el último carácter protegido (dictamen final de la 1.1, 5a): un «%» precedido de
# un dígito (con o sin espacios en medio) y un «]», «}» o «^» de cierre cuya apertura («[»,
# «{» u otro «^») aparece antes en el nombre. Lo que va detrás de ese carácter se quita.
# Paso 4: eliminamos espacios múltiples internos.
# Paso 5 (1.1): recortamos otra vez, para que un tabulador inicial no deje un espacio.
sin_cerrados = regexp_replace(col("drugname"), r'\s*\(.*?\)', '')
sin_abierto = when(
    sin_cerrados.rlike(r'^\s*\([^)]*$'), sin_cerrados
).otherwise(regexp_replace(sin_cerrados, r'\s*\([^)]*$', ''))
# Hasta el último carácter protegido de la cola, si lo hay. Un patrón por cada protegido: cada
# uno toma el prefijo más largo que termina en su carácter y deja detrás solo signos. Los
# prefijos son del mismo nombre, así que el mayor en orden de texto es el más largo, y la
# cadena vacía de un patrón sin coincidencia pierde siempre.
COLA = r'[^\p{L}\p{N}]*$'
HASTA_PROTEGIDO = [
    r'(?s)^(.*\[.*\])' + COLA,
    r'(?s)^(.*\{.*\})' + COLA,
    r'(?s)^(.*\^.*\^)' + COLA,
    r'(?s)^(.*\p{N}\s*%)' + COLA,
]
base_nombre = col("drugname_norm")
conservado = F.greatest(*[F.regexp_extract(base_nombre, p, 1) for p in HASTA_PROTEGIDO])
drug_norm = drug_rol \
    .withColumn("drugname_norm", trim(lower(sin_abierto))) \
    .withColumn("drugname_norm",
        when(
            base_nombre.rlike(r'[^\p{L}\p{N}]$') & (conservado != ""), conservado
        ).otherwise(regexp_replace(base_nombre, r'[^\p{L}\p{N}]+$', ''))
    ) \
    .withColumn("drugname_norm",
        trim(regexp_replace(col("drugname_norm"), r'\s+', ' '))
    )

# Regla 4. Eliminación de registros sin drugname
sin_nombre_antes = drug_norm.filter(
    col("drugname").isNull() | (trim(col("drugname")) == "")
).count()

drug_limpio = drug_norm.filter(
    col("drugname_norm").isNotNull() & (col("drugname_norm") != "")
)

print(f"\nRegistros sin nombre de fármaco eliminados: {sin_nombre_antes:,}")

total_final = drug_limpio.count()
print(f"\nRegistros finales DRUG curado: {total_final:,}")
print(f"Reducción total respecto al original: "
      f"{total_inicial - total_final:,} registros")

# Fármacos únicos tras la normalización
farmacos_unicos = drug_limpio.select("drugname_norm").distinct().count()
farmacos_unicos_raw = drug_limpio.select("drugname").distinct().count()
print(f"\nFármacos únicos antes de normalización: {farmacos_unicos_raw:,}")
print(f"Fármacos únicos tras normalización: {farmacos_unicos:,}")
print(f"Reducción por normalización: "
      f"{farmacos_unicos_raw - farmacos_unicos:,} variantes consolidadas")

# Mostramos los 20 fármacos más notificados como Primary Suspect
print("\nTop 20 fármacos Primary Suspect (PS) tras normalización:")
drug_limpio.filter(col("rol") == "PS") \
    .groupBy("drugname_norm").count() \
    .orderBy(col("count").desc()) \
    .show(20, truncate=False)

# Regla 5 (1.1). prod_ai_norm: prod_ai se parte por «\», cada componente va en minúsculas, con
# los espacios colapsados, sin comillas de borde y recortado; los vacíos se descartan, los
# componentes se ordenan sin repetir y se unen otra vez por «\». Nula si prod_ai es nulo, si
# no queda ningún componente, si alguno lleva un carácter de control o si pasa del tope de
# [rxnorm] clave_max_caracteres.
COMILLAS = "\"'`\u201c\u201d\u2018\u2019"
componentes = F.transform(
    F.split(col("prod_ai"), r'\\'),
    lambda x: trim(regexp_replace(
        trim(regexp_replace(lower(x), r'\s+', ' ')),
        f'^[{COMILLAS}]+|[{COMILLAS}]+$', ''
    ))
)
con_control = F.exists(componentes, lambda x: x.rlike(r'[\x00-\x1f\x7f]'))
partes = F.array_sort(F.array_distinct(F.filter(componentes, lambda x: x != "")))
clave_pa = F.concat_ws("\\", partes)
drug_limpio = drug_limpio.withColumn(
    "prod_ai_norm",
    when(col("prod_ai").isNull() | con_control, F.lit(None).cast("string"))
    .when(F.size(partes) == 0, F.lit(None).cast("string"))
    .when(F.length(clave_pa) > config.RXNORM_CLAVE_MAX_CARACTERES, F.lit(None).cast("string"))
    .otherwise(clave_pa)
)

# Regla 6 (1.1). Principio activo por la cascada de equivalencias, en todos los roles.
# El diccionario es un dato versionado (data/diccionarios/rxnorm, o la carpeta de
# PHARMASIGNAL_EQUIVALENCIAS): se verifica su sha256 y se lee entero. La clave se cruza por
# su huella (sha256 del UTF-8, primeros hexadecimales de meta.json), sin coincidencia
# aproximada. Gana prod_ai; un método «ambiguo» no da principio activo y la cascada sigue;
# si los dos pasos dan principios activos distintos, la fila es «conflicto» y vale prod_ai.
meta_eq = equivalencias.verificar(config.RXNORM_EQUIVALENCIAS)
filas_eq, unidades_eq, _ = equivalencias.leer(config.RXNORM_EQUIVALENCIAS)
# El sello de drug_curado (y el de lo que salga de ella) dice qué versión de las equivalencias usó.
ejecucion.anotar_equivalencias(config.RXNORM_EQUIVALENCIAS)
print(f"\nDiccionario de equivalencias: RxNorm {meta_eq['version_rxnorm']} "
      f"({meta_eq['fecha']}), {len(filas_eq):,} claves")
esquema_eq = "huella string, campo string, rxcui_pa string, metodo string"
eq_df = spark.createDataFrame(
    [(h, c, rx, m) for (h, c), (rx, m) in filas_eq.items()], esquema_eq)
unidades_df = spark.createDataFrame(
    [(rx, u) for rx, u in unidades_eq.items()], "rxcui_pa string, principio_activo string")
largo_huella = meta_eq["huella_hex"]


def _huella(columna):
    return F.substring(F.sha2(col(columna), 256), 1, largo_huella)


def _diccionario(campo, sufijo):
    return F.broadcast(
        eq_df.filter(col("campo") == campo).select(
            col("huella").alias(f"_h_{sufijo}"),
            col("rxcui_pa").alias(f"_rx_{sufijo}"),
            col("metodo").alias(f"_met_{sufijo}"),
        )
    )


drug_pa = drug_limpio \
    .withColumn("_h_p", _huella("prod_ai_norm")) \
    .withColumn("_h_n", _huella("drugname_norm")) \
    .join(_diccionario("prod_ai", "p"), on="_h_p", how="left") \
    .join(_diccionario("drugname_norm", "n"), on="_h_n", how="left")

pa_p = col("_met_p").isNotNull() & (col("_met_p") != "ambiguo")
pa_n = col("_met_n").isNotNull() & (col("_met_n") != "ambiguo")
drug_pa = drug_pa \
    .withColumn("rxcui_pa", when(pa_p, col("_rx_p")).when(pa_n, col("_rx_n"))) \
    .withColumn(
        "pa_origen",
        when(pa_p & pa_n & (col("_rx_p") != col("_rx_n")), "conflicto")
        .when(pa_p, "prod_ai")
        .when(pa_n & col("_met_n").startswith("nombre_sin_forma"), "nombre_sin_forma")
        .when(pa_n, "nombre")
        .when((col("_met_p") == "ambiguo") | (col("_met_n") == "ambiguo"), "ambiguo")
        .otherwise("sin_pa")
    ) \
    .join(F.broadcast(unidades_df), on="rxcui_pa", how="left") \
    .drop("_h_p", "_h_n", "_rx_p", "_met_p", "_rx_n", "_met_n")
drug_limpio = drug_pa

# Guardamos DRUG curado en Delta Lake
ruta_salida = f"{PLATA_PATH}/drug_curado"
drug_limpio.write \
    .format("delta")  \
    .options(**ejecucion.opciones_escritura()) \
    .mode("overwrite") \
    .option("overwriteSchema", "true") \
    .save(ruta_salida)

print(f"\nDRUG curado guardado en: {ruta_salida}")
print("\n=== SCHEMA DRUG CURADO ===")
drug_limpio.printSchema()

# Origen del principio activo (1.1), sobre lo ya escrito (versión fija, sin contar como entrada)
print("\nDistribución por origen del principio activo (todos los roles):")
ejecucion.leer_delta(spark, ruta_salida, anotar=False) \
    .groupBy("pa_origen").count().orderBy("pa_origen").show(truncate=False)

spark.stop()

























