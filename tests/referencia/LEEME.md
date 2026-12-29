# Prueba de referencia · muestra sintética (tarea 0.5)

**Los datos de esta carpeta son sintéticos.** Fármacos, reacciones, indicaciones y casos son inventados: no hay ningún caso real ni ningún término de MedDRA. Solo las cabeceras vienen de la FDA: son los nombres de campo de sus extractos públicos de FAERS. El resto es inventado. Las «señales» de la muestra son artefactos de su diseño y no significan nada clínico. **Una señal es una hipótesis de trabajo, no una prueba de causalidad.**

## Alcance

La prueba comprueba que, sobre una muestra sintética, ingesta, curación y `prr_ror.py` dan las cifras calculadas a mano según este documento. No valida el criterio, no protege las cifras reales y no dice nada de causalidad. Desde la 1.1 cubre también la normalización de `drugname` corregida (R2, R5 y R6), `prod_ai_norm` (R8) y la cascada por principio activo (PA1–PA4) con un diccionario de equivalencias sintético y, desde el paso 7, la tabla de oro por principio activo (PA5); agrupar por principio activo tampoco dice nada de causalidad.

Se ejecutan, con el lanzador y sobre una base temporal: `ingesta_faers.py`; `curar_demo.py`, `curar_drug.py`, `curar_reac.py`, `curar_outc.py`, `curar_indi.py`, `curar_ther.py`, `curar_rpsr.py` y `curar_geografia.py`, en ese orden; y `prr_ror.py` (con `desproporcion.py`, que escribe `senales_prr_ror` y `senales_principio_activo`). Lo que queda fuera y su motivo está en `[[referencia.fuera]]` de `config.toml`.

### Lo que no cubre

1. **Scripts fuera del alcance:** `validar_curacion.py`; la construcción del diccionario de equivalencias (`src/ingesta/fuentes/rxnav.py` y `rxnorm.py`, que preguntan a RxNav: la muestra trae el diccionario ya hecho, así que la prueba no ve si la cascada de construcción, las palabras de forma o la búsqueda de RxNav están bien, solo cómo la curación usa el resultado); `analisis_geografico.py` (con el umbral de a ≥ 5 en España, la falta de ROR, el N distinto y la divergencia); `analisis_temporal.py`, `familias.py` y los dos `analisis_explorador*.py`; `validar_senales.py`; `traducir_terminos.py` y `trad_terminos`; los listados de consola, entre ellos el filtro de triviales con `a + b ≥ 200` sobre valores corregidos; la interfaz, con el respaldo de 20 casos y `consultas_explorador.py`.
2. **Copias de la fórmula:** `medir_escalabilidad.py` tiene la suya. Si la 1.4 corrige `desproporcion.py` y olvida esa copia, esta prueba no lo verá.
3. **Escala:** particiones, *broadcast*, memoria, rendimiento y el orden no determinista que solo aparece con muchos datos.
4. **Datos reales:** los duplicados entre `caseid` distintos (1.7 y 1.8), los caracteres no ASCII (y con ellos los espacios Unicode, que `\s` de Java no trata como espacio y Python sí), la comilla doble al principio de un campo (Spark la toma como campo entrecomillado; la muestra solo usa la simple en `prod_ai`), las barras invertidas fuera de `prod_ai`, los tabuladores fuera del único `drugname` que empieza por uno (1.1), los sinónimos y marcas reales de un fármaco (la muestra usa un diccionario sintético, no RxNorm), un `drugname_norm` con comillas de borde o de más de 200 caracteres (la clave de la búsqueda sería otra), un `prod_ai` con caracteres de control, las versiones de MedDRA y los trimestres de 2026. Tampoco ids de eliminados no numéricos o de más de 9 cifras (el dictamen de la 1.0 los guarda con `valido = false` y los hace fallo de un control; la muestra no tiene ninguno), un empate dentro del mismo trimestre y `primaryid` (el hash de la fila no se ejercita), ni valores no numéricos en `age`, `caseversion` o `primaryid`.
5. **Cambios menores que la resolución declarada** de cada umbral (abajo) y el cambio de ≥ por > en PRR, χ² y ROR: un PRR exactamente igual a 2 es imposible con esta corrección, y en χ² y en el IC la igualdad exacta no se puede fijar en coma flotante. El operador solo se prueba en a ≥ 3.
6. **La validez del método:** sensibilidad y especificidad frente a una referencia (1.9 y 1.10) y los sesgos de notificación (infranotificación, notoriedad, enmascaramiento, sesgo por indicación, notificación estimulada y el subconjunto filtrado de España), que una prueba de software con datos sintéticos no puede medir.
7. **Las cifras reales** (868.093 combinaciones, 460.897 señales según el criterio PRR, 459.213 confirmadas y N): las protegen `git diff main`, las versiones Delta y `scripts/comparar_tablas.py`, no esta prueba.

## Ficheros

- `generar_muestra.py`: genera la muestra con la biblioteca estándar, de forma determinista y sin leer `data/raw`. Antes de escribir comprueba el diseño (abajo) con aritmética exacta y falla si no se cumple. Se ejecuta con `python tests/referencia/generar_muestra.py`.
- `muestra/faers_ascii_2025q{2,3}/ASCII/{DEMO,DRUG,REAC,OUTC,INDI,THER,RPSR}25Q{2,3}.txt`: la muestra. Ningún fichero pasa de 1024 KB.
- `calcular_esperado.py`: calcula `esperado.json` con la biblioteca estándar, sin importar `src/`, `pyspark`, `scripts/` ni el generador. Lee la muestra partiendo por `$`, aplica la especificación de plata de este documento y la fórmula de `docs/criterio.md` con los umbrales de su tabla `criterio:valores`. `Fraction` en conteos, PRR, ROR y χ² y `Decimal` a 50 cifras en el IC; pasa a float solo al escribir. Antes de devolver nada contrasta N y cada fila con la tabla de diseño de abajo y, desde la 1.1, las filas de principio activo con la tabla «Casos de principio activo». Lee el diccionario de `muestra/rxnorm/` partiendo por tabulador y calcula la huella con `hashlib`, sin `src/ingesta/fuentes`. Se ejecuta con `python tests/referencia/calcular_esperado.py`; con `--d-corregida` imprime el resultado con d real + 0,5 y no escribe.
- `calculo_independiente.py`: segundo cálculo, en pandas y en coma flotante, escrito aparte del esperado y sin importar `src/`, `pyspark`, `scripts/`, el generador ni `calcular_esperado.py`. Lee con `read_csv(sep="$", dtype=str, keep_default_na=False)` y convierte a mano solo el campo vacío en nulo, como Spark (la muestra tiene el país «NA»). `calcular(muestra, **reglas)` devuelve la estructura de `esperado.json` sin sus textos; cada regla es un argumento, que es lo que usan las mutaciones (abajo).
- `esperado.json`: umbrales de `[senal]` y `trimestres_recodificados`; filas de bronce; agregados de plata (filas, `primaryid` distintos, roles, `drugname_norm`, `pt_norm`, sexo, edad, países, `nivel_geografico`, `geo_analizable` y las tablas de desenlace, indicación, terapia y fuente); oro con N, combinaciones, señales según el criterio PRR, ROR significativos, los dos a la vez, señales según el criterio BCPNN (`ic_significativas`, 1.4), su cruce con el criterio PRR (`cruce_ic_prr`) y cada fila, con `ic`, `ic025` e `ic_significativo` desde la 1.4; los eliminados (`bronce.deleted` y `eliminados`: líneas con id, líneas vacías descartadas, `caseid` distintos, con y sin `DEMO`, reaparecidos, filas de `DEMO` y casos excluidos, y los casos de antes y de después de excluir; 1.0), en `drug_curado` (1.1) las distribuciones de `prod_ai_norm`, `rxcui_pa`, `principio_activo` y `pa_origen` y `pa_casos` (las filas de la tabla de principio activo), las edades `HR` convertidas y con unidad nula (1.0), el interruptor `d_corregida` (falso) y `fallos_fijados`: cada fallo conocido de `docs/criterio.md` que el esperado reproduce, con su regla, el inicio literal de su fila en «Fallos conocidos», su tarea destino y lo que deja en la muestra.
- `muestra/faers_ascii_2025q2/DELETED/DELETE25Q2.txt` y `muestra/faers_ascii_2025q3/Deleted/ADR25Q3DeletedCases.txt` (1.0): las listas de casos eliminados, solo con cifras, espacios y tabuladores. Un solo `caseid` repite `caseversion` entre trimestres, a propósito (el empate).
- `muestra/rxnorm/` (1.1): diccionario de equivalencias sintético, con el formato de `data/diccionarios/rxnorm/` (16 `equivalencias_<h>.tsv` con la huella sha256 de la clave, `unidades.tsv` y `meta.json`, versión `sintetica`). Lo escribe el generador desde `DICCIONARIO` y `UNIDADES`; `tests/test_referencia.py` comprueba que pasa `equivalencias.verificar` y que es byte a byte lo que escribe `equivalencias.escribir`. Los principios activos y los RxCUI (99000x) son inventados. La prueba de extremo a extremo no lo copia a raw: apunta `PHARMASIGNAL_EQUIVALENCIAS` a esta carpeta.
- `.gitattributes`: `muestra/** -text`, para que git no pase el CRLF de DRUG a LF (el `.gitattributes` de la raíz normaliza todo a LF).
- `tests/test_referencia.py`: la muestra coincide byte a byte con el generador, es solo ASCII con nombres inventados, (`caseid`, `caseversion`) no se repite en DEMO entre trimestres, git no normaliza sus fines de línea, el generador y `calcular_esperado.py` solo importan la biblioteca estándar, el esperado se regenera igual y registra los umbrales de `config.toml`, cada fallo fijado tiene su fila en «Fallos conocidos» y las medidas cuadran con valores calculados a mano (a pequeño, b = 0, c = 0 y una tabla muy desequilibrada); el cálculo en pandas da el esperado (enteros, booleanos y textos exactos y float con `referencia.rtol`), cada mutación mueve su cifra y ninguno de los tres oráculos importa el pipeline (`ast`). Desde la 1.1, además: R2–R6 y R8 con valores a mano en los dos oráculos (casos límite del dictamen e idempotencia), el diccionario de la muestra es byte a byte el de `equivalencias.escribir` y pasa `equivalencias.verificar`, las constantes a mano (200 caracteres, huella de 16 y `tablet`) son las de `[rxnorm]`, y el arnés no copia el diccionario a raw.

