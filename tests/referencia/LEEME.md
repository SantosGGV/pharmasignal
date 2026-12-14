# Prueba de referencia · muestra sintética (tarea 0.5)

**Los datos de esta carpeta son sintéticos.** Fármacos, reacciones, indicaciones y casos son inventados: no hay ningún caso real ni ningún término de MedDRA. Solo las cabeceras vienen de la FDA: son los nombres de campo de sus extractos públicos de FAERS. El resto es inventado. Las «señales» de la muestra son artefactos de su diseño y no significan nada clínico. **Una señal es una hipótesis de trabajo, no una prueba de causalidad.**

## Alcance

La prueba comprueba que, sobre una muestra sintética, ingesta, curación y `prr_ror.py` dan las cifras calculadas a mano según este documento. No valida el criterio, no protege las cifras reales y no dice nada de causalidad.

Se ejecutan, con el lanzador y sobre una base temporal: `ingesta_faers.py`; `curar_demo.py`, `curar_drug.py`, `curar_reac.py`, `curar_outc.py`, `curar_indi.py`, `curar_ther.py`, `curar_rpsr.py` y `curar_geografia.py`, en ese orden; y `prr_ror.py`. Lo que queda fuera y su motivo está en `[[referencia.fuera]]` de `config.toml`.

### Lo que no cubre

1. **Scripts fuera del alcance:** `validar_curacion.py`; `analisis_geografico.py` (con el umbral de a ≥ 5 en España, la falta de ROR, el N distinto y la divergencia); `analisis_temporal.py`, `familias.py` y los dos `analisis_explorador*.py`; `validar_senales.py`; `traducir_terminos.py` y `trad_terminos`; los listados de consola, entre ellos el filtro de triviales con `a + b ≥ 200` sobre valores corregidos; la interfaz, con el respaldo de 20 casos y `consultas_explorador.py`.
2. **Copias de la fórmula:** `medir_escalabilidad.py` tiene la suya. Si la 1.4 corrige `prr_ror.py` y olvida esa copia, esta prueba no lo verá.
3. **Escala:** particiones, *broadcast*, memoria, rendimiento y el orden no determinista que solo aparece con muchos datos.
4. **Datos reales:** los duplicados entre `caseid` distintos (1.7 y 1.8), los caracteres no ASCII, las comillas y las barras invertidas dentro de un campo, los tabuladores y otros espacios que no son el espacio ASCII (la muestra solo usa el espacio), los sinónimos y marcas de un mismo fármaco (1.1), las versiones de MedDRA y los trimestres de 2026. Tampoco ids de eliminados no numéricos o de más de 9 cifras (el dictamen de la 1.0 los guarda con `valido = false` y los hace fallo de un control; la muestra no tiene ninguno), un empate dentro del mismo trimestre y `primaryid` (el hash de la fila no se ejercita), ni valores no numéricos en `age`, `caseversion` o `primaryid`.
5. **Cambios menores que la resolución declarada** de cada umbral (abajo) y el cambio de ≥ por > en PRR, χ² y ROR: un PRR exactamente igual a 2 es imposible con esta corrección, y en χ² y en el IC la igualdad exacta no se puede fijar en coma flotante. El operador solo se prueba en a ≥ 3.
6. **La validez del método:** sensibilidad y especificidad frente a una referencia (1.9 y 1.10) y los sesgos de notificación (infranotificación, notoriedad, enmascaramiento, sesgo por indicación, notificación estimulada y el subconjunto filtrado de España), que una prueba de software con datos sintéticos no puede medir.
7. **Las cifras reales** (868.093 combinaciones, 460.897 señales según el criterio PRR, 459.213 confirmadas y N): las protegen `git diff main`, las versiones Delta y `scripts/comparar_tablas.py`, no esta prueba.

## Ficheros

