"""
medir_duplicados.py

Candidatos a duplicado entre remitentes distintos, por reglas (tarea 1.7). La
tarea mide: no borra casos ni cambia tablas, criterio ni cifras de señales.

Lee demo_curado, drug_curado y reac_curado de plata y escribe en [rutas]
revision (datos de casos: no se versionan) las tablas duplicados_pares,
duplicados_sobrantes y duplicados_muestra, y resumen_<ejecucion>.json, con
recuentos sin identificadores. El resumen se escribe el último.

Solo con el lanzador: python src/lanzador.py --solo duplicados

Son candidatos, no duplicados, hasta que haya etiquetas. Hasta entonces no se
enseñan λ ni las cifras por estrato: la salida de este script solo da |E|, los
casos afectados por los bloques y N1 + N2. Una señal no es una prueba de
causalidad y una tasa de notificación no es una incidencia.

Códigos de salida: 0 bien; 4 si los casos afectados por partir o excluir bloques
pasan del tope del dictamen (solo se escribe el resumen con ese recuento); 5 si
la revisión ya ha empezado (copia versionada de las etiquetas, o fichas.html o
etiquetas.tsv con contenido) y la muestra no se puede regenerar (no se escribe
nada).
"""

import json
import sys
from pathlib import Path

from delta import configure_spark_with_delta_pip
from pyspark import StorageLevel
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

# Raíz del repositorio en el sys.path para importar la configuración común.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import config
from src import sello
from src.curacion import duplicados_reglas as reglas

SALIDA_BLOQUES = 4
SALIDA_ETIQUETAS = 5
PAIS_US = "US"


def crear_spark():
    builder = SparkSession.builder \
        .appName("PharmaSignal-Duplicados") \
        .master("local[*]") \
        .config("spark.driver.memory", config.CURACION_DUPLICADOS_TECNICO_MEMORIA_DRIVER) \
        .config("spark.sql.shuffle.partitions",
                config.CURACION_DUPLICADOS_TECNICO_PARTICIONES_SHUFFLE) \
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension") \
        .config("spark.sql.catalog.spark_catalog",
                "org.apache.spark.sql.delta.catalog.DeltaCatalog")
    spark = configure_spark_with_delta_pip(builder).getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def cargar_casos(spark, ejecucion):
    """(n_total, total por país, E). E queda persistido."""
    plata = config.RUTAS_PLATA
    casos = reglas.casos_normalizados(ejecucion.leer_delta(spark, f"{plata}/demo_curado")) \
        .persist(StorageLevel.DISK_ONLY)
    total_pais = {f["pais"]: f["count"] for f in casos.groupBy("pais").count().collect()}
    n_total = sum(total_pais.values())
    farmacos = reglas.conjuntos(ejecucion.leer_delta(spark, f"{plata}/drug_curado"),
                                "rxcui_pa", "farmacos")
    reacciones = reglas.conjuntos(ejecucion.leer_delta(spark, f"{plata}/reac_curado"),
                                  "pt_norm", "reacciones")
    casos_e = reglas.evaluables(casos, farmacos, reacciones).persist(StorageLevel.MEMORY_AND_DISK)
    unicos = casos_e.agg(F.count("*").alias("n"), F.countDistinct("caso").alias("casos"),
                         F.countDistinct("primaryid").alias("primaryids")).first()
    if not unicos["n"] == unicos["casos"] == unicos["primaryids"]:
        raise ValueError("demo_curado: caseid o primaryid no numéricos o repetidos en E")
    casos.unpersist()
    return n_total, total_pais, casos_e


