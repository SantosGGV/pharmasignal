"""
desproporcion.py

Cálculo común de la tabla 2x2, del PRR, del ROR con su IC95, del χ² y del
criterio de señal (1.1, paso 7). Lo usan las dos tablas de oro que escribe
prr_ror.py, para que no haya una segunda implementación del criterio
(dictamen previo de la 1.1, D1):

- `senales_prr_ror`: una fila por (drugname_norm, pt_norm), como hasta la 1.0.
- `senales_principio_activo`: una fila por (unidad_tipo, unidad, rxcui_pa,
  pt_norm). La unidad es el principio activo RxNorm de nivel IN (o la
  combinación, con sus IN ordenados) si la fila lo tiene, y la grafía
  (`drugname_norm`) si no (D2). `unidad_tipo` separa las dos: `principio_activo`
  o `sin_pa` (sin principio activo, tanto `sin_pa` como `ambiguo` en
  `pa_origen`). Así una grafía sin emparejar que se llame igual que un principio
  activo no se funde con él. `rxcui_pa` (nulo en `sin_pa`) distingue dos
  principios activos con el mismo nombre y distinto RxCUI, que en RxNorm
  existen (revisión de método de la 1.1: «betamethasone», 1514 y 1007039, y
  «meningococcal group B vaccine», 1593128 y 1601401); `unidad` queda como el
  nombre legible. N es la misma en las dos tablas, porque cada fila PS da
  exactamente una unidad.

Métodos, según su definición publicada:

- PRR = [a / (a+b)] / [c / (c+d)]: Evans SJW, Waller PC, Davis S. Use of
  proportional reporting ratios (PRRs) for signal generation from spontaneous
  adverse drug reaction reports. Pharmacoepidemiol Drug Saf. 2001;10(6):483-6.
  Criterio de señal de ese artículo: PRR ≥ 2, a ≥ 3 y χ² ≥ 4.
- ROR = (a·d) / (b·c), con IC95 = exp(ln ROR ± 1,96·√(1/a + 1/b + 1/c + 1/d)):
  Rothman KJ, Lanes S, Sacks ST. The reporting odds ratio and its advantages
  over the proportional reporting ratio. Pharmacoepidemiol Drug Saf.
  2004;13(8):519-23.

- IC e IC025 del BCPNN (1.4): Bate A, Lindquist M, Edwards IR, Olsson S, Orre R,
  Lansner A, De Freitas RM. A Bayesian neural network method for adverse drug
  reaction signal generation. Eur J Clin Pharmacol. 1998;54(4):315-21 (origen
  del método y del IC); Norén GN, Bate A, Orre R, Edwards IR. Extending the
  methods used to screen the WHO drug safety database towards analysis of
  complex associations and improved accuracy for rare events. Stat Med.
  2006;25(21):3740-57 (intervalos de credibilidad más exactos); y Norén GN,
  Hopstadius J, Bate A. Shrinkage observed-to-expected ratios for robust and
  transparent large-scale pattern discovery. Stat Methods Med Res.
  2013;22(1):57-69, §3.1, ecuaciones 11-13, que es lo que se implementa, con
  α1 = α2 = ½ y sin estratificar:
    O = a real; E = (a + b)(a + c) / N con las casillas reales (antes de la
    corrección de 0,5; D4 del dictamen previo de la 1.4);
    IC = log2[(O + ½) / (E + ½)];
    IC025 = log2 G⁻¹(0,025; O + ½, E + ½) = IC − δ(O), con
    δ(O) = log2(O + ½) − log2 G⁻¹(0,025; O + ½, 1), G la gamma de escala inversa 1.
  δ solo depende de O: se calcula exacta en el driver para cada valor distinto
  de `a` y se une con broadcast. No se usa la aproximación de la ecuación 13,
  cuyo error llega a 0,049 en log2 (ADR 0103). `ic_significativo` = IC025 >
  [senal] ic025_umbral. Es un criterio aparte: no entra en `es_senal`. En los
  textos, «señal según criterio BCPNN (IC025 > 0)», nunca «confirmada»; es un
  límite de credibilidad bayesiano, no una significación frecuentista. Con
  a ≤ 2, IC025 no pasa de −0,267 aunque E sea nula, así que el filtro a ≥ 3 no
  deja fuera ninguna (D6, dictamen previo de la 1.4, §4.2).

La corrección (+0,5 en a, b y c; d = N − a − b − c + 0,5 con a, b y c ya
corregidas, es decir, d real − 1) y los umbrales son los de docs/criterio.md
(«Tabla 2x2 y corrección», «Señal global» y «Señal según criterio BCPNN»), con
su fallo conocido. Los umbrales salen de config.toml ([senal]) a través de
src/config.py.

Una señal estadística es una hipótesis de trabajo, no una prueba de causalidad,
y una tasa de notificación no es una incidencia. Agrupar por principio activo
cambia qué notificaciones se cuentan juntas, no lo que significa una señal.

Importar este módulo no arranca Spark.
"""