- `generar_muestra.py`: genera la muestra con la biblioteca estándar, de forma determinista y sin leer `data/raw`. Antes de escribir comprueba el diseño (abajo) con aritmética exacta y falla si no se cumple. Se ejecuta con `python tests/referencia/generar_muestra.py`.
- `muestra/faers_ascii_2025q{2,3}/ASCII/{DEMO,DRUG,REAC,OUTC,INDI,THER,RPSR}25Q{2,3}.txt`: la muestra. Ningún fichero pasa de 1024 KB.
- `calcular_esperado.py`: calcula `esperado.json` con la biblioteca estándar, sin importar `src/`, `pyspark`, `scripts/` ni el generador. Lee la muestra partiendo por `$`, aplica la especificación de plata de este documento y la fórmula de `docs/criterio.md` con los umbrales de su tabla `criterio:valores`. `Fraction` en conteos, PRR, ROR y χ² y `Decimal` a 50 cifras en el IC; pasa a float solo al escribir. Antes de devolver nada contrasta N y cada fila con la tabla de diseño de abajo. Se ejecuta con `python tests/referencia/calcular_esperado.py`; con `--d-corregida` imprime el resultado con d real + 0,5 y no escribe.
- `calculo_independiente.py`: segundo cálculo, en pandas y en coma flotante, escrito aparte del esperado y sin importar `src/`, `pyspark`, `scripts/`, el generador ni `calcular_esperado.py`. Lee con `read_csv(sep="$", dtype=str, keep_default_na=False)` y convierte a mano solo el campo vacío en nulo, como Spark (la muestra tiene el país «NA»). `calcular(muestra, **reglas)` devuelve la estructura de `esperado.json` sin sus textos; cada regla es un argumento, que es lo que usan las mutaciones (abajo).
- `esperado.json`: umbrales de `[senal]` y `trimestres_recodificados`; filas de bronce; agregados de plata (filas, `primaryid` distintos, roles, `drugname_norm`, `pt_norm`, sexo, edad, países, `nivel_geografico`, `geo_analizable` y las tablas de desenlace, indicación, terapia y fuente); oro con N, combinaciones, señales según el criterio PRR, ROR significativos, los dos a la vez y cada fila; los eliminados (`bronce.deleted` y `eliminados`: líneas con id, líneas vacías descartadas, `caseid` distintos, con y sin `DEMO`, reaparecidos, filas de `DEMO` y casos excluidos, y los casos de antes y de después de excluir; 1.0), las edades `HR` convertidas y con unidad nula (1.0), el interruptor `d_corregida` (falso) y `fallos_fijados`: cada fallo conocido de `docs/criterio.md` que el esperado reproduce, con su regla, el inicio literal de su fila en «Fallos conocidos», su tarea destino y lo que deja en la muestra.
- `muestra/faers_ascii_2025q2/DELETED/DELETE25Q2.txt` y `muestra/faers_ascii_2025q3/Deleted/ADR25Q3DeletedCases.txt` (1.0): las listas de casos eliminados, solo con cifras, espacios y tabuladores. Un solo `caseid` repite `caseversion` entre trimestres, a propósito (el empate).
- `.gitattributes`: `muestra/** -text`, para que git no pase el CRLF de DRUG a LF (el `.gitattributes` de la raíz normaliza todo a LF).
- `tests/test_referencia.py`: la muestra coincide byte a byte con el generador, es solo ASCII con nombres inventados, (`caseid`, `caseversion`) no se repite en DEMO entre trimestres, git no normaliza sus fines de línea, el generador y `calcular_esperado.py` solo importan la biblioteca estándar, el esperado se regenera igual y registra los umbrales de `config.toml`, cada fallo fijado tiene su fila en «Fallos conocidos» y las medidas cuadran con valores calculados a mano (a pequeño, b = 0, c = 0 y una tabla muy desequilibrada); el cálculo en pandas da el esperado (enteros, booleanos y textos exactos y float con `referencia.rtol`), cada mutación mueve su cifra y ninguno de los tres oráculos importa el pipeline (`ast`).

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
| R2 | `drugname_norm`, paso 1: se quita cada paréntesis cerrado con su contenido y los espacios que lo preceden (`\s*\(.*?\)`, el más corto, en todo el nombre). Un paréntesis sin cerrar se queda | `src/curacion/curar_drug.py:104` |
| R3 | Paso 2: minúsculas | `src/curacion/curar_drug.py:103` |
| R4 | Paso 3: se recorta | `src/curacion/curar_drug.py:103` |
| R5 | Paso 4: se quitan los `.`, `,` y `;` del final (`[.,;]+$`). Los guiones no se quitan | `src/curacion/curar_drug.py:106` |
| R6 | Paso 5: cada tramo de espacios pasa a un solo espacio (`\s+` → ` `). No se vuelve a recortar: «FARMACO ALFA .» acaba en `farmaco alfa ` con un espacio final | `src/curacion/curar_drug.py:109-110` |
| R7 | Se descartan las filas con `drugname_norm` nulo o vacío («(50 MG)», «.», «(10 MG).», solo espacios o nulo) | `src/curacion/curar_drug.py:118-120` |
| P1 | `pt_norm`: cada tramo de espacios pasa a uno, minúsculas y se recorta. Se descartan las filas con `pt_norm` nulo o vacío | `src/curacion/curar_reac.py:73-78`, `:85-87` |
| O1 | `outc_cod_norm`: recortado y en mayúsculas; se descartan nulo y vacío | `src/curacion/curar_outc.py:54-56`, `:63-65` |
| N1 | `indi_pt_norm`: espacios colapsados, minúsculas y recortado; se descartan nulo y vacío | `src/curacion/curar_indi.py:60-65`, `:72-74` |
| T1 | `start_dt_parsed` y `end_dt_parsed` como `yyyyMMdd`; `duracion_dias` = fin − inicio en días, nula fuera de [0, 7300]; no se descarta ninguna fila | `src/curacion/curar_ther.py:65-75`, `:81-87` |
| S1 | `rpsr_cod_norm`: recortado y en mayúsculas; se descartan nulo y vacío | `src/curacion/curar_rpsr.py:53-55`, `:62-64` |
| G1 | `nivel_geografico`, sobre `reporter_country` ya normalizado: `EU` → `SUPRANACIONAL`; `COUNTRY NOT SPECIFIED` o `A1` → `NO_ESPECIFICADO`; nulo → `NO_ESPECIFICADO`; cualquier otro, también el texto vacío y `NA` (Namibia), → `NACIONAL` | `src/curacion/curar_geografia.py:68`, `:71`, `:78-86` |
| G2 | `geo_analizable`: falso si `trimestre` está en `geografia.trimestres_recodificados` (`2025q3`); verdadero en los demás | `src/curacion/curar_geografia.py:65`, `:90-94` |