def preparar_bloques(casos_e, n_e):
    """(tabla larga marcada y persistida, recuento de bloques)."""
    larga = reglas.tabla_larga(casos_e)
    grandes = reglas.bloques_grandes(larga).persist(StorageLevel.MEMORY_AND_DISK)
    excluidos = reglas.subbloques_excluidos(larga, grandes).persist(StorageLevel.MEMORY_AND_DISK)
    marcada = reglas.marcar_bloques(larga, grandes, excluidos).persist(StorageLevel.DISK_ONLY)
    casos = reglas.afectados(marcada)

    def cuantos(df, columna):
        return df.where(F.col(columna)).count()

    bloques = {
        "max_casos": config.CURACION_DUPLICADOS_BLOQUE_MAX_CASOS,
        "partidos_dia": cuantos(grandes, "partido_dia"),
        "partidos_ventana": cuantos(grandes, "partido_ventana"),
        "subbloques_excluidos_dia": cuantos(excluidos, "excluido_dia"),
        "subbloques_excluidos_ventana": cuantos(excluidos, "excluido_ventana"),
        **{f"casos_afectados_{g}": casos[g]
           for g in (*reglas.GRUPOS_AFECTADOS, "partir", "excluir", "union_cuatro")},
        "afectados_union_cuatro_prop": casos["union_cuatro"] / n_e if n_e else 0.0,
        # La unión que decide el tope: sin partir_ventana (anexo A2).
        "casos_afectados": casos["union_tope"],
        "afectados_prop": casos["union_tope"] / n_e if n_e else 0.0,
        "afectados_max_prop": config.CURACION_DUPLICADOS_BLOQUE_AFECTADOS_MAX_PROP,
    }
    return marcada, bloques


def contar_diferencias(pares_obs, marcada, casos_e):
    """{regla: {d: pares}}: M(d) observado y con cada desfase."""
    m = {reglas.ESTRICTA: {}, reglas.RELAJADA: {}}
    for fila in pares_obs.groupBy("regla", "dif_fecha_dias").count().collect():
        m[fila["regla"]][fila["dif_fecha_dias"]] = fila["count"]
    for centro in config.CURACION_DUPLICADOS_DESPLAZAMIENTOS_DIAS:
        azar = reglas.evaluar(reglas.cruzar(marcada, centro), casos_e, centro)
        # M(d) es la diferencia real de fechas: el desfase más o menos la que queda.
        for fila in azar.groupBy("regla", (F.col("dia_b") - F.col("dia_a")).alias("d")) \
                .count().collect():
            m[fila["regla"]][fila["d"]] = fila["count"]
    return m


def buscar_casi(casos_e, marcada, sobr, n_e, cupo, semilla):
    """Recorre E por el orden de la muestra, por lotes, hasta reunir «cupo» casos con
    casi-candidato. Ningún sobrante (S1 o S2) puede ser el caso posterior (anexo A1);
    sí el precedente."""
    orden = F.sha2(F.concat_ws("|", F.lit(semilla), F.col("caseid")), 256)
    tamano = config.CURACION_DUPLICADOS_TECNICO_CASI_LOTE
    while True:
        lote = casos_e.select("caso", "caseid", orden.alias("h")).orderBy("h").limit(tamano) \
            .join(sobr.select("caseid"), "caseid", "left_anti").persist()
        difundir = tamano <= config.CURACION_DUPLICADOS_TECNICO_CASI_LOTE
        encontrados = reglas.casi_candidatos(lote, marcada, casos_e, difundir) \
            .join(lote.select("caseid", "h"), "caseid") \
            .orderBy("h").limit(cupo).collect()
        lote.unpersist()
        if len(encontrados) >= cupo or tamano >= n_e:
            return [{**f.asDict(), "estrato": reglas.CASI} for f in encontrados]
        tamano *= 10


def muestra_sobrantes(sobr, estrato, cupo, semilla):
    orden = F.sha2(F.concat_ws("|", F.lit(semilla), F.col("caseid")), 256)
    filas = sobr.where(F.col("estrato") == estrato).orderBy(orden).limit(cupo).collect()
    return [f.asDict() for f in filas]


def desglose(sobr, casos_e, columna):
    """{valor de la columna: n_evaluables, n1 y n2}."""
    total = {f[columna]: {"n_evaluables": f["count"], "n1": 0, "n2": 0}
             for f in casos_e.groupBy(columna).count().collect()}
    cruce = sobr.join(casos_e.select("caseid", columna), "caseid")
    for f in cruce.groupBy(columna, "estrato").count().collect():
        total[f[columna]]["n1" if f["estrato"] == reglas.ESTRICTA else "n2"] = f["count"]
    return total