import math
import sys
from pathlib import Path
from statistics import NormalDist

from pyspark.sql.functions import (
    broadcast, coalesce, col, countDistinct, exp, lit, log, log2, sqrt, when
)

# Raíz del repositorio en el sys.path para importar la configuración común.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import config  # noqa: E402

# Claves de las dos tablas de oro (sin pt_norm, que va en las dos).
CLAVE_PRR = ["drugname_norm"]
# rxcui_pa es nulo en las unidades sin principio activo: los cruces por la clave
# se hacen con igualdad que admite nulos (calcular_senales).
CLAVE_PA = ["unidad_tipo", "unidad", "rxcui_pa"]

# Valores de unidad_tipo en senales_principio_activo (D2).
TIPO_PRINCIPIO_ACTIVO = "principio_activo"
TIPO_SIN_PA = "sin_pa"

# Columnas que escribe cada tabla después de su clave y de pt_norm. Las tres del BCPNN
# (1.4) van al final: las de antes no cambian (D5 del dictamen previo de la 1.4).
COLUMNAS_MEDIDAS = ["a", "b", "c", "d", "prr", "ror", "ror_ic_inf", "ror_ic_sup", "chi2",
                    "es_senal", "ror_significativo", "ic", "ic025", "ic_significativo"]

# Constantes del método BCPNN, no umbrales (D3 del dictamen previo de la 1.4): son la
# definición, como el 1,96 del ROR, y no van en config.toml para no invitar a ajustarlas.
# α1 = α2 = ½: Norén et al. (2013), §3.1, ecuaciones 11 y 12.
ALFA_BCPNN = 0.5
# Percentil de la posterior gamma del límite inferior (IC025): Norén et al. (2013), §3.1.
NIVEL_IC025 = 0.025

# Cálculo numérico de δ(a): precisión de la gamma regularizada y del cuantil, y tope de
# iteraciones. Si no converge, falla (§7, requisito 4, del dictamen previo de la 1.4).
_EPS = 2.0 ** -52
TOL_CUANTIL = 1e-13
ITER_MAX = 200


class NDistinta(Exception):
    """N de las dos tablas de oro distinta (H4 del dictamen previo de la 1.1)."""


class SinConvergencia(ArithmeticError):
    """El cálculo de δ(a) no converge: nunca se devuelve un valor sin converger."""


def _log_densidad_gamma(s, x):
    """ln de la densidad de la gamma de forma s y escala inversa 1 en x > 0."""
    return (s - 1.0) * math.log(x) - x - math.lgamma(s)


def gamma_inferior_regularizada(s, x):
    """P(s, x), la gamma incompleta inferior regularizada, en coma flotante doble.

    Serie si x < s + 1 y fracción continua (método de Lentz modificado) si no, como en
    Press WH, Teukolsky SA, Vetterling WT, Flannery BP. Numerical Recipes, 3.ª ed.,
    2007, §6.2. Lanza SinConvergencia si no converge en ITER_MAX + √s·ITER_MAX términos.
    """
    if s <= 0:
        raise ValueError(f"forma no positiva: {s}")
    if x <= 0:
        return 0.0
    prefactor = math.exp(s * math.log(x) - x - math.lgamma(s))
    # La serie necesita del orden de √s términos más cerca de la media: tope proporcional.
    tope = ITER_MAX * (1 + int(math.sqrt(s)))
    if x < s + 1.0:
        termino = suma = 1.0 / s
        ap = s
        for _ in range(tope):
            ap += 1.0
            termino *= x / ap
            suma += termino
            if abs(termino) < abs(suma) * _EPS:
                return suma * prefactor
        raise SinConvergencia(f"serie de P({s}, {x}) sin converger")
    diminuto = 1e-300
    b = x + 1.0 - s
    c = 1.0 / diminuto
    d = 1.0 / b
    h = d
    for i in range(1, tope + 1):
        an = -i * (i - s)
        b += 2.0
        d = an * d + b
        if abs(d) < diminuto:
            d = diminuto
        c = b + an / c
        if abs(c) < diminuto:
            c = diminuto
        d = 1.0 / d
        paso = d * c
        h *= paso
        if abs(paso - 1.0) < _EPS:
            # Q(s, x) = prefactor · h; P = 1 − Q.
            return 1.0 - prefactor * h
    raise SinConvergencia(f"fracción continua de P({s}, {x}) sin converger")