## Oro

Sale solo de `docs/criterio.md`, secciones «Tabla 2x2 y corrección» y «Señal global», con los umbrales de su tabla `criterio:valores` y el sospechoso primario de «Datos que entran». No se copia nada de `prr_ror.py`. Se reproduce el comportamiento actual, incluido el fallo conocido de d = d real − 1 (destino 1.4).

En la tabla de diseño, A, B y C son las casillas reales (antes de corregir): A, los reportes con el fármaco como `PS` y la reacción; B, los del fármaco sin la reacción; C, los de la reacción sin el fármaco; y D = N − A − B − C, todos sobre los reportes que forman al menos un par.

## Diseño

**N = 1030** reportes con al menos un par. Lo que no es un caso del diseño son reportes de relleno: cada uno tiene un fármaco y una reacción propios (a = 1) y, si hace falta, lleva además la reacción de una combinación para darle su C. El generador comprueba que las únicas combinaciones con a ≥ 3 son las de esta tabla.

Margen: cada combinación está a más del 5 % de cada umbral, salvo el miembro de un par en el umbral de su par, que está a entre 1e-6 y el 0,5 %. Así, mover un umbral en su resolución cambia solo un miembro de su par.

<!-- referencia:diseno:inicio -->
| Caso | Fármaco y reacción | Qué aísla | A | B | C | D | `es_senal` | `ror_significativo` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | ALFA | Señal clara; lleva los casos de curación | 10 | 4 | 4 | 1012 | sí | sí |
| S2 | BETA | a = 3 justo, señal por PRR y χ² | 3 | 1 | 1 | 1025 | sí | sí |
| S3 | GAMMA | PRR < 2 con a ≥ 3 | 4 | 6 | 300 | 720 | no | no |
| S4 | DELTA | PRR ≥ 2 y χ² < 4 | 3 | 1 | 319 | 707 | no | no |
| S5 | EPSILON | `es_senal` sin `ror_significativo` | 3 | 1 | 283 | 743 | sí | no |
| S6 | ETA | `ror_significativo` sin `es_senal` | 24 | 6 | 550 | 450 | no | sí |
| S7 | THETA | a = 2: fuera de la tabla; con a ≥ 2 sería señal por PRR y χ² | 2 | 1 | 1 | 1026 | fuera | fuera (su IC supera 1) |
| B0 | IOTA | b real = 0 | 4 | 0 | 3 | 1023 | sí | sí |
| C0 | KAPPA | c real = 0 | 4 | 3 | 0 | 1023 | sí | sí |
| P+ | LAMBDA | PRR justo por encima de 2 | 13 | 1 | 456 | 560 | sí | sí |
| P− | MU | PRR justo por debajo de 2 | 13 | 1 | 457 | 559 | no | sí |
| X+ | NU | χ² justo por encima de 4 | 3 | 1 | 298 | 728 | sí | no |
| X− | XI | χ² justo por debajo de 4 | 3 | 1 | 299 | 727 | no | no |
| I+ | OMICRON | IC inferior justo por encima de 1 | 11 | 2 | 546 | 471 | no | sí |
| I− | PI | IC inferior justo por debajo de 1 | 11 | 2 | 547 | 470 | no | no |
| H5 | OMEGA | a = 3 sin ningún eliminado en a, a + b ni a + c; lleva un `HR` y una edad sin unidad (1.0) | 3 | 1 | 1 | 1025 | sí | sí |
| Testigo | RHO | Solo `PS`: con todos los roles, a = 4 | 2 | 0 | 2 | 1026 | fuera | fuera |