def picos(pares_obs, casos_e):
    """Pares observados con alguna de las dos fechas en 1 de enero o en día 1 de mes."""
    fecha = F.date_add(F.lit("1970-01-01").cast("date"), F.col("dia"))
    marcas = casos_e.select("caseid", ((F.month(fecha) == 1) & (F.dayofmonth(fecha) == 1))
                            .alias("enero"), (F.dayofmonth(fecha) == 1).alias("uno"))
    x = pares_obs.join(marcas, "caseid").join(
        marcas.select(F.col("caseid").alias("caseid_precedente"), F.col("enero").alias("enero_p"),
                      F.col("uno").alias("uno_p")), "caseid_precedente")
    salida = {r: {"pares": 0, "uno_enero": 0, "dia_1": 0} for r in (reglas.ESTRICTA, reglas.RELAJADA)}
    for f in x.groupBy("regla").agg(
            F.count("*").alias("pares"),
            F.sum((F.col("enero") | F.col("enero_p")).cast("int")).alias("uno_enero"),
            F.sum((F.col("uno") | F.col("uno_p")).cast("int")).alias("dia_1")).collect():
        salida[f["regla"]] = {k: f[k] for k in ("pares", "uno_enero", "dia_1")}
    return salida


def escribir_resumen(ejecucion, resumen):
    carpeta = Path(config.RUTAS_REVISION)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"resumen_{ejecucion.ejecucion}.json"
    ruta.write_text(json.dumps(resumen, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                    encoding="utf-8")
    print(f"Resumen en {ruta}")


def main():
    # Sello de la ejecución (0.4): sin el lanzador, el script no escribe nada.
    ejecucion = sello.Ejecucion.desde_lanzador(__file__)
    revision = config.RUTAS_REVISION
    reglas.preparar_carpeta(revision)
    hechos = reglas.revision_empezada(revision, config.RAIZ_REPO)
    if hechos:
        print(f"Error: la revisión ya ha empezado ({', '.join(str(r) for r in hechos)}). La muestra "
              "no se regenera: no se escribe nada.", file=sys.stderr)
        return SALIDA_ETIQUETAS
    reglas.comprobar_supuestos()
    spark = crear_spark()

    def escribir(df, nombre):
        """Escribe la tabla sellada y la devuelve leída en la versión escrita."""
        ruta = f"{revision}/{nombre}"
        df.write \
            .format("delta") \
            .options(**ejecucion.opciones_escritura()) \
            .mode("overwrite") \
            .option("overwriteSchema", "true") \
            .save(ruta)
        return ejecucion.leer_delta(spark, ruta, anotar=False)

    n_total, total_pais, casos_e = cargar_casos(spark, ejecucion)
    n_e = casos_e.count()
    print(f"Casos: {n_total:,}; evaluables (E): {n_e:,}", flush=True)

    marcada, bloques = preparar_bloques(casos_e, n_e)
    resumen = {"ejecucion": ejecucion.ejecucion, "n_total": n_total, "n_evaluables": n_e,
               "bloques": bloques}
    print(f"Casos afectados por partir o excluir bloques: {bloques['casos_afectados']:,} "
          f"({bloques['afectados_prop']:.3%} de E)", flush=True)
    if bloques["afectados_prop"] > config.CURACION_DUPLICADOS_BLOQUE_AFECTADOS_MAX_PROP:
        escribir_resumen(ejecucion, resumen)
        print("Error: los casos afectados pasan del tope del dictamen (§3). Se para aquí y vuelve "
              "al científico; las tablas de duplicados no se han escrito.", file=sys.stderr)
        spark.stop()
        return SALIDA_BLOQUES

    pares = reglas.orientar(reglas.evaluar(reglas.cruzar(marcada), casos_e))
    pares = escribir(pares, "duplicados_pares")
    sobr = escribir(reglas.sobrantes(pares, casos_e), "duplicados_sobrantes")

    por_estrato = {f["estrato"]: f["count"] for f in sobr.groupBy("estrato").count().collect()}
    n1, n2 = por_estrato.get(reglas.ESTRICTA, 0), por_estrato.get(reglas.RELAJADA, 0)
    print(f"Candidatos sobrantes (N1 + N2): {n1 + n2:,}", flush=True)

    # Orden inverso (§2): sobran los que tienen un candidato posterior.
    inverso = pares.groupBy("caseid_precedente") \
        .agg(F.min("regla").alias("estrato")).groupBy("estrato").count().collect()
    inverso = {f["estrato"]: f["count"] for f in inverso}

    m = contar_diferencias(pares, marcada, casos_e)
    desplazamientos = config.CURACION_DUPLICADOS_DESPLAZAMIENTOS_DIAS
    ventana = config.CURACION_DUPLICADOS_FECHA_DIF_MAX_DIAS_RELAJADA

    semilla = config.CURACION_DUPLICADOS_SEMILLA
    q1, q2 = reglas.reparto_cupos(n1, n2, config.CURACION_DUPLICADOS_MUESTRA_ESTRICTA,
                                  config.CURACION_DUPLICADOS_MUESTRA_RELAJADA)
    filas = muestra_sobrantes(sobr, reglas.ESTRICTA, q1, semilla)
    filas += muestra_sobrantes(sobr, reglas.RELAJADA, q2, semilla)
    filas += buscar_casi(casos_e, marcada, sobr, n_e, config.CURACION_DUPLICADOS_MUESTRA_CASI, semilla)
    filas = reglas.numerar_fichas(filas, semilla)
    esquema = ("ficha int, estrato string, caseid string, primaryid string, "
               "caseid_precedente string, primaryid_precedente string")
    escribir(spark.createDataFrame(
        [tuple(f[c] for c in reglas.COLUMNAS_MUESTRA) for f in filas], esquema),
        "duplicados_muestra")
    print("Muestra escrita", flush=True)

    por_pais = desglose(sobr, casos_e, "pais")
    lit = casos_e.where(F.col("con_lit_ref")).select("caseid")
    lit_estrato = {f["estrato"]: f["count"]
                   for f in sobr.join(lit, "caseid").groupBy("estrato").count().collect()}
    resumen.update({
        "n1": n1,
        "n2": n2,
        "recuento_orden_inverso": {"n1": inverso.get(reglas.ESTRICTA, 0),
                                   "n2": inverso.get(reglas.RELAJADA, 0)},
        "cambio_orden_inverso": reglas.cambios_orden_inverso(
            (n1, n2), (inverso.get(reglas.ESTRICTA, 0), inverso.get(reglas.RELAJADA, 0)),
            config.CURACION_DUPLICADOS_ORDEN_INVERSO_CAMBIO_MAX),
        "pares_eu_eu": pares.where(F.col("marca_eu_eu")).count(),
        "pares_por_diferencia": {
            str(d): {r: m[r].get(d, 0) for r in (reglas.ESTRICTA, reglas.RELAJADA)}
            for d in reglas.diferencias_con_azar()},
        "lambda_s1": reglas.proporcion_azar(m[reglas.ESTRICTA], desplazamientos, ventana),
        "lambda_s2": reglas.proporcion_azar(m[reglas.RELAJADA], desplazamientos, ventana),
        "picos": picos(pares, casos_e),
        "por_anio": desglose(sobr, casos_e, "anio_init"),
        "por_pais": {
            pais: {"n_total": total_pais.get(pais, 0), **cifras}
            for pais, cifras in por_pais.items()
            if cifras["n_evaluables"] >= config.CURACION_DUPLICADOS_PAIS_MIN_CASOS_EVALUABLES},
        "n1_pais_us": por_pais.get(PAIS_US, {}).get("n1", 0),
        "init_fda_dt_nulas": casos_e.where(F.col("anio_init") == reglas.ANIO_SIN_FECHA).count(),
        "con_lit_ref": {"evaluables": lit.count(),
                        "n1": lit_estrato.get(reglas.ESTRICTA, 0),
                        "n2": lit_estrato.get(reglas.RELAJADA, 0)},
        "muestra_sha256": reglas.huella_muestra(filas),
    })
    escribir_resumen(ejecucion, resumen)
    spark.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