def cuantil_gamma(s, p):
    """G⁻¹(p; s, 1): el x con P(s, x) = p, por Newton con salvaguarda de bisección.

    Arranca de la aproximación de Wilson-Hilferty y mantiene un intervalo [bajo, alto]
    con P(bajo) < p < P(alto); si el paso de Newton se sale, biseca. Lanza
    SinConvergencia si en ITER_MAX iteraciones el paso relativo no baja de TOL_CUANTIL.
    """
    if not 0 < p < 1:
        raise ValueError(f"probabilidad fuera de (0, 1): {p}")
    z = NormalDist().inv_cdf(p)
    base = 1.0 - 1.0 / (9.0 * s) + z * math.sqrt(1.0 / (9.0 * s))
    alto = s + 10.0 * math.sqrt(s) + 10.0
    while gamma_inferior_regularizada(s, alto) < p:
        alto *= 2.0
    bajo = 0.0
    x = s * base ** 3 if base > 0 else alto / 2.0
    if not bajo < x < alto:
        x = (bajo + alto) / 2.0
    for _ in range(ITER_MAX):
        f = gamma_inferior_regularizada(s, x) - p
        if f < 0:
            bajo = x
        else:
            alto = x
        siguiente = x - f / math.exp(_log_densidad_gamma(s, x))
        if not bajo < siguiente < alto:
            siguiente = (bajo + alto) / 2.0
        if abs(siguiente - x) <= TOL_CUANTIL * x:
            return siguiente
        x = siguiente
    raise SinConvergencia(f"cuantil {p} de la gamma de forma {s} sin converger")


def delta_ic025(a):
    """δ(a) = log2(a + ½) − log2 G⁻¹(0,025; a + ½, 1), exacta (ADR 0103).

    IC025 = IC − δ(a) (Norén et al. 2013, §3.1): el parámetro de escala E + ½ sale del
    logaritmo, así que δ solo depende de la `a` real, que es un entero ≥ 0.
    """
    if isinstance(a, bool) or not isinstance(a, int) or a < 0:
        raise ValueError(f"a tiene que ser un entero no negativo: {a!r}")
    forma = a + ALFA_BCPNN
    return math.log2(forma / cuantil_gamma(forma, NIVEL_IC025))


def columnas_bcpnn(contingencia, N):
    """Añade ic, ic025 e ic_significativo a una tabla con `a`, `n_farmaco` y `n_reaccion`
    reales (enteros, antes de la corrección de 0,5).

    O = a real; E = n_farmaco · n_reaccion / N, en coma flotante doble;
    IC = log2[(O + ½) / (E + ½)]; IC025 = IC − δ(a), con δ calculada en el driver para
    cada valor distinto de `a` (una tabla pequeña: no pasa del número de valores distintos
    de a) y unida con broadcast, sin UDF; ic_significativo = IC025 > [senal] ic025_umbral.
    Bate et al. (1998), Norén et al. (2006) y Norén et al. (2013), §3.1, ec. 11-13.
    """
    valores = sorted(int(r["a"]) for r in contingencia.select("a").distinct().collect())
    deltas = [(a, delta_ic025(a)) for a in valores]
    a_max = valores[-1] if valores else "ninguna"
    print(f"BCPNN: δ(a) exacta para {len(valores):,} valores distintos de a (a máxima: {a_max})")
    tabla_delta = contingencia.sparkSession.createDataFrame(deltas, "a long, _delta_ic025 double")

    o = col("a").cast("double")
    e = col("n_farmaco").cast("double") * col("n_reaccion").cast("double") / lit(float(N))
    # Cruce por la izquierda: si faltara una δ, ic025 quedaría nulo y se vería (H2(c)),
    # en vez de perder la fila sin avisar.
    return contingencia \
        .join(broadcast(tabla_delta), on="a", how="left") \
        .withColumn("ic", log2((o + lit(ALFA_BCPNN)) / (e + lit(ALFA_BCPNN)))) \
        .withColumn("ic025", col("ic") - col("_delta_ic025")) \
        .withColumn("ic_significativo", col("ic025") > lit(config.SENAL_IC025_UMBRAL)) \
        .drop("_delta_ic025")