## Formato

- Cabeceras copiadas una vez con `head -n 1` de `data/raw/faers_ascii_2025q2` y `2025q3`, en solo lectura. Son iguales en los dos trimestres.
- Las listas de eliminados (1.0) no llevan cabecera: un id por línea. La de 2025q2 va con CRLF y la de 2025q3 con LF; ninguna lleva BOM.
- Separador `$`, sin `$` al final de la línea (el último campo puede ir vacío). Fin de línea CRLF en DRUG y LF en las otras seis tablas, como en los ficheros reales de esos dos trimestres. Sin BOM y con salto de línea al final.
- `primaryid` = `caseid` + `caseversion`, con `caseid` de 8 cifras que empieza por 9.
- Contenido solo ASCII imprimible: fármacos «FARMACO …», reacciones «REACCION …», indicaciones «INDICACION …». Los códigos de OUTC, RPSR, rol, sexo, unidad de edad y país son los códigos de FAERS.

## Especificación de plata

Una línea por regla, con su origen en el commit `d8f2a9d`. Las de ingesta describen lo que hace Spark con las opciones de `ingesta_faers.py` y sus valores por defecto. «Recortar» es quitar espacios de los extremos; «nulo» es un campo vacío en el ASCII.

| Id | Regla | Origen |
| --- | --- | --- |
| I1 | Se leen los ficheros `faers_ascii_*/ASCII/<TABLA>*.txt`, ordenados por nombre | `src/ingesta/ingesta_faers.py:53-61`, `:69-71` |
| I2 | Cabecera en la primera línea y separador `$`. Todo se lee como texto, sin inferir tipos. Un campo vacío es nulo; uno de solo espacios se queda tal cual (no es nulo). LF y CRLF valen como fin de línea | `src/ingesta/ingesta_faers.py:90-93` |
| I3 | `trimestre` es el nombre de la carpeta sin `faers_ascii_` (`2025q2`, `2025q3`) | `src/ingesta/ingesta_faers.py:87`, `:96` |
| I4 | Los trimestres se unen por nombre de columna | `src/ingesta/ingesta_faers.py:105-107` |
| E1 | **1.0.** Casos eliminados: las líneas de `faers_ascii_*/{Deleted,DELETED}/` (un fichero por trimestre, con el nombre `DELETE<AA>Q<n>.txt`, `<AA>Q<n>DeletedCases.txt` o `ADR<AA>Q<n>DeletedCases.txt`) dan los `caseid` eliminados. Por línea: se recortan espacio, tabulador y `\r`, se descartan las vacías (se cuentan) y se compara por cadena, sin ceros a la izquierda. Un `caseid` eliminado sale de `demo_curado` en todas sus versiones y trimestres, **antes** de deduplicar, y sus filas hijas salen por A1. Los «reaparecidos» (su `DEMO` más reciente es de un trimestre posterior al de su primera lista) también salen, y se cuentan | Dictamen previo de la 1.0, decisiones 1, 2 y 4; `src/ingesta/eliminados.py`, `ingesta_faers.py` y `curar_demo.py` (regla 0) |
| D1 | Deduplicación (**1.0**): una fila por `caseid`, la que gana por `caseversion` (entero, 10 > 9), `trimestre`, `primaryid` (entero) y hash sha256 de la fila, todos descendentes. En la muestra solo ejercita el `caseversion` y el `trimestre` (un empate entre dos trimestres); el hash está definido en `calcular_esperado.py` y solo decide con trimestre y `primaryid` iguales, que la muestra no tiene | `src/curacion/curar_demo.py:56-65`; el desempate, según el dictamen previo de la 1.0, decisión 7, en `curar_demo.py` |
| D2 | Edad por `age_cod`, comparado tal cual (sin pasar a mayúsculas ni recortar): `YR` → `age`; `DEC` → `age` · 10; `MON` → `age` / 12; `WK` → `age` / 52; `DY` → `age` / 365; **1.0:** `HR` → `age` / 8760 (365 días); cualquier otro (`yr`, ` YR`, vacío) → nulo, también con `age` informada | `src/curacion/curar_demo.py:70-78`; `HR` (con `[curacion] horas_por_anio`) y la edad sin unidad, según el dictamen previo de la 1.0, decisiones 5 y 6 |
| D3 | `age_years` fuera de [0, 120] → nulo; 0 y 120 se conservan | `src/curacion/curar_demo.py:95-101` |
| D4 | `reporter_country` y `occr_country` pasan a mayúsculas y se recortan. Un nulo sigue nulo; uno de solo espacios queda como texto vacío, no nulo | `src/curacion/curar_demo.py:108-109` |
| D5 | `sex`: recortado y en mayúsculas, `M`, `MALE` o `1` → `M`; `F`, `FEMALE` o `2` → `F`; cualquier otro o nulo → nulo | `src/curacion/curar_demo.py:110-114` |
| D6 | `fda_dt_parsed`: `fda_dt` como fecha `yyyyMMdd`; si no lo es, nulo | `src/curacion/curar_demo.py:122-123` |
| D7 | `event_dt_parsed`: se corta `event_dt` desde la primera coma y se lee como `yyyyMMdd`; una fecha parcial (`202503`) o un nulo da nulo | `src/curacion/curar_demo.py:124-125` |
| A1 | Alineación: DRUG, REAC, OUTC, INDI, THER y RPSR conservan solo las filas cuyo `primaryid` está en `demo_curado` (quedan fuera las versiones antiguas y las huérfanas) | `curar_drug.py:65-71`, `curar_reac.py:59-63`, `curar_outc.py:44-48`, `curar_indi.py:50-54`, `curar_ther.py:53-57`, `curar_rpsr.py:43-47` (en `src/curacion/`) |
| R1 | `rol`: `role_cod` recortado y en mayúsculas; `PS`, `SS`, `C` o `I` se conservan; cualquier otro, nulo incluido, → `UNK`. Se guardan todos los roles | `src/curacion/curar_drug.py:82-89` |
| R2 | **1.1.** `drugname_norm`, paso 1: se quita cada paréntesis cerrado con su contenido y los espacios que lo preceden (`\s*\(.*?\)`, el más corto, en todo el nombre). Después, desde el primer `(` que no tiene `)` detrás (`\s*\([^)]*$`, la coincidencia más a la izquierda) hasta el final, con los espacios que lo preceden, **solo si queda texto antes**: «FARMACO ALFA (50 MG» da `FARMACO ALFA`; «(50 MG» y «  (50 MG» no se tocan | Dictamen previo de la 1.1, D7; `curar_drug.py` (paso 6 de la 1.1) |
| R3 | Paso 2: minúsculas | `src/curacion/curar_drug.py:103` |
| R4 | Paso 3: se recorta (solo el espacio ASCII, como `trim` de Spark: un tabulador se queda) | `src/curacion/curar_drug.py:103` |
| R5 | **1.1.** Paso 4: se quita la cola de caracteres que no son letra ni número (`[^\p{L}\p{N}]+$`), espacios incluidos: «FARMACO ALFA-» y «FARMACO ALFA .» dan `farmaco alfa`. No se toca nada del interior ni del principio. **Revisada en el dictamen final (5a, condición C1):** la cola se detiene en el último carácter protegido, que es un `%` precedido de un dígito (con o sin espacios en medio: «0.1%», «0.05 %») o un `]`, `}` o `^` de cierre cuya apertura (`[`, `{` u otro `^`) aparece antes en el nombre; lo que va detrás se quita («x [y].» da `x [y]`, «x]» da `x`, «x%» da `x`). No se añade ninguna regla de espacios y la regla es idempotente. Un nombre de solo signos queda vacío y lo descarta R7 | Dictamen previo de la 1.1, D7; dictamen final de la 1.1, 5a; `curar_drug.py` |
| R6 | **1.1.** Paso 5: cada tramo de espacios pasa a un solo espacio (`\s+` → ` `) y se recorta otra vez: «\tFarmaco Alfa» (tabulador inicial) da `farmaco alfa`. R2 a R6 son idempotentes | Dictamen previo de la 1.1, D7; `curar_drug.py` (paso 6 de la 1.1) |
| R7 | Se descartan las filas con `drugname_norm` nulo o vacío («(50 MG)», «.», «(10 MG).», solo espacios o nulo) | `src/curacion/curar_drug.py:118-120` |
| R8 | **1.1.** `prod_ai_norm`, en todas las filas que quedan: `prod_ai` se parte por `\`; en cada componente, minúsculas, cada tramo de espacios a uno, recorte, comillas de borde fuera (`"`, `'`, `` ` ``, `“`, `”`, `‘`, `’`) y recorte otra vez. Un componente vacío se descarta; uno con un carácter de control (< 0x20 o 0x7f) deja la clave nula. Los componentes van ordenados y sin repetir, unidos por `\`. Nula si `prod_ai` es nulo, si no queda ningún componente o si pasa de 200 caracteres (`[rxnorm] clave_max_caracteres`) | Dictamen previo de la 1.1, D3 (paso 1) y D4 (orden de la combinación); `curar_drug.py` (paso 6) |
| PA1 | **1.1.** Cascada por principio activo, en todas las filas que quedan (todos los roles). Diccionario: `{(huella, campo): (rxcui_pa, metodo)}`, con huella = sha256 del UTF-8 de la clave, primeros `huella_hex` hexadecimales. Paso 1: `prod_ai_norm` exacto en el campo `prod_ai` | Dictamen previo de la 1.1, D3 |
| PA2 | Pasos 2 y 3: `drugname_norm` exacto en el campo `drugname_norm`. El paso 3 (sin palabras de forma) ya está resuelto en el diccionario: su `metodo` empieza por `nombre_sin_forma` | Dictamen previo de la 1.1, D3 y sección 7 |
| PA3 | Gana el primer paso que da principio activo. `metodo` = `ambiguo` (con `rxcui_pa` = `0`) no da principio activo y la cascada sigue. Si los dos pasos dan principios activos distintos, gana `prod_ai` y la fila es `conflicto`. Una combinación es todo o nada: `prod_ai_norm` se busca entero, nunca por componentes | Dictamen previo de la 1.1, D3 |
| PA4 | Salida: `rxcui_pa` (texto), `principio_activo` (la `unidad` de `unidades.tsv`: los IN ordenados y unidos por « / ») y `pa_origen`: `prod_ai`, `conflicto`, `nombre` o `nombre_sin_forma` (los sufijos `_norm` del método no cambian el origen); sin principio activo, `ambiguo` si alguna de las dos claves era ambigua y `sin_pa` si no, con `rxcui_pa` y `principio_activo` nulos | Dictamen previo de la 1.1, D2, D3 y sección 8 |
| PA5 | **1.1, paso 7.** Oro por principio activo (`senales_principio_activo`): la fórmula, los umbrales y el sospechoso primario de «Oro», con otra unidad en lugar de `drugname_norm`: cada fila `PS` da (`unidad_tipo`, `unidad`, `rxcui_pa`) = (`principio_activo`, su `principio_activo`, su `rxcui_pa`) si lo tiene y (`sin_pa`, su `drugname_norm`, nulo) si no (`sin_pa` y `ambiguo`). Dos principios activos con el mismo nombre y distinto RxCUI son dos unidades (revisión de método de la 1.1). Los pares (reporte, unidad, reacción) son distintos: un reporte con dos filas `PS` del mismo principio activo cuenta una vez. N es la de `senales_prr_ror` | Dictamen previo de la 1.1, D1, D2 y amenaza 5; `src/analisis/desproporcion.py` |
| P1 | `pt_norm`: cada tramo de espacios pasa a uno, minúsculas y se recorta. Se descartan las filas con `pt_norm` nulo o vacío | `src/curacion/curar_reac.py:73-78`, `:85-87` |
| O1 | `outc_cod_norm`: recortado y en mayúsculas; se descartan nulo y vacío | `src/curacion/curar_outc.py:54-56`, `:63-65` |
| N1 | `indi_pt_norm`: espacios colapsados, minúsculas y recortado; se descartan nulo y vacío | `src/curacion/curar_indi.py:60-65`, `:72-74` |
| T1 | `start_dt_parsed` y `end_dt_parsed` como `yyyyMMdd`; `duracion_dias` = fin − inicio en días, nula fuera de [0, 7300]; no se descarta ninguna fila | `src/curacion/curar_ther.py:65-75`, `:81-87` |
| S1 | `rpsr_cod_norm`: recortado y en mayúsculas; se descartan nulo y vacío | `src/curacion/curar_rpsr.py:53-55`, `:62-64` |
| G1 | `nivel_geografico`, sobre `reporter_country` ya normalizado: `EU` → `SUPRANACIONAL`; `COUNTRY NOT SPECIFIED` o `A1` → `NO_ESPECIFICADO`; nulo → `NO_ESPECIFICADO`; cualquier otro, también el texto vacío y `NA` (Namibia), → `NACIONAL` | `src/curacion/curar_geografia.py:68`, `:71`, `:78-86` |
| G2 | `geo_analizable`: falso si `trimestre` está en `geografia.trimestres_recodificados` (`2025q3`); verdadero en los demás | `src/curacion/curar_geografia.py:65`, `:90-94` |

## Oro

Sale solo de `docs/criterio.md`, secciones «Tabla 2x2 y corrección» y «Señal global», con los umbrales de su tabla `criterio:valores` y el sospechoso primario de «Datos que entran». No se copia nada de `prr_ror.py` ni de `desproporcion.py`. Se reproduce el comportamiento actual, incluido el fallo conocido de d = d real − 1 (destino 1.5, ADR 0107).

En la tabla de diseño, A, B y C son las casillas reales (antes de corregir): A, los reportes con el fármaco como `PS` y la reacción; B, los del fármaco sin la reacción; C, los de la reacción sin el fármaco; y D = N − A − B − C, todos sobre los reportes que forman al menos un par.

## Diseño

**N = 1030** reportes con al menos un par. Lo que no es un caso del diseño son reportes de relleno: cada uno tiene un fármaco y una reacción propios (a = 1) y, si hace falta, lleva además la reacción de una combinación para darle su C. El generador comprueba que las únicas combinaciones con a ≥ 3 son las de esta tabla.

Margen: cada combinación está a más del 5 % de cada umbral, salvo el miembro de un par en el umbral de su par, que está a entre 1e-6 y el 0,5 %. Así, mover un umbral en su resolución cambia solo un miembro de su par.

<!-- referencia:diseno:inicio -->
| Caso | Fármaco y reacción | Qué aísla | A | B | C | D | `es_senal` | `ror_significativo` | `ic_significativo` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | ALFA | Señal clara; lleva los casos de curación | 13 | 4 | 1 | 1012 | sí | sí | sí |
| S2 | BETA | a = 3 justo, señal por PRR y χ² | 3 | 1 | 1 | 1025 | sí | sí | sí |
| S3 | GAMMA | PRR < 2 con a ≥ 3 | 4 | 6 | 300 | 720 | no | no | no |
| S4 | DELTA | PRR ≥ 2 y χ² < 4 | 3 | 1 | 319 | 707 | no | no | no |
| S5 | EPSILON | `es_senal` sin `ror_significativo` | 3 | 1 | 283 | 743 | sí | no | no |
| S6 | ETA | `ror_significativo` sin `es_senal` | 24 | 6 | 550 | 450 | no | sí | no |
| S7 | THETA | a = 2: fuera de la tabla; con a ≥ 2 sería señal por PRR y χ² | 2 | 1 | 1 | 1026 | fuera | fuera (su IC supera 1) | fuera |
| B0 | IOTA | b real = 0 | 4 | 0 | 3 | 1023 | sí | sí | sí |
| C0 | KAPPA | c real = 0 | 4 | 3 | 0 | 1023 | sí | sí | sí |
| P+ | LAMBDA | PRR justo por encima de 2 | 13 | 1 | 456 | 560 | sí | sí | sí |
| P− | MU | PRR justo por debajo de 2 | 13 | 1 | 457 | 559 | no | sí | sí |
| X+ | NU | χ² justo por encima de 4 | 3 | 1 | 298 | 728 | sí | no | no |
| X− | XI | χ² justo por debajo de 4 | 3 | 1 | 299 | 727 | no | no | no |
| I+ | OMICRON | IC inferior justo por encima de 1 | 11 | 2 | 546 | 471 | no | sí | no |
| I− | PI | IC inferior justo por debajo de 1 | 11 | 2 | 547 | 470 | no | no | no |
| H5 | OMEGA | a = 3 sin ningún eliminado en a, a + b ni a + c; lleva un `HR` y una edad sin unidad (1.0) | 3 | 1 | 1 | 1025 | sí | sí | sí |
| I0+ | ALEPH | IC025 del BCPNN justo por encima de 0 (1.4) | 6 | 26 | 58 | 940 | sí | sí | sí |
| I0− | GIMEL | IC025 del BCPNN justo por debajo de 0 (1.4) | 6 | 26 | 59 | 939 | sí | sí | no |
| Testigo | RHO | Solo `PS`: con todos los roles, a = 4 | 2 | 0 | 2 | 1026 | fuera | fuera | fuera |

En cada par cambian solo C (en una unidad) y la columna que decide su umbral: `es_senal` en PRR y χ², `ror_significativo` en el IC. La otra columna es igual en los dos miembros. En el código del generador los pares se escriben `P-`, `X-` e `I-`.

**1.4, par I0± (D9 del plan, dictamen previo §6).** ALEPH (I0+) y GIMEL (I0−) tienen el mismo O = a = 6 y la misma B = 26; cambia C en una unidad (58 y 59), así que solo cambia E = (a + b)(a + c) / N con las casillas reales, y con ella el IC025 del BCPNN (Norén 2013, α = ½: IC = log2[(O + ½) / (E + ½)], IC025 = IC − δ(O)). Valores exactos con δ(6) = 1,375988966 (forma cerrada con erf, en `Decimal` a 50 cifras en `generar_muestra.py`): I0+ tiene IC = 1,385250577 e IC025 = +0,009261611; I0− tiene IC = 1,367349517 e IC025 = −0,008639449. Los dos están en las bandas [+0,005; +0,020] y [−0,020; −0,005] del dictamen, así que desplazar el umbral ±0,025 voltea exactamente un miembro (y ninguna otra combinación: la más cercana, MU, está a +0,0811 y todas las diseñadas están a más de 0,05 de cero); con la ecuación 13 (δ₁₃ − δ(6) = 0,0391 > 0,020) I0+ pasaría a IC−. Los dos dan `es_senal` (PRR 3,36 y 3,30; χ² 10,3 y 10,0, sin Yates) y `ror_significativo` (límite inferior 1,605 y 1,577) iguales, a más del 5 % de cada umbral, y entran en N = 1030 sustituyendo a 64 reportes de relleno; N y las casillas de las 16 combinaciones anteriores no cambian. `senales_prr_ror` pasa de 15 a 17 combinaciones (señales 8 → 10, ROR significativos 9 → 11 y los dos a la vez 6 → 8) y `senales_principio_activo` de 16 a 18. Cambian también, por el relleno que se desplaza, el reparto de países, sexos, edades y fechas de plata (p. ej. `DE` 72 → 71). Desde el paso 4, el pipeline y los dos oráculos calculan `ic`, `ic025` e `ic_significativo` (columna `ic_significativo` de la tabla de arriba, que `calcular_esperado.py` contrasta): son IC+ ALFA, BETA, IOTA, KAPPA, LAMBDA (+0,0840), MU (+0,0811), OMEGA y ALEPH; la IC− más cercana a cero, aparte de GIMEL, es ETA (−0,126). El cruce con el criterio PRR en `senales_prr_ror`: 7 con las dos marcas, 3 con señal PRR sin IC+ (EPSILON, NU y GIMEL), 1 con IC+ sin señal PRR (MU, a = 13) y 6 con ninguna.

En ALFA, A = 13 incluye desde la 1.1 los tres reportes de «FARMACO ALFA .», «FARMACO ALFA-» y «FARMACO ALFA (50 MG», que hasta la 1.0 eran tres fármacos aparte en su C (10, 4, 4); C = 1 es uno de relleno. Ningún otro par fármaco-reacción pasa de a = 2.
<!-- referencia:diseno:fin -->

### Casos de curación

Todos están dentro de las combinaciones de arriba o fuera de N, y cada uno mueve una cifra si su regla cambia.

| Caso | Regla | Dónde | Efecto según la especificación |
| --- | --- | --- | --- |
| Variantes «FARMACO ALFA (50 MG).», «farmaco  alfa», «  Farmaco Alfa  », «FARMACO ALFA;», «FARMACO ALFA,», «FARMACO ALFA (COMPRIMIDOS) (10 MG)» | R2–R6 | A de ALFA | Todas dan `farmaco alfa` |
| «FARMACO ALFA .», «FARMACO ALFA-» y «FARMACO ALFA (50 MG» | R5 y R2 de la 1.1 | A de ALFA | Dan `farmaco alfa`. Con las reglas de la 1.0 daban `farmaco alfa `, `farmaco alfa-` y `farmaco alfa (50 mg` (tres fármacos con a = 1 y ALFA con A = 10) |
| «\tFarmaco Alfa» (tabulador inicial, 2025q3) | R4 y R6 de la 1.1 | A de ALFA | El recorte no quita el tabulador, el colapso lo pasa a espacio y el recorte final lo quita: `farmaco alfa`. Sin el recorte final, ` farmaco alfa` |
| Nueve nombres de `NOMBRES_R5` en `generar_muestra.py` («FARMACO R5 GEL, 0.1%», «FARMACO R5 0.05 %», «FARMACO R5 [MESALAZINA]» y «FARMACO R5 [MESALAZINA].», «FARMACO R5 INJ. 50MG ^NK^», «FARMACO R5 CIERRE]», «FARMACO R5 SOLO%», «FARMACO R5 TAB 5MG TAB)» y «FARMACO R5 BONDIL?») | R5 revisada (dictamen final de la 1.1, C1) | Fármaco `C` de nueve reportes de relleno; no entra en N ni en PS | Dan `farmaco r5 gel, 0.1%`, `farmaco r5 0.05 %`, `farmaco r5 [mesalazina]` (los dos), `farmaco r5 inj. 50mg ^nk^`, `farmaco r5 cierre`, `farmaco r5 solo`, `farmaco r5 tab 5mg tab` y `farmaco r5 bondil`. Con la R5 anterior, todos acababan sin `%`, `]` ni `^`. Suben las filas de `drug` y de `drug_curado` en 9 y el rol `C` pasa de 2 a 11 |
| Rol « ps » | R1 | A de ALFA | Cuenta como `PS` |
| `PS` y reacción repetidos en un reporte | pares distintos | A de ALFA | El reporte cuenta una vez |
| «reaccion  alfa», «  Reaccion Alfa  », «REACCION  ALFA» | P1 | A de ALFA | Dan `reaccion alfa` |
| `caseversion` 9 en 2025q2 (con otra reacción) y 10 en 2025q3 | D1 | A de ALFA | Queda la 10; ordenada como texto, quedaría la 9 |
| v1 en 2025q2 con `PS` «FARMACO ZETA» y v2 en 2025q3 con «FARMACO ALFA» | D1, A1 | A de ALFA | La v1 sale; `farmaco zeta` no aparece en `drug_curado` |
| ES v1 en 2025q2 → EU v2 en 2025q3 | D1, G1, G2 | A de ALFA | Queda la v2: `SUPRANACIONAL`, `geo_analizable` falso |
| Huérfanas: un par «FARMACO THETA» / «REACCION THETA» sin DEMO y una fila sin DEMO en OUTC, INDI, THER y RPSR | A1 | THETA y plata | Salen; sin alinear, THETA llegaría a a = 3 |
| «FARMACO RHO» `PS` en 2 reportes con «REACCION RHO», `SS` en 1 y `C` en otro, con la misma reacción | R1 y solo `PS` | testigo | a = 2, fuera de la tabla; con todos los roles serían 4 |
| «FARMACO CHI» con rol `I`, «FARMACO PSI» con rol `X` y vacío; «FARMACO ACOMPANANTE» `SS` y «FARMACO CONCOMITANTE» `C` | R1 | relleno y A de ALFA | `I`, `UNK`, `UNK`, `SS` y `C`: ninguno entra en los pares |
| «(50 MG)», «.», «(10 MG).», solo espacios y vacío como `PS`, cada uno con «REACCION SIGMA» | R7 | fuera de N | Se descartan; los 5 reportes no forman pares |
| `PS` «FARMACO TAU» sin reacciones; «REACCION UPSILON» solo con `SS`; `PS` «FARMACO PHI» con PT vacía y de solo espacios; un reporte sin DRUG ni REAC | pares | fuera de N | Ninguno entra en N |
| Edad en `YR`, `DEC`, `MON`, `WK` y `DY`; 0, 120, 121, −1, 130 y 13 `DEC`; `HR`, `yr`, ` YR` y sin unidad | D2, D3 | DEMO | Según D2 y D3 (`HR` se convierte desde la 1.0) |
| Sexo `M`, `F`, `MALE`, `FEMALE`, `1`, `2`, ` m `, `f`, `UNK` y vacío | D5 | DEMO | Según D5 |
| País `US`, ` us `, `ES`, ` es ` (solo 2025q2), `FR`, `DE`, `JP`, `GB`, `CA`, `COUNTRY NOT SPECIFIED`, vacío, solo espacios, `A1`, `a1`, `NA` y `EU` | D4, G1 | DEMO | Según D4 y G1 |
| `event_dt` completa, con coma, parcial y vacía | D7 | DEMO | Según D7 |
| OUTC, RPSR e INDI con mayúsculas, espacios y vacíos; THER con duraciones de 10, 0, negativa, 7300, 7301 y 9132 días, inicio parcial, fechas vacías y fin vacío | O1, S1, N1, T1 | plata | Según su regla |
| Casos eliminados (1.0): dos listas, `DELETED/DELETE25Q2.txt` (CRLF) y `Deleted/ADR25Q3DeletedCases.txt` (LF), con una primera línea de espacios, una línea vacía en cada una, un id de 7 cifras (`1234567`, en las dos listas), un id con tabulador al final y un id sin `DEMO` (`98765432`) | E1 | Fuera de N | 6 líneas con id y 4 descartadas; 5 `caseid` distintos, 4 con `DEMO` (5 filas de `DEMO`) y 1 sin; salen de `demo_curado` y de sus hijas |
| Eliminado con dos versiones (v1 en 2025q2 y v2 en 2025q3, en la lista de 2025q3) y eliminados que rodean a ALFA, BETA y GAMMA | E1 antes de D1 | Fuera de N | Sin excluir, N pasa de 1030 a 1034 y ALFA tiene a = 12,5; BETA y GAMMA ganan una casilla |
| Reaparecido: en la lista de 2025q2 y con `DEMO` solo en 2025q3 | E1 | Fuera de N | Sale igual (semántica A del dictamen); `eliminados.reaparecidos` = 1 |
| Empate de `caseversion` 3 en 2025q2 y 2025q3 (mismo `caseid` y `primaryid`), con filas hijas en los dos, otro país (FR y DE) y otra edad (30 y 31) | D1 (desempate) | Dentro de N (+1) | Queda la de 2025q3 (DE, 31 años). Las filas hijas de los dos trimestres se conservan porque A1 alinea por `primaryid`: decisión abierta del dictamen (riesgo de la decisión 7), que el paso 2 puede cambiar y entonces cambia el esperado |
| H5 (OMEGA): `HR` de 36 horas y edad 7 sin unidad (`age_cod` nulo) en dos de sus reportes | D2, E1 | A de OMEGA | `HR`: 36 / 8760 años; la edad sin unidad queda nula (R6 del dictamen) |

Aquí «H5» es la hipótesis del dictamen previo de la 1.0 (localidad del cambio): OMEGA no tiene ningún eliminado en su casilla `a` ni en sus márgenes `a + b` y `a + c`, así que sin los eliminados sus casillas son las mismas y solo cambia N (y con él `d`). Los eliminados rodean a ALFA, BETA y GAMMA, que sí tienen uno.

### Casos de principio activo (1.1)

Veinte reportes dentro de N, que sustituyen a veinte de relleno (N sigue en 1030 y las casillas de la tabla de diseño no cambian), con el diccionario sintético de `muestra/rxnorm/`. Cada uno lleva una reacción propia del bloque (`REACCION PA UNO`, `DOS`, `TRES` o `CUATRO`); por nombre ningún par pasa de a = 2. La tabla da cada fila de DRUG; `calcular_esperado.py` comprueba que las filas de `pa_casos` (las que tienen `prod_ai`, principio activo o un `drugname_norm` que se llama como un principio activo) son exactamente estas. «—» es nulo.

Diccionario (claves en claro aquí; en disco, solo su huella): `prod_ai` → `principio uno` (990001), `principio dos` (990002), `principio dos\principio uno` (990012, la combinación), `principio tres` (990003, método `prod_ai_norm`), `principio cuatro` (990004) y `principio mixto` (ambiguo); `drugname_norm` → `farmaco marca uno` (990001), `farmaco marca dos` (990002), `farmaco marca uno tablet` (990001, `nombre_sin_forma`), `farmaco marca tres` (990003, `nombre_norm`), `farmaco marca combinada` (990012) y `farmaco marca ambigua` (ambiguo); y un señuelo, `farmaco desconocido uno` en el campo `prod_ai` (990002), que solo empareja si la curación mezcla los campos. Unidades: 990001 `principio uno`, 990002 `principio dos`, 990003 `principio uno` (el mismo nombre que 990001 con otro RxCUI, como `betamethasone` en RxNorm, con 1514 y 1007039), 990004 `farmaco colision` y 990012 `principio dos / principio uno`.

<!-- referencia:pa:inicio -->
| Caso | Rol | `drugname` | `prod_ai` | `drugname_norm` | `prod_ai_norm` | `pa_origen` | `principio_activo` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| U1 | PS | FARMACO MARCA UNO | (vacío) | `farmaco marca uno` | — | `nombre` | `principio uno` |
| U1 | SS | FARMACO ACOMPANANTE PA | PRINCIPIO DOS | `farmaco acompanante pa` | `principio dos` | `prod_ai` | `principio dos` |
| U2 | PS | FARMACO MARCA UNO TABLET | (vacío) | `farmaco marca uno tablet` | — | `nombre_sin_forma` | `principio uno` |
| U3 | PS | FARMACO DESCONOCIDO UNO | « Principio  Uno » | `farmaco desconocido uno` | `principio uno` | `prod_ai` | `principio uno` |
| U4 | PS | FARMACO MARCA DOS | PRINCIPIO UNO | `farmaco marca dos` | `principio uno` | `conflicto` | `principio uno` |
| U5 | PS | FARMACO MARCA UNO | (vacío) | `farmaco marca uno` | — | `nombre` | `principio uno` |
| U5 | PS | FARMACO DESCONOCIDO CUATRO | PRINCIPIO UNO | `farmaco desconocido cuatro` | `principio uno` | `prod_ai` | `principio uno` |
| D1 | PS | FARMACO MARCA DOS | 'PRINCIPIO DOS' | `farmaco marca dos` | `principio dos` | `prod_ai` | `principio dos` |
| D2 | PS | FARMACO MARCA COMBINADA | (vacío) | `farmaco marca combinada` | — | `nombre` | `principio dos / principio uno` |
| D3 | PS | FARMACO DESCONOCIDO DOS | principio dos\PRINCIPIO UNO\ \Principio Uno | `farmaco desconocido dos` | `principio dos\principio uno` | `prod_ai` | `principio dos / principio uno` |
| D4 | PS | FARMACO DESCONOCIDO TRES | PRINCIPIO UNO\PRINCIPIO DESCONOCIDO | `farmaco desconocido tres` | `principio desconocido\principio uno` | `sin_pa` | — |
| T1 | PS | FARMACO MARCA AMBIGUA | «   » (solo espacios) | `farmaco marca ambigua` | — | `ambiguo` | — |
| T2 | PS | FARMACO DESCONOCIDO CINCO | PRINCIPIO MIXTO | `farmaco desconocido cinco` | `principio mixto` | `ambiguo` | — |
| T3 | PS | FARMACO MARCA UNO | PRINCIPIO MIXTO | `farmaco marca uno` | `principio mixto` | `nombre` | `principio uno` |
| T4 | PS | FARMACO MARCA AMBIGUA | PRINCIPIO UNO | `farmaco marca ambigua` | `principio uno` | `prod_ai` | `principio uno` |
| T5 | PS | FARMACO MARCA TRES | (vacío) | `farmaco marca tres` | — | `nombre` | `principio uno` |
| T6 | PS | FARMACO DESCONOCIDO SEIS | PRINCIPIO TRES | `farmaco desconocido seis` | `principio tres` | `prod_ai` | `principio uno` |
| T7 | PS | FARMACO MARCA DOS | «PRINCIPIO UNO » y 190 «A» (204 caracteres) | `farmaco marca dos` | — | `nombre` | `principio dos` |
| C1 | PS | FARMACO COLISION | (vacío) | `farmaco colision` | — | `sin_pa` | — |
| C2 | PS | FARMACO COLISION | (vacío) | `farmaco colision` | — | `sin_pa` | — |
| C3 | PS | FARMACO DESCONOCIDO SIETE | PRINCIPIO CUATRO | `farmaco desconocido siete` | `principio cuatro` | `prod_ai` | `farmaco colision` |
| C4 | PS | FARMACO DESCONOCIDO OCHO | PRINCIPIO CUATRO | `farmaco desconocido ocho` | `principio cuatro` | `prod_ai` | `farmaco colision` |
<!-- referencia:pa:fin -->

### Oro por principio activo (1.1, paso 7)

`senales_principio_activo` según PA5, con la misma N (1030). Todas las filas `PS` de la tabla de diseño y de relleno son grafías sin principio activo, así que sus 17 combinaciones salen igual que en `senales_prr_ror`, con `unidad_tipo` = `sin_pa` y `unidad` = su `drugname_norm`. Las que cambian son las del bloque de principio activo; A, B, C y D son las casillas reales, como en «Diseño».

<!-- referencia:oro_pa:inicio -->
| Caso | `unidad_tipo` | `unidad` | `rxcui_pa` | Reacción | A | B | C | D | `es_senal` | `ror_significativo` | `ic_significativo` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PU | `principio_activo` | `principio uno` | `990001` | `reaccion pa uno` | 5 | 2 | 0 | 1023 | sí | sí | sí |
| PT | `principio_activo` | `principio uno` | `990001` | `reaccion pa tres` | 2 | 5 | 5 | 1018 | fuera | fuera | fuera |
| PR | `principio_activo` | `principio uno` | `990003` | `reaccion pa tres` | 2 | 0 | 5 | 1023 | fuera | fuera | fuera |
| PC | `principio_activo` | `farmaco colision` | `990004` | `reaccion pa cuatro` | 2 | 0 | 2 | 1026 | fuera | fuera | fuera |
| GC | `sin_pa` | `farmaco colision` | — | `reaccion pa cuatro` | 2 | 0 | 2 | 1026 | fuera | fuera | fuera |
<!-- referencia:oro_pa:fin -->

A mano: `principio uno` está en las filas `PS` de U1 a U5, T3 y T4 (7 reportes; U5 con dos filas `PS` cuenta una vez); `reaccion pa uno`, en U1 a U5 (5); `reaccion pa tres`, en T1 a T7 (7); `reaccion pa cuatro`, en C1 a C4 (4). PU: A = 5, B = 7 − 5 = 2, C = 5 − 5 = 0, D = 1030 − 7 = 1023; corregidas, 5,5, 2,5, 0,5 y 1022: PRR = (5,5 / 8) / (0,5 / 1022,5) = 1405,9375, ROR = 5,5 · 1022 / (2,5 · 0,5) = 4496,8 y χ² = 1030 · (5621 − 1,25)² / (8 · 1022,5 · 6 · 1024,5) ≈ 646,93: señal según el criterio PRR y con ROR significativo. Contando filas en vez de reportes, A sería 6. PT: T3 y T4 (A = 2, fuera). PC y GC (D2): `farmaco colision` como principio activo (C3 y C4) y como grafía sin principio activo (C1 y C2) son dos unidades con A = 2, fuera de la tabla; fundidas tendrían A = 4 y entrarían. PR (revisión de método de la 1.1): `principio uno` con el RxCUI 990003 está en T5 y T6 (2 reportes, los dos con `reaccion pa tres`): A = 2, B = 0, C = 7 − 2 = 5, D = 1030 − 7 = 1023, fuera de la tabla. PU y PT no cambian. Si la unidad fuera solo el nombre, sin el RxCUI, `principio uno` tendría 9 reportes (U1 a U5 y T3 a T6): con `reaccion pa tres`, A = 4 (T3 a T6) y entraría; PU tendría B = 4. Por grafía ninguna combinación del bloque llega a A = 3.

Qué aísla cada uno: U1 (SS), que la cascada vale para todos los roles; U2, `nombre_sin_forma`; U3, R8 (mayúsculas, espacios dobles y de borde) y el señuelo; U4, `conflicto` (gana `prod_ai`); U5, dos filas `PS` del mismo reporte con el mismo principio activo (amenaza 5 del dictamen: por principio activo cuenta un caso, no dos filas; lo usa la tabla paralela del paso 7); D1, comillas de borde y acuerdo entre los dos pasos (no es conflicto); D2, combinación por nombre; D3, combinación por `prod_ai` en otro orden, con un componente vacío y otro repetido; D4, todo o nada (un componente sin principio activo no deja usar el otro); T1, `prod_ai` de solo espacios (nulo) y nombre ambiguo; T2, `prod_ai` ambiguo sin nombre; T3, `prod_ai` ambiguo con nombre (la cascada sigue); T4, nombre ambiguo con `prod_ai` (no es conflicto); T5 y T6, los sufijos `_norm` del método no cambian el origen; T7, el tope de 200 caracteres de R8; C1 a C4, un nombre sin principio activo igual al nombre de un principio activo (D2: en la tabla paralela del paso 7 no pueden fundirse). Por nombre, `farmaco marca uno` con `reaccion pa uno` tiene a = 2 (U1 y U5); por principio activo, `principio uno` con `reaccion pa uno` junta 5 casos (U1 a U5) y 6 filas `PS`.

## Resolución declarada

<!-- referencia:resolucion:inicio -->
El generador calcula los valores exactos (`Fraction` en PRR y χ², `Decimal` a 50 cifras en el IC); aquí van redondeados.

| Umbral | Por encima | Por debajo | Resolución declarada |
| --- | --- | --- | --- |
| PRR ≥ 2 | P+ (LAMBDA): 2,002081051 (+0,1041 %) | P− (MU): 1,997704918 (−0,1148 %) | 0,5 % |
| χ² ≥ 4 | X+ (NU): 4,014101594 (+0,3525 %) | X− (XI): 3,987268528 (−0,3183 %) | 0,5 % |
| Límite inferior del IC95 del ROR > 1 | I+ (OMICRON): 1,001977629 (+0,1978 %) | I− (PI): 0,998017892 (−0,1982 %) | 0,5 % |

- Subir un umbral un 0,5 % (PRR 2,01; χ² 4,02; IC 1,005) cambia el miembro de arriba de su par, y bajarlo un 0,5 % (1,99; 3,98; 0,995) cambia el de abajo. Ninguna otra combinación cambia, porque todas están a más del 5 % de cada umbral.
- Un cambio menor que la distancia del miembro de su par no se detecta: por encima, menos del 0,10 % en PRR, del 0,35 % en χ² y del 0,20 % en el IC; por debajo, menos del 0,11 %, del 0,32 % y del 0,20 %.
- Las mutaciones PRR ±, χ² ± y ROR ± del paso 4 usan ±0,5 %.
- `casos_min` se prueba con S2 (a = 3), S7 (a = 2) y el testigo RHO (a = 2): con 4 salen S2, S4, S5, X+ y X−; con 2 entran S7 y RHO como señales y, desde la 1.1, tres pares de los casos de principio activo con a = 2 (`farmaco marca uno` con `reaccion pa uno`, `farmaco marca ambigua` con `reaccion pa tres` y `farmaco colision` con `reaccion pa cuatro`).
<!-- referencia:resolucion:fin -->

## Mutaciones

Cada mutación modela una regla del pipeline como un argumento de `calcular()` en `calculo_independiente.py`, y la muestra está diseñada para que cada una mueva al menos una cifra. `test_la_muestra_detecta_cada_cambio` comprueba la cifra de la última columna, con su valor en el esperado y con la mutación, y que hay al menos una diferencia fuera de los umbrales registrados. `test_mutaciones_cubren_el_leeme` comprueba que esta tabla y la parametrización tienen las mismas mutaciones en el mismo orden. Son mutaciones del modelo en pandas; las del código real están en «Mutaciones reales».

<!-- referencia:mutaciones:inicio -->
| Id | Argumento de `calcular` | Modela (fichero y regla) | Cifra que mueve: antes → después |
| --- | --- | --- | --- |
| `prr+` | `prr_min` = 2 · 1,005 | `senal.prr_min` en `src/analisis/desproporcion.py:calcular_senales` (`es_senal`) | P+ (LAMBDA) `es_senal`: sí → no; señales 10 → 9 |
| `prr-` | `prr_min` = 2 · 0,995 | `desproporcion.py:calcular_senales` (`es_senal`) | P− (MU) `es_senal`: no → sí; señales 10 → 11 |
| `chi2+` | `chi2_min` = 4 · 1,005 | `senal.chi2_min` en `desproporcion.py:calcular_senales` (`es_senal`) | X+ (NU) `es_senal`: sí → no |
| `chi2-` | `chi2_min` = 4 · 0,995 | `desproporcion.py:calcular_senales` (`es_senal`) | X− (XI) `es_senal`: no → sí |
| `ic+` | `ror_ic_inf_umbral` = 1,005 | `senal.ror_ic_inf_umbral` en `desproporcion.py:calcular_senales` (`ror_significativo`) | I+ (OMICRON) `ror_significativo`: sí → no; ROR significativos 11 → 10 |
| `ic-` | `ror_ic_inf_umbral` = 0,995 | `desproporcion.py:calcular_senales` (`ror_significativo`) | I− (PI) `ror_significativo`: no → sí; 11 → 12 |
| `casos_min+1` | `casos_min` = 4 | `senal.casos_min` en `desproporcion.py:calcular_senales` (filtro de combinaciones y `es_senal`) | Combinaciones 17 → 11 (salen S2, S4, S5, X+, X− y H5) |
| `casos_min-1` | `casos_min` = 2 | `desproporcion.py:calcular_senales` (filtro de combinaciones y `es_senal`) | Combinaciones 17 → 22 (entran S7 y RHO, las dos señal, y los tres pares con a = 2 de los casos de principio activo) |
| `sin_correccion` | `correccion` = 0 | +0,5 de la corrección de continuidad en `desproporcion.py:calcular_senales` | B0 (IOTA) `ror_significativo`: sí → no (b = 0 da ROR infinito y un IC sin definir); señales 10 → 12 y todos los valores |
| `d_corregida` | `d_corregida` = verdadero | d en `desproporcion.py:calcular_senales`, fallo conocido con destino 1.5 (ADR 0107) | d de S2 (BETA): 1024 → 1025,5, y todas las medidas de las 17 combinaciones |
| `chi2_n_mas_medio` | `chi2_n_extra` = 0,5 | N del χ² (`chi2`) en `desproporcion.py:calcular_senales` | χ² de S2 (BETA): 502,592989 → 502,836960, y los 17 χ² |
| `chi2_yates` | `yates` = verdadero | χ² (`chi2`) sin Yates en `desproporcion.py:calcular_senales` | X+ (NU) `es_senal`: sí → no (también S5); señales 10 → 8 y todos los χ² |
| `n_demo_curado` | `n_base` = `"demo"` | N en `desproporcion.py:contar_n` | N: 1030 → 1039 (los 9 reportes sin pares) |
| `contar_filas` | `contar` = `"filas"` | Pares distintos dentro del reporte, `desproporcion.py:pares_por_caso`, y `countDistinct` en `desproporcion.py:calcular_senales`: se cuentan filas de pares y no reportes. Quitar solo los `.distinct()` no movería nada, porque `countDistinct` ya cuenta reportes | a de S1 (ALFA): 13,5 → 16,5, por el reporte con `PS` y reacción repetidos |
| `todos_los_roles` | `roles` = todos | Solo `PS` en `desproporcion.py:pares_por_caso` | RHO entra con a = 4,5 (4 reales); combinaciones 17 → 18 |
| `sin_deduplicar` | `deduplicar` = falso | `src/curacion/curar_demo.py:56-65` | N: 1030 → 1033 (vuelven la v9, la v1 con ZETA y la v1 de ES), y a, b y c de ALFA |
| `caseversion_texto` | `caseversion_texto` = verdadero | `curar_demo.py:57` y `:62` | a de S1 (ALFA): 13,5 → 12,5 (queda la v9 y no la v10) |
| `sin_alinear` | `alinear` = falso | `src/curacion/curar_drug.py:71` y `src/curacion/curar_reac.py:63` | THETA entra con a = 3,5 (3 reales, con la huérfana); N 1030 → 1039 (3 versiones antiguas, la huérfana y 5 reportes de eliminados) |
| `sin_parentesis` | `quitar_parentesis` = falso | `curar_drug.py:104` (paréntesis cerrados de R2) | a de S1 (ALFA): 13,5 → 11,5 (R5 deja «(50 mg» y «(comprimidos) (10 mg»); N 1030 → 1032 («(50 MG)» y «(10 MG).» dejan de descartarse) |
| `pt_sin_minusculas` | `pt_minusculas` = falso | `curar_reac.py:75` | Las 17 reacciones pasan a mayúsculas y ALFA se parte: `farmaco alfa` con `REACCION ALFA` tiene a = 11,5 |
| `trimestres_recodificados_vacio` | `trimestres_recodificados` = `[]` | `curar_geografia.py:90-94` | `geo_analizable` verdadero: 517 → 1039 (solo plata) |
| `sin_eliminados` | `excluir_eliminados` = falso | E1, antes de `curar_demo.py:56-65` (1.0) | N: 1030 → 1034 (vuelven E1, E2, E3 y el reaparecido); ALFA: a 13,5 → 15,5; señales 10 → 12 |
| `hr_sin_convertir` | `hr_a_anos` = falso | D2, `HR` (1.0): `curar_demo.py:70-78` | `age_hr_convertidas` 59 → 0 y las `age_years` nulas 461 → 520 |
| `horas_8766` | `horas_por_anio` = 8766 | divisor de `HR` (1.0) | la edad de 36 horas: 36 / 8760 = 0,004109589 → 0,004106776 (un reporte menos con el valor del esperado) |
| `empate_trimestre_asc` | `desempate_trimestre` = `"asc"` | desempate de D1 (1.0) | el empate de `caseversion` queda con 2025q2 (FR) y no con 2025q3 (DE): DE 71 → 70 y FR 71 → 72 |
| `r2_sin_cerrar` | `parentesis_sin_cerrar` = falso | R2 de la 1.1 | a de S1 (ALFA): 13,5 → 12,5 («FARMACO ALFA (50 MG» vuelve a ser `farmaco alfa (50 mg`) |
| `r5_puntuacion_1_0` | `cola_no_alfanumerica` = falso (`[.,;]+$`) | R5 de la 1.1 | a de S1 (ALFA): 13,5 → 12,5 («FARMACO ALFA-» vuelve a ser `farmaco alfa-`) |
| `r6_sin_recorte_final` | `recorte_final` = falso | R6 de la 1.1 | a de S1 (ALFA): 13,5 → 12,5 («\tFarmaco Alfa» queda como ` farmaco alfa`) |
| `prod_ai_sin_ordenar` | `prod_ai_ordenar` = falso | R8 | `pa_origen` `sin_pa`: 1034 → 1035 (D3 deja de dar la combinación) |
| `prod_ai_con_comillas` | `prod_ai_comillas` = falso | R8 | `pa_origen` `nombre`: 6 → 7 (D1 no encuentra `'principio dos'` y pasa al nombre) |
| `prod_ai_sin_tope` | `prod_ai_max` = ninguno | R8, `[rxnorm] clave_max_caracteres` | `prod_ai_norm` nulo: 1040 → 1039 (T7) |
| `nombre_antes_que_prod_ai` | `nombre_primero` = verdadero | PA1–PA3, orden de la cascada | `principio_activo` `principio dos`: 3 → 4 (en U4 gana el nombre) |
| `combinacion_por_partes` | `combinacion_todo_o_nada` = falso | PA3, todo o nada | `pa_origen` `sin_pa`: 1034 → 1033 (D4 toma `principio uno`) |
| `ambiguo_como_sin_pa` | `marcar_ambiguo` = falso | PA4 | `pa_origen` `ambiguo`: 2 → ninguno |
| `ambiguo_corta_la_cascada` | `ambiguo_sigue` = falso | PA3 | `pa_origen` `ambiguo`: 2 → 3 (T3) |
| `conflicto_sin_marcar` | `marcar_conflicto` = falso | PA3 | `pa_origen` `conflicto`: 1 → ninguno (U4 pasa a `prod_ai`) |
| `pa_solo_ps` | `pa_roles` = solo `PS` | PA1, todos los roles | `pa_origen` `prod_ai`: 9 → 8 (la fila `SS` de U1) |
| `campos_mezclados` | `campo_separado` = falso | PA2, solo el campo `drugname_norm` | `pa_origen` `conflicto`: 1 → 2 (U3 empareja con el señuelo) |
| `contar_filas_pa` | `contar` = `"filas"` | Pares distintos por reporte también por principio activo (PA5, amenaza 5 del dictamen previo de la 1.1), `desproporcion.py:pares_por_caso` | a de PU (`principio uno` con `reaccion pa uno`): 5,5 → 6,5 (U5 tiene dos filas `PS` con ese principio activo) |
| `unidad_sin_tipo` | `unidad_con_tipo` = falso | PA5, `unidad_tipo` (D2), `src/analisis/desproporcion.py:con_unidad_pa`; la unidad es solo el nombre, sin tipo ni RxCUI | `farmaco colision` con `reaccion pa cuatro` entra con a = 4,5 (PC y GC fundidas) |
| `unidad_sin_rxcui` | `unidad_con_rxcui` = falso | PA5, `rxcui_pa` en la clave (revisión de método de la 1.1), `desproporcion.py:CLAVE_PA` y `con_unidad_pa` | `principio uno` con `reaccion pa tres` entra con a = 4,5 (PT y PR fundidas) |
| `ic025+` | `ic025_umbral` = 0 + 0,025 | `senal.ic025_umbral` en `desproporcion.py:columnas_bcpnn` (1.4) | I0+ (ALEPH) `ic_significativo`: sí → no; señales BCPNN 8 → 7 |
| `ic025-` | `ic025_umbral` = 0 − 0,025 | `desproporcion.py:columnas_bcpnn` | I0− (GIMEL) `ic_significativo`: no → sí; 8 → 9 |
| `ic_sin_contraccion` | `ic_alfa` = 0 | +½ en O y en E del IC, `desproporcion.py:columnas_bcpnn` (δ sigue con O + ½) | I0− (GIMEL) `ic_significativo`: no → sí, y todos los `ic` e `ic025` |
| `ic_celdas_corregidas` | `ic_celdas_corregidas` = verdadero | O y E con las casillas corregidas (D4), es decir, el IC calculado después de la corrección de 0,5 en `desproporcion.py:calcular_senales` | I0− (GIMEL) `ic_significativo`: no → sí, y todos los `ic` |
| `ic025_aproximado` | `ic025_ecuacion_13` = verdadero | δ exacta (ADR 0103) cambiada por la ecuación 13 de Norén et al. (2013) en `desproporcion.py:delta_ic025` | I0+ (ALEPH) `ic_significativo`: sí → no (δ₁₃(6) − δ(6) = 0,0391 > 0,0093), y todos los `ic025` |
<!-- referencia:mutaciones:fin -->

## Mutaciones reales

`pytest tests/test_referencia_pipeline.py -q --referencia-mutaciones` copia `src/` y `config.toml` a una carpeta temporal, cambia un texto exacto en la copia (nunca en el árbol de trabajo) y lanza el pipeline entero sobre la muestra con el lanzador y su candado. La mutación cuenta como detectada si el lanzador termina con 0 y cambian las cifras previstas del esperado. Una que no cambie nada es la puerta P5 (disparador T2). Cada una cuesta una ejecución completa, de unos 5 a 8 minutos.

| Mutación | Fichero y cambio | Cifras previstas | Cifras del esperado que cambian (5/12/2026) |
| --- | --- | --- | --- |
| `prr_min_mas` | `config.toml`: `prr_min` 2,0 → 2,01 (+0,5 %) | P+ (LAMBDA) `es_senal`: sí → no; señales 7 → 6 | 3 |
| `prr_min` | `config.toml`: `prr_min` 2,0 → 1,99 (−0,5 %) | P− (MU) `es_senal`: no → sí; señales 7 → 8 | 3 |
| `parentesis` | `src/curacion/curar_drug.py`: sin quitar los paréntesis de `drugname` | ALFA se parte en variantes; además N pasa de 1030 a 1032 y eso mueve MU, XI y PI | 105 |
| `d_corregida` | `src/analisis/desproporcion.py` (hasta la 1.1, `prr_ror.py`): d real + 0,5 en lugar de d real − 1 | `d_corregida`, MU (`es_senal`) y PI (`ror_significativo`) | 92 |

**1.1:** el texto de `parentesis` es el de `curar_drug.py` de la 1.0. Cuando la 1.1 cambie esa línea (paso 6), el texto de la mutación cambia con ella y su efecto previsto es el de `sin_parentesis` de arriba (ALFA 13,5 → 11,5 y N 1030 → 1032). No se ha ejecutado ninguna mutación real con la muestra de la 1.1.

Con las mismas mutaciones, el modelo en pandas de `calculo_independiente.py` da exactamente los mismos conteos (3, 3, 105 y 92) y las mismas rutas. Con la muestra ampliada de la 1.0 el modelo da 3, 3, 111 y 97 (antes, 3, 3, 105 y 92); las cifras y las columnas de esta tabla son las de la 0.5 y la ejecución real con la muestra nueva queda por hacer (paso 3 de la 1.0). Esa coincidencia indica que el modelo en pandas responde como el pipeline a estas cuatro mutaciones, y da crédito a las 25 mutaciones del modelo (F2). No demuestra que el oráculo y el pipeline estén libres de un error común: eso lo acota el recálculo a ciegas de metodo (F3), y solo en oro.

Código de cada ejecución: el del pipeline, igual que en `main` (`77dd4bd`), con `git diff main` vacío, que comprueba la propia ejecución; la muestra y los oráculos, los del preregistro (`48c0f4b`). La prueba: `prr_min`, `parentesis` y `d_corregida` corrieron con la de `d9d5602`, y `prr_min_mas` con el árbol sin commitear sobre `488c62f`, que se commiteó tal cual en `0d12f7b`. N y `d_corregida` no los escribe `prr_ror.py`: los deriva la prueba desde plata y desde las casillas de oro.

## Estado de la 1.0

- El paso 2 de la 1.0 pone en el pipeline lo que la muestra y el esperado ya fijaban: la tabla de bronce `deleted` (17 tablas en la prueba, con las 7 de ASCII, las 8 de plata y `senales_prr_ror`), la exclusión antes de deduplicar, el desempate total, `HR` con 8760 horas por año y la edad sin unidad nula. La prueba compara también el bloque `eliminados` del esperado (menos `lineas_descartadas_vacias`, que no llega a la tabla: se cuenta en el log de la ingesta).
- La huella (`huella.json`) se regeneró con `--huella-nueva` fuera del repo y se sustituyó a mano.
- El arnés `tests/test_referencia_pipeline.py` compara la tabla `deleted` por `trimestre_lista` y no por `trimestre`.
- Las filas hijas del empate (mismo `primaryid` en dos trimestres) se conservan en las dos, porque A1 alinea por `primaryid`. Con datos reales sobran unas 2.500 filas hijas en total (medido el 12/12 en raw); es un fallo anterior a la 1.0 que esta no corrige y consta en «Fallos conocidos» de `docs/criterio.md`. Si cambia, cambia `esperado.json` y se anota aquí.
- El valor de `HR` (8760) está a mano en los dos oráculos; `tests/test_referencia.py` comprueba que coincide con `[curacion] horas_por_anio`. Lo mismo con las 9 cifras máximas de un id de eliminados y `[ingesta] eliminados_max_cifras`.

## Estado de la 1.1

- La muestra, el diccionario sintético, los dos oráculos y `esperado.json` aplican ya R2, R5 y R6 corregidas, R8 y PA1–PA4 según el dictamen previo de la 1.1 (`docs/ciencia/2026-12-17_1.1-dictamen-previo.md`), calculados sin el código del pipeline. `curar_drug.py` todavía no: hasta que el paso 6 lo cambie (columnas `prod_ai_norm`, `rxcui_pa`, `principio_activo` y `pa_origen` en `drug_curado`), la prueba de extremo a extremo falla en plata y en ALFA. Es lo esperado y la huella (`huella.json`) se regenera en ese mismo commit.
- Paso 7: `prr_ror.py` escribe además `oro/senales_principio_activo` con la función de `src/analisis/desproporcion.py`, la misma que escribe `senales_prr_ror` (PA5). Los dos oráculos la calculan aparte y `calcular_esperado.py` la contrasta con «Oro por principio activo»; la prueba de extremo a extremo compara sus cifras y su huella (18 tablas: 8 de bronce, 8 de plata y 2 de oro). `senales_prr_ror` no cambia: su bloque del esperado es el mismo que antes del paso 7.
- `ambiguo` en el diccionario: una fila con `metodo` = `ambiguo` y `rxcui_pa` = `0` (RxNorm no usa el 0). Así la curación distingue `ambiguo` de `sin_pa` sin otra fuente que el diccionario. `src/ingesta/fuentes/rxnorm.py` hoy no escribe los ambiguos (`descargar` los deja fuera) y `asignar` no los distingue: lo tiene que recoger quien construye el diccionario.
- `prod_ai_norm` (R8) y la clave de `rxnorm.clave_prod_ai` coinciden en todo lo que la muestra ejercita. Difieren en un `prod_ai` con un componente de caracteres de control: aquí la clave entera es nula (todo o nada), y `clave_prod_ai` descarta ese componente y se queda con el resto.
- Un principio activo agrupado no dice nada de causalidad, y una combinación no se reparte entre sus componentes.
- Revisión de método de la 1.1: el diccionario real tiene dos nombres con dos RxCUI (`betamethasone`, 1514 y 1007039; `meningococcal group B vaccine`, 1593128 y 1601401), que con la clave (`unidad_tipo`, `unidad`) se fundían. La clave de `senales_principio_activo` pasa a (`unidad_tipo`, `unidad`, `rxcui_pa`), con `rxcui_pa` nulo en `sin_pa`. En la muestra, 990003 se llama ahora `principio uno` (caso PR); cambian `esperado.json` (la columna `rxcui_pa` en oro y el nombre de T5 y T6 en plata) y la huella, en el mismo commit. Las cifras de `senales_prr_ror` no cambian.

## Estado de la 1.4 (pasos 2 y 4)

- La muestra lleva el par I0± (ALEPH y GIMEL, ver «Diseño»): `generar_muestra.py` comprueba con `Decimal` (forma cerrada con erf, δ por bisección) que el IC025 de I0+ está en [+0,005; +0,020] y el de I0− en [−0,020; −0,005], que ninguna otra combinación diseñada está a menos de 0,05 de cero y que los dos miembros comparten `es_senal` y `ror_significativo`. En el paso 2 era solo diseño; el paso 4 (abajo) añade el cálculo.
- `esperado.json` se regeneró con `calcular_esperado.py`; cambian las cifras de oro (15 → 17 combinaciones en `senales_prr_ror` y 16 → 18 en `senales_principio_activo`) y el reparto de plata por el relleno desplazado. Las cifras de «Mutaciones» que cambian están actualizadas arriba; las de «Mutaciones reales» son las de la 0.5 y no se han vuelto a ejecutar.
- La prueba de extremo a extremo (`pytest tests/test_referencia_pipeline.py -q --referencia`, con el lanzador y su candado, 335 s, MemAvailable mínimo 16,0 GB) pasa con la muestra y el esperado nuevos. La huella (`huella.json`) se regeneró con `--huella-nueva` fuera del repo y se sustituyó a mano; solo cambian hashes de tablas de plata y de oro. Cambiará de nuevo en el paso 4, con las columnas BCPNN.
- **Paso 4.** `src/analisis/desproporcion.py` calcula `ic`, `ic025` e `ic_significativo` en las dos tablas de oro (`columnas_bcpnn`, con δ(a) exacta en el driver y unida con broadcast; ADR 0103). Los dos oráculos las calculan aparte: `calcular_esperado.py` con la forma cerrada con erf en `Decimal` invertida por Newton (el generador usa la misma forma por bisección) y `calculo_independiente.py` con la forma cerrada en coma flotante (`math.erf`) invertida por bisección; el pipeline, con la serie y la fracción continua de la gamma regularizada y Newton. `ic` e `ic025` se comparan con tolerancia **absoluta** de 1e-9 (`TOLERANCIA_IC` en `calculo_independiente.py`), porque cruzan el cero. Las tablas «Diseño» y «Oro por principio activo» llevan la columna `ic_significativo`, que `calcular_esperado.py` contrasta. Entran las cinco mutaciones BCPNN del modelo en pandas (arriba); las reales (`ic025_aproximado` e `ic_celdas_corregidas`) son el paso 6. Las cifras de oro que ya existían no cambian: el esperado solo añade columnas y recuentos. La huella se regeneró otra vez con `--huella-nueva` fuera del repo y se sustituyó a mano: solo cambian `senales_prr_ror` y `senales_principio_activo` (columnas, esquema y hashes de filas; el número de filas no). La prueba de extremo a extremo pasa con el esperado nuevo (20 pasan y 7 se saltan, 326 s, MemAvailable mínimo 16,1 GB), así que el pipeline da `ic` e `ic025` a menos de 1e-9 del oráculo `Decimal` en las 17 + 18 filas de oro.
- **Paso 6 (29/12/2026).** Las dos mutaciones reales del BCPNN se ejecutaron sobre el código de `7032b7d` y las dos se detectan, con el lanzador en código 0 y las cifras previstas movidas (`pytest tests/test_referencia_pipeline.py -q --referencia-mutaciones -k "ic025_aproximado or ic_celdas_corregidas or arbol_de_trabajo"`, 5 pasan, 817 s; el árbol de trabajo queda igual). `ic025_aproximado` (ecuación 13 en lugar de δ exacta): cambian 43 cifras del esperado y 2 tablas de la huella, entre ellas ALEPH `ic_significativo`; 417 s, MemAvailable mínimo 17,1 GB. `ic_celdas_corregidas` (O y E con las casillas corregidas): cambian 78 cifras y 2 tablas, entre ellas GIMEL `ic_significativo`; 397 s, MemAvailable mínimo 15,7 GB. Las otras cuatro mutaciones reales, las de la tabla, no se han repetido.