En cada par cambian solo C (en una unidad) y la columna que decide su umbral: `es_senal` en PRR y χ², `ror_significativo` en el IC. La otra columna es igual en los dos miembros. En el código del generador los pares se escriben `P-`, `X-` e `I-`.

En ALFA, C = 4 son los tres reportes de «FARMACO ALFA .», «FARMACO ALFA-» y «FARMACO ALFA (50 MG» y uno de relleno. Ningún otro par fármaco-reacción pasa de a = 2.
<!-- referencia:diseno:fin -->

### Casos de curación

Todos están dentro de las combinaciones de arriba o fuera de N, y cada uno mueve una cifra si su regla cambia.

| Caso | Regla | Dónde | Efecto según la especificación |
| --- | --- | --- | --- |
| Variantes «FARMACO ALFA (50 MG).», «farmaco  alfa», «  Farmaco Alfa  », «FARMACO ALFA;», «FARMACO ALFA,», «FARMACO ALFA (COMPRIMIDOS) (10 MG)» | R2–R6 | A de ALFA | Todas dan `farmaco alfa` |
| «FARMACO ALFA .», «FARMACO ALFA-» y «FARMACO ALFA (50 MG» | R6, R5 y R2 | C de ALFA | Dan `farmaco alfa `, `farmaco alfa-` y `farmaco alfa (50 mg`: tres fármacos distintos de `farmaco alfa`, con a = 1 |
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
- `casos_min` se prueba con S2 (a = 3), S7 (a = 2) y el testigo RHO (a = 2): con 4 salen S2, S4, S5, X+ y X−; con 2 entran S7 y RHO como señales.
<!-- referencia:resolucion:fin -->

## Mutaciones

Cada mutación modela una regla del pipeline como un argumento de `calcular()` en `calculo_independiente.py`, y la muestra está diseñada para que cada una mueva al menos una cifra. `test_la_muestra_detecta_cada_cambio` comprueba la cifra de la última columna, con su valor en el esperado y con la mutación, y que hay al menos una diferencia fuera de los umbrales registrados. `test_mutaciones_cubren_el_leeme` comprueba que esta tabla y la parametrización tienen las mismas mutaciones en el mismo orden. Son mutaciones del modelo en pandas; las del código real están en «Mutaciones reales».

<!-- referencia:mutaciones:inicio -->
| Id | Argumento de `calcular` | Modela (fichero y regla) | Cifra que mueve: antes → después |
| --- | --- | --- | --- |
| `prr+` | `prr_min` = 2 · 1,005 | `senal.prr_min` en `src/analisis/prr_ror.py:201` | P+ (LAMBDA) `es_senal`: sí → no; señales 8 → 7 |
| `prr-` | `prr_min` = 2 · 0,995 | `prr_ror.py:201` | P− (MU) `es_senal`: no → sí; señales 8 → 9 |
| `chi2+` | `chi2_min` = 4 · 1,005 | `senal.chi2_min` en `prr_ror.py:203` | X+ (NU) `es_senal`: sí → no |
| `chi2-` | `chi2_min` = 4 · 0,995 | `prr_ror.py:203` | X− (XI) `es_senal`: no → sí |
| `ic+` | `ror_ic_inf_umbral` = 1,005 | `senal.ror_ic_inf_umbral` en `prr_ror.py:205-206` | I+ (OMICRON) `ror_significativo`: sí → no; ROR significativos 9 → 8 |
| `ic-` | `ror_ic_inf_umbral` = 0,995 | `prr_ror.py:205-206` | I− (PI) `ror_significativo`: no → sí; 9 → 10 |
| `casos_min+1` | `casos_min` = 4 | `senal.casos_min` en `prr_ror.py:138` y `:202` | Combinaciones 15 → 9 (salen S2, S4, S5, X+, X− y H5) |
| `casos_min-1` | `casos_min` = 2 | `prr_ror.py:138` y `:202` | Combinaciones 15 → 17 (entran S7 y RHO, las dos señal) |
| `sin_correccion` | `correccion` = 0 | +0,5 en `prr_ror.py:148-154` | B0 (IOTA) `ror_significativo`: sí → no (b = 0 da ROR infinito y un IC sin definir); señales 8 → 10 y todos los valores |
| `d_corregida` | `d_corregida` = verdadero | d en `prr_ror.py:152-154`, fallo conocido con destino 1.4 | d de S2 (BETA): 1024 → 1025,5, y todas las medidas de las 15 combinaciones |
| `chi2_n_mas_medio` | `chi2_n_extra` = 0,5 | N del χ² en `prr_ror.py:186-194` | χ² de S2 (BETA): 502,592989 → 502,836960, y los 15 χ² |
| `chi2_yates` | `yates` = verdadero | χ² sin Yates en `prr_ror.py:186-194` | X+ (NU) `es_senal`: sí → no (también S5); señales 8 → 6 y todos los χ² |
| `n_demo_curado` | `n_base` = `"demo"` | N en `prr_ror.py:105` | N: 1030 → 1039 (los 9 reportes sin pares) |
| `contar_filas` | `contar` = `"filas"` | Pares distintos dentro del reporte, `prr_ror.py:87-100`, y `countDistinct` en `:114-123`: se cuentan filas de pares y no reportes. Quitar solo los `.distinct()` no movería nada, porque `countDistinct` ya cuenta reportes | a de S1 (ALFA): 10,5 → 13,5, por el reporte con `PS` y reacción repetidos |
| `todos_los_roles` | `roles` = todos | Solo `PS` en `prr_ror.py:87` | RHO entra con a = 4,5 (4 reales); combinaciones 15 → 16 |
| `sin_deduplicar` | `deduplicar` = falso | `src/curacion/curar_demo.py:56-65` | N: 1030 → 1033 (vuelven la v9, la v1 con ZETA y la v1 de ES), y a, b y c de ALFA |
| `caseversion_texto` | `caseversion_texto` = verdadero | `curar_demo.py:57` y `:62` | a de S1 (ALFA): 10,5 → 9,5 (queda la v9 y no la v10) |
| `sin_alinear` | `alinear` = falso | `src/curacion/curar_drug.py:71` y `src/curacion/curar_reac.py:63` | THETA entra con a = 3,5 (3 reales, con la huérfana); N 1030 → 1039 (3 versiones antiguas, la huérfana y 5 reportes de eliminados) |
| `sin_parentesis` | `quitar_parentesis` = falso | `curar_drug.py:104` | a de S1 (ALFA): 10,5 → 8,5; N 1030 → 1032 («(50 MG)» y «(10 MG).» dejan de descartarse) |
| `pt_sin_minusculas` | `pt_minusculas` = falso | `curar_reac.py:75` | Las 15 reacciones pasan a mayúsculas y ALFA se parte: `farmaco alfa` con `REACCION ALFA` tiene a = 8,5 |
| `trimestres_recodificados_vacio` | `trimestres_recodificados` = `[]` | `curar_geografia.py:90-94` | `geo_analizable` verdadero: 517 → 1039 (solo plata) |
| `sin_eliminados` | `excluir_eliminados` = falso | E1, antes de `curar_demo.py:56-65` (1.0) | N: 1030 → 1034 (vuelven E1, E2, E3 y el reaparecido); ALFA: a 10,5 → 12,5; señales 8 → 10 |
| `hr_sin_convertir` | `hr_a_anos` = falso | D2, `HR` (1.0): `curar_demo.py:70-78` | `age_hr_convertidas` 59 → 0 y las `age_years` nulas 461 → 520 |
| `horas_8766` | `horas_por_anio` = 8766 | divisor de `HR` (1.0) | la edad de 36 horas: 36 / 8760 = 0,004109589 → 0,004106776 (un reporte menos con el valor del esperado) |
| `empate_trimestre_asc` | `desempate_trimestre` = `"asc"` | desempate de D1 (1.0) | el empate de `caseversion` queda con 2025q2 (FR) y no con 2025q3 (DE): DE 72 → 71 y FR 71 → 72 |
<!-- referencia:mutaciones:fin -->

## Mutaciones reales

`pytest tests/test_referencia_pipeline.py -q --referencia-mutaciones` copia `src/` y `config.toml` a una carpeta temporal, cambia un texto exacto en la copia (nunca en el árbol de trabajo) y lanza el pipeline entero sobre la muestra con el lanzador y su candado. La mutación cuenta como detectada si el lanzador termina con 0 y cambian las cifras previstas del esperado. Una que no cambie nada es la puerta P5 (disparador T2). Cada una cuesta una ejecución completa, de unos 5 a 8 minutos.

| Mutación | Fichero y cambio | Cifras previstas | Cifras del esperado que cambian (5/12/2026) |
| --- | --- | --- | --- |
| `prr_min_mas` | `config.toml`: `prr_min` 2,0 → 2,01 (+0,5 %) | P+ (LAMBDA) `es_senal`: sí → no; señales 7 → 6 | 3 |
| `prr_min` | `config.toml`: `prr_min` 2,0 → 1,99 (−0,5 %) | P− (MU) `es_senal`: no → sí; señales 7 → 8 | 3 |
| `parentesis` | `src/curacion/curar_drug.py`: sin quitar los paréntesis de `drugname` | ALFA se parte en variantes; además N pasa de 1030 a 1032 y eso mueve MU, XI y PI | 105 |
| `d_corregida` | `src/analisis/prr_ror.py`: d real + 0,5 en lugar de d real − 1 | `d_corregida`, MU (`es_senal`) y PI (`ror_significativo`) | 92 |

Con las mismas mutaciones, el modelo en pandas de `calculo_independiente.py` da exactamente los mismos conteos (3, 3, 105 y 92) y las mismas rutas. Con la muestra ampliada de la 1.0 el modelo da 3, 3, 111 y 97 (antes, 3, 3, 105 y 92); las cifras y las columnas de esta tabla son las de la 0.5 y la ejecución real con la muestra nueva queda por hacer (paso 3 de la 1.0). Esa coincidencia indica que el modelo en pandas responde como el pipeline a estas cuatro mutaciones, y da crédito a las 25 mutaciones del modelo (F2). No demuestra que el oráculo y el pipeline estén libres de un error común: eso lo acota el recálculo a ciegas de metodo (F3), y solo en oro.

Código de cada ejecución: el del pipeline, igual que en `main` (`77dd4bd`), con `git diff main` vacío, que comprueba la propia ejecución; la muestra y los oráculos, los del preregistro (`48c0f4b`). La prueba: `prr_min`, `parentesis` y `d_corregida` corrieron con la de `d9d5602`, y `prr_min_mas` con el árbol sin commitear sobre `488c62f`, que se commiteó tal cual en `0d12f7b`. N y `d_corregida` no los escribe `prr_ror.py`: los deriva la prueba desde plata y desde las casillas de oro.

## Estado de la 1.0

- El paso 2 de la 1.0 pone en el pipeline lo que la muestra y el esperado ya fijaban: la tabla de bronce `deleted` (17 tablas en la prueba, con las 7 de ASCII, las 8 de plata y `senales_prr_ror`), la exclusión antes de deduplicar, el desempate total, `HR` con 8760 horas por año y la edad sin unidad nula. La prueba compara también el bloque `eliminados` del esperado (menos `lineas_descartadas_vacias`, que no llega a la tabla: se cuenta en el log de la ingesta).
- La huella (`huella.json`) se regeneró con `--huella-nueva` fuera del repo y se sustituyó a mano.
- El arnés `tests/test_referencia_pipeline.py` compara la tabla `deleted` por `trimestre_lista` y no por `trimestre`.
- Las filas hijas del empate (mismo `primaryid` en dos trimestres) se conservan en las dos, porque A1 alinea por `primaryid`. Con datos reales sobran unas 2.500 filas hijas en total (medido el 12/12 en raw); es un fallo anterior a la 1.0 que esta no corrige y consta en «Fallos conocidos» de `docs/criterio.md`. Si cambia, cambia `esperado.json` y se anota aquí.
- El valor de `HR` (8760) está a mano en los dos oráculos; `tests/test_referencia.py` comprueba que coincide con `[curacion] horas_por_anio`. Lo mismo con las 9 cifras máximas de un id de eliminados y `[ingesta] eliminados_max_cifras`.