def con_unidad_pa(drug):
    """Añade unidad_tipo, unidad y rxcui_pa (el de la unidad) a drug_curado (D2 del
    dictamen previo de la 1.1).

    Con principio activo, la unidad es `principio_activo` y su RxCUI; sin él
    (`sin_pa` o `ambiguo`), la grafía `drugname_norm` y rxcui_pa nulo, aunque la
    fila trajera uno. `unidad` nunca queda nula, porque drugname_norm no lo es
    (regla 7 de curar_drug.py).
    """
    tiene_pa = col("principio_activo").isNotNull()
    return drug \
        .withColumn("unidad_tipo",
                    when(tiene_pa, lit(TIPO_PRINCIPIO_ACTIVO)).otherwise(lit(TIPO_SIN_PA))) \
        .withColumn("unidad", coalesce(col("principio_activo"), col("drugname_norm"))) \
        .withColumn("rxcui_pa", when(tiene_pa, col("rxcui_pa")))


def pares_por_caso(drug, reac, clave):
    """(primaryid, *clave, pt_norm) distintos, solo con el fármaco sospechoso principal.

    Al ser distintos por reporte, un reporte con dos filas PS que dan la misma
    clave (dos productos con el mismo principio activo) cuenta una vez
    (amenaza 5 del dictamen previo de la 1.1).
    """
    # Trabajamos únicamente con el fármaco sospechoso primario (PS),
    # que es el que la notificación señala como causa probable del evento.
    # Incluir fármacos concomitantes introduciría ruido en la señal.
    drug_ps = drug.filter(col("rol") == "PS") \
        .select("primaryid", *clave) \
        .distinct()

    reac_pt = reac.select("primaryid", "pt_norm").distinct()

    # Cada par fármaco-reacción representa una combinación observada
    # en un reporte concreto. Se eliminan duplicados dentro del mismo
    # reporte para no inflar el conteo.
    return drug_ps.join(reac_pt, on="primaryid", how="inner") \
        .select("primaryid", *clave, "pt_norm") \
        .distinct()


def contar_n(pares):
    """N = número total de reportes en la base analítica (los que forman al menos un par)."""
    return pares.select("primaryid").distinct().count()


def comprobar_n(n_prr, n_pa):
    """Falla si N no es la misma en las dos tablas de oro (H4: el denominador no cambia)."""
    if n_prr != n_pa:
        raise NDistinta(f"N distinta entre senales_prr_ror ({n_prr:,}) y "
                        f"senales_principio_activo ({n_pa:,})")


def calcular_senales(pares, clave, N):
    """Tabla 2x2 corregida, PRR, ROR con su IC95, χ², criterio de señal e IC e IC025 del
    BCPNN (columnas_bcpnn, con las casillas reales) por (clave, pt_norm).

    `pares` son los de pares_por_caso con la misma clave y N, el de contar_n.
    Devuelve las columnas clave + pt_norm + COLUMNAS_MEDIDAS, solo de las
    combinaciones con a ≥ [senal] casos_min.
    """
    clave = list(clave)

    # a = reportes con el fármaco D y la reacción R
    conteo_a = pares.groupBy(*clave, "pt_norm") \
        .agg(countDistinct("primaryid").alias("a"))

    # n_farmaco = total de reportes que contienen el fármaco D  (= a + b)
    # La clave se renombra para cruzarla con igualdad que admite nulos (<=>):
    # rxcui_pa es nulo en las unidades sin principio activo.
    n_farmaco = pares.groupBy(*clave) \
        .agg(countDistinct("primaryid").alias("n_farmaco")) \
        .select(*[col(k).alias(f"_nf_{k}") for k in clave], "n_farmaco")
    misma_clave = [col(k).eqNullSafe(col(f"_nf_{k}")) for k in clave]

    # n_reaccion = total de reportes que contienen la reacción R  (= a + c)
    n_reaccion = pares.groupBy("pt_norm") \
        .agg(countDistinct("primaryid").alias("n_reaccion"))

    # Unimos los marginales al conteo de la celda 'a' y derivamos
    # el resto de celdas de la tabla de contingencia.
    contingencia = conteo_a \
        .join(broadcast(n_farmaco), on=misma_clave, how="inner") \
        .drop(*[f"_nf_{k}" for k in clave]) \
        .join(broadcast(n_reaccion), on="pt_norm", how="inner") \
        .withColumn("b", col("n_farmaco") - col("a")) \
        .withColumn("c", col("n_reaccion") - col("a"))

    # Filtramos las combinaciones que no alcanzan el mínimo de casos.
    # Con menos de 3 casos la estimación es demasiado inestable
    # para considerarse una señal.
    contingencia = contingencia.filter(col("a") >= config.SENAL_CASOS_MIN)

    # IC e IC025 del BCPNN (1.4), con las casillas reales: van antes de la corrección,
    # que reescribe `a` con a + 0,5 (D4 del dictamen previo de la 1.4).
    contingencia = columnas_bcpnn(contingencia, N)

    # Corrección de continuidad
    # Las celdas b o c podrían ser cero cuando un fármaco solo se asocia
    # a una reacción, o una reacción solo aparece con un fármaco. En esos
    # casos el ROR es indefinido. La corrección realizada consiste en sumar 0,5
    # a las celdas a, b y c. La celda d se calcula después restando esas celdas ya
    # corregidas y sumando 0,5, así que queda en d real - 1 (fallo conocido, ver
    # docs/criterio.md). Esto permite estabilizar la estimación sin alterar de
    # una forma apreciable los resultados con conteos elevados.
    contingencia = contingencia \
        .withColumn("a", col("a").cast("double") + lit(0.5)) \
        .withColumn("b", col("b").cast("double") + lit(0.5)) \
        .withColumn("c", col("c").cast("double") + lit(0.5)) \
        .withColumn("d",
            lit(float(N)) - col("a") - col("b") - col("c") + lit(0.5)
        )

    # PRR = [a / (a+b)] / [c / (c+d)]
    senales = contingencia \
        .withColumn("prr",
            (col("a") / (col("a") + col("b"))) /
            (col("c") / (col("c") + col("d")))
        )

    # ROR = (a * d) / (b * c)
    senales = senales.withColumn("ror",
        (col("a") * col("d")) / (col("b") * col("c"))
    )

    # Error estándar del logaritmo del ROR:
    senales = senales.withColumn("se_ln_ror",
        sqrt(
            (lit(1.0) / col("a")) + (lit(1.0) / col("b")) +
            (lit(1.0) / col("c")) + (lit(1.0) / col("d"))
        )
    )

    # Intervalo de confianza al 95% del ROR:
    senales = senales \
        .withColumn("ror_ic_inf",
            exp(log(col("ror")) - lit(1.96) * col("se_ln_ror"))) \
        .withColumn("ror_ic_sup",
            exp(log(col("ror")) + lit(1.96) * col("se_ln_ror")))

    # Chi-cuadrado de la tabla 2x2:
    senales = senales.withColumn("chi2",
        (lit(float(N)) *
            ((col("a") * col("d")) - (col("b") * col("c"))) *
            ((col("a") * col("d")) - (col("b") * col("c")))
        ) / (
            (col("a") + col("b")) * (col("c") + col("d")) *
            (col("a") + col("c")) * (col("b") + col("d"))
        )
    )

    # Criterio de señal:
    # PRR >= 2 AND a >= 3 AND chi2 >= 4
    # Adicionalmente se marca si el límite inferior del IC95 del ROR supera 1.
    senales = senales \
        .withColumn("es_senal",
            (col("prr") >= config.SENAL_PRR_MIN) &
            (col("a") >= config.SENAL_CASOS_MIN) &
            (col("chi2") >= config.SENAL_CHI2_MIN)
        ) \
        .withColumn("ror_significativo",
            col("ror_ic_inf") > lit(config.SENAL_ROR_IC_INF_UMBRAL))

    return senales.select(*clave, "pt_norm", *COLUMNAS_MEDIDAS)
