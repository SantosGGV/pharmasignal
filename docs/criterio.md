# Criterio de PharmaSignal

Este es el único documento que describe el criterio que afecta a las cifras. README, `CLAUDE.md` y los agentes enlazan aquí. Recoge lo que hace el código: si discrepan, manda el código y se corrige este documento. Cambiar el criterio cambia las cifras y pide su propia tarea.

**Una señal es una hipótesis de trabajo, no una prueba de causalidad, y una tasa de notificación no es una incidencia.**

El manual de usuario en PDF describe la versión `v1.0-tfb`; el criterio vigente está en este documento.

Las cifras se midieron el 06/11/2026 sobre los 24 trimestres 2020q1–2025q4, antes de los cambios de la tarea 0.8, partiendo del commit `8620744`. Versiones Delta: `bronce/demo` 4, `plata/demo_geo` 3, `plata/drug_curado` 5, `plata/reac_curado` 4, `oro/senales_prr_ror` 7 y `oro/geo_senales_espana` 6.

## Valores

`tests/test_criterio.py` falla si esta tabla y `config.toml` dejan de coincidir. Hay filas para todas las claves de estas cinco secciones.

<!-- criterio:valores:inicio -->
| Clave | Valor | Regla | Dónde se usa |
| --- | --- | --- | --- |
| `senal.prr_min` | `2.0` | PRR mínimo de una señal (≥), global y de España | `prr_ror.py`, `analisis_geografico.py` |
| `senal.casos_min` | `3` | Casos mínimos para evaluar una combinación global (≥) | `prr_ror.py`, `medir_escalabilidad.py` |
| `senal.chi2_min` | `4.0` | χ² mínimo de una señal (≥), global y de España | `prr_ror.py`, `analisis_geografico.py` |
| `senal.ror_ic_inf_umbral` | `1.0` | El límite inferior del IC95 del ROR debe superarlo (>) para `ror_significativo` | `prr_ror.py` |
| `senal.ic025_umbral` | `0.0` | El IC025 del BCPNN debe superarlo (>) para `ic_significativo` (1.4) | `prr_ror.py`, `senales_principio_activo` |
| `interfaz.min_casos_respaldo` | `20` | Casos mínimos de una «señal con respaldo» (≥) | `streamlit_app.py`, `validar_senales.py` |
| `listados.trivial_min_c` | `100` | Filtro de señales triviales: `c` corregida (≥) | `prr_ror.py` (consola), `streamlit_app.py` |
| `listados.trivial_min_reportes_farmaco` | `200` | Filtro de señales triviales: `a + b` corregidas (≥) | `prr_ror.py` (consola), `streamlit_app.py` |
| `geografia.min_casos_es` | `5` | Casos mínimos para evaluar una combinación en España (≥) | `analisis_geografico.py` |
| `geografia.min_casos_global` | `20` | Casos globales mínimos de los listados de consola: amplificadas (≥ 20) y atenuadas (≥ 100, el valor por 5). No filtra la tabla guardada | `analisis_geografico.py` |
| `geografia.min_casos_divergencia` | `30` | Casos mínimos en España para la divergencia (≥) | `analisis_geografico.py` |
| `geografia.min_global_divergencia` | `150` | Casos globales mínimos para la divergencia de fármacos (≥); en reacciones, el valor por 3 (450) | `analisis_geografico.py` |
| `geografia.min_reportes_pais` | `5000` | Notificaciones mínimas de un país en los rankings de geografía (≥) | `analisis_geografico.py`, `streamlit_app.py` |
| `geografia.ultimo_trimestre_es` | `"2025q2"` | Solo marca el último trimestre de España en la gráfica de evolución; no filtra datos. Desde la 0.6 también delimita qué trimestres tienen que estar clasificados: `trimestre_sin_clasificar` falla si hay un trimestre posterior sin clasificar | `streamlit_app.py`, `controles_trimestre.py` |
| `geografia.trimestres_recodificados` | `["2025q3", "2025q4"]` | Trimestres con `geo_analizable = False` | `curar_geografia.py`, `controles_trimestre.py` |
| `explorador.min_reportes_farmaco` | `5000` | Fármaco en los cruces del constructor y «Lectura fiable» (≥) | `analisis_explorador.py`, `analisis_explorador_cruces.py`, `consultas_explorador.py` |
| `explorador.min_casos_reaccion` | `1000` | Reacción en los cruces del constructor y «Lectura fiable» (≥) | `analisis_explorador.py`, `analisis_explorador_cruces.py`, `consultas_explorador.py` |
| `explorador.min_reportes_pais` | `10000` | País en los cruces del constructor (≥) | `analisis_explorador_cruces.py` |
<!-- criterio:valores:fin -->

Otros umbrales no están en `config.toml`:

- **Listados de consola:** `a ≥ 50` y `a ≥ 20` (GLP-1) en `prr_ror.py`, y `reportes ≥ 1000` en `analisis_geografico.py`.
- **Tablas guardadas del constructor, sin efecto en la señal:** `reportes ≥ 10` en `expl_farmaco_indicacion` (`analisis_explorador.py`), y las constantes `TOP_REACCIONES_POR_FARMACO` (15), `TOP_FARMACOS_POR_REACCION` (15) y `TOP_INDICACIONES_POR_FARMACO` (10) en `analisis_explorador_cruces.py`.
- **Fórmula:** la corrección de 0,5 y el 1,96 del IC95.
- **BCPNN (1.4):** α = ½ (Norén et al., 2013) y el nivel 0,025 del límite inferior. Son constantes de `desproporcion.py`, no de `config.toml`, porque son la definición del método.

## Datos que entran

- **Ventana:** `ingesta_faers.py` lee todas las carpetas `data/raw/faers_ascii_*`, hoy 24 trimestres, de 2020q1 a 2025q4. No hay clave de configuración. `analisis_temporal.py` y `medir_escalabilidad.py` llevan su propia lista de esos 24 trimestres. El trimestre es el de publicación de la FDA, no la fecha del evento.
- **Casos eliminados (1.0):** la FDA publica cada trimestre una lista de los casos eliminados, en las carpetas `Deleted` o `DELETED` de raw (24 ficheros, uno por trimestre, con tres formatos de nombre). La ingesta los carga en `data/bronce/deleted` y `curar_demo.py` quita de DEMO, **antes** de deduplicar, todas las filas de un `caseid` eliminado, en todas sus versiones y trimestres, esté o no en la lista del trimestre de la fila. Las demás tablas se alinean después por `primaryid` con `demo_curado`, así que sus filas también salen. Un caso que reaparece en un trimestre posterior a su lista (un «reaparecido») sale igual: no se supone que la FDA lo reabriera. Los ids se recortan (espacio, tabulador y CR) y se comparan por cadena, sin ceros a la izquierda; un id no numérico o de más de 9 cifras no se compara y hace fallar un control. La causa de la eliminación se cuenta como la cuenta la FAQ 44 de la FDA («la FDA o los titulares eliminan casos por varios motivos, entre ellos la fusión de casos»); no se afirma como hecho que sean duplicados o retirados por el notificador o el titular. Quitar los eliminados no confirma ninguna señal ni demuestra causalidad: solo retira notificaciones que la FDA elimina de su extracto.
- **Deduplicación:** `curar_demo.py` deja una fila por `caseid`, la de mayor `caseversion` (entero) y, si empatan, la del trimestre más reciente, después la de mayor `primaryid` y, como último recurso, la del mayor hash sha256 de la fila. Las demás tablas se alinean por `primaryid` con `demo_curado`. De 10.355.898 filas de DEMO en bruto quedaban 8.785.483 casos antes de la 1.0. Con los casos eliminados por la FDA fuera quedan **8.732.411** casos (−53.072; medido en la base aparte de la 1.0, ver la bitácora de la 1.0). En esa misma medición, 11.603 de las 868.093 combinaciones de `senales_prr_ror` cambian `es_senal` (1,34 %). La hipótesis H3 del dictamen (menos del 1 %) se falsa; queda escrito aquí, como pide el dictamen. Es un hallazgo del efecto de los eliminados, no un fallo del código (dictamen final, [sección 4](ciencia/2026-12-13_1.0-dictamen-final.md)).
- **Edad:** `age_years` pasa a años según `age_cod`: `YR`, `DEC` (× 10), `MON` (/ 12), `WK` (/ 52), `DY` (/ 365) y, desde la 1.0, `HR` (horas, / `[curacion] horas_por_anio` = 8760, 365 días de 24 horas). Una edad informada con `age_cod` nulo o desconocido queda sin convertir (nula): asignarle una unidad sería inventarla. Fuera de 0–120 años, nula.
- **Sospechoso primario:** `curar_drug.py` conserva todos los roles en la columna `rol` (`PS`, `SS`, `C`, `I` y `UNK`), pero los análisis usan solo `PS`.
- **Normalización de la curación:** la de nombres de fármaco, país y edad se especifica en `tests/referencia/LEEME.md`. Los comportamientos que aún no están corregidos figuran en «Fallos conocidos».

## Tabla 2x2 y corrección

`a` son los reportes con el fármaco y la reacción; `a + b`, los del fármaco; `a + c`, los de la reacción. En `prr_ror.py`, N son los reportes que forman al menos un par fármaco-reacción: 8.730.721 (`senales_prr_ror` v10, ejecución `20261229-51e71700`).

Las combinaciones con menos casos que el mínimo se descartan antes de corregir y no llegan a la tabla. Después:

- `a`, `b` y `c` suman 0,5.
- `d = N − a − b − c + 0,5`, con `a`, `b` y `c` ya corregidas. Queda en d real − 1 y no en d real + 0,5, y las cuatro casillas suman N + 0,5 (ver «Fallos conocidos»).
- La tabla guarda `a`, `b`, `c` y `d` corregidas. Los casos reales son `a − 0,5`.

Medidas:

- PRR = [a / (a + b)] / [c / (c + d)]
- ROR = (a · d) / (b · c), con IC95 = exp(ln ROR ± 1,96 · √(1/a + 1/b + 1/c + 1/d))
- χ² = N · (a·d − b·c)² / [(a + b)(c + d)(a + c)(b + d)], sin corrección de Yates

## Señal global

`es_senal` exige PRR ≥ 2, χ² ≥ 4 y a ≥ 3. **El ROR no entra en `es_senal`:** `ror_significativo` es una columna aparte, cierta si el límite inferior del IC95 supera 1.

| Nombre (interfaz y logs) | English | Significado | Cifra |
| --- | --- | --- | --- |
| Señales según criterio PRR | PRR-criterion signals | `es_senal` | 455.796 de 859.334 combinaciones |
| Señales confirmadas | Confirmed signals | `es_senal` y `ror_significativo` a la vez; hoy solo aparece en el log de `prr_ror.py` | 454.045 |
| Señales con respaldo | Supported signals | `es_senal` y al menos 20 casos reales | Depende de la consulta |

«Confirmada» solo significa que se cumplen a la vez dos criterios estadísticos: no es una confirmación clínica ni causal.

Cifras de `senales_prr_ror` v10, ejecución `20261229-51e71700`: hay 1.751 señales sin ROR significativo y 26.395 combinaciones con ROR significativo que no son señal.

PRR y ROR se calculan juntos en la tabla global. Van juntos en la descarga del panel de señales, en «Conjuntos listos» y en `outputs/validacion_senales.csv`. En pantalla, el panel de señales no enseña el ROR, y Inicio, la vista por familias y el constructor muestran solo el PRR máximo, con el nombre «veces» (ver «Fallos conocidos»). La consola de `validar_senales.py` imprime solo el PRR. España no calcula ROR.

## Señal según criterio BCPNN (1.4)

Método de Norén et al. (2013), con α = ½. Es un criterio aparte: **no entra en `es_senal`** ni cambia el criterio PRR. Columnas `ic`, `ic025` e `ic_significativo` (ADR 0103).

- O = a, real (sin corrección de 0,5).
- E = (a + b)(a + c) / N, con conteos reales antes de la corrección.
- IC = log2[(O + ½) / (E + ½)]
- **IC025 = ic − δ(a)**, con δ(a) = log2(a + ½) − log2 G⁻¹(0,025; a + ½, 1). No se usa la aproximación de la ecuación 13, cuyo error llega a 0,0493 log2 en O = 16.
- `ic_significativo` es cierta si IC025 > `senal.ic025_umbral` (0,0).
- Se mantiene el filtro a ≥ 3.
- Nombre en interfaz y logs: «señal según criterio BCPNN (IC025 > 0)», en inglés «BCPNN-criterion signal». Nunca «confirmada».

Los dos fallos conocidos sobre la tabla 2x2 no se corrigen en la 1.4: la corrección de `d` pasa a la 1.5 (D7) y `a + b ≥ 200` a la 1.3 (D8); ver «Fallos conocidos».

**Dónde se usa.** `desproporcion.py`, en las dos tablas de oro (`senales_prr_ror` y `senales_principio_activo`), y `prr_ror.py`, en la consola. Las constantes `ALFA_BCPNN` (½) y `NIVEL_IC025` (0,025) están en `desproporcion.py`, con su cita.

**Límites.** Vienen del dictamen previo de la 1.4, §3. Una señal es una hipótesis de trabajo, no una prueba de causalidad, y un IC025 > 0 no confirma nada.

- **Sin estratificar.** El IC no se ajusta por edad, sexo ni periodo. Norén et al. (2006) proponen un ajuste de tipo Mantel–Haenszel, que queda fuera de esta tarea.
- **Enmascaramiento.** E usa los márgenes de toda la base. Un fármaco dominante infla el fondo de sus reacciones y baja el IC de las demás (Maignen et al., 2014). Candidata: la 1.3.
- **Duplicados.** Inflan O. Con a = 3 o 4, un solo duplicado puede decidir la marca. IC025 trata O como casos independientes y no lo corrige. Van a la 1.7 y la 1.8.
- **Multiplicidad.** Cada una de las 859.334 combinaciones de `senales_prr_ror` (v10, ejecución `20261229-51e71700`; antes, 868.093) tiene su propio límite. La contracción reduce los falsos positivos de los sucesos raros, pero no controla la tasa de falsos descubrimientos.
- **Límite de credibilidad, no contraste.** `ic_significativo` es un límite de credibilidad bayesiano, no una significación frecuentista. Con mucha `a`, IC025 > 0 se cumple con un exceso pequeño: con 1.000 casos basta una razón contraída > 1,065. Un IC+ con mucha `a` no es una señal fuerte. Por eso se publica el IC junto al IC025.
- **Infranotificación y notoriedad.** El O/E es relativo a lo notificado en FAERS, no a la exposición. El IC no es una incidencia ni un riesgo. Ni la infranotificación ni la notoriedad se corrigen aquí.
- **Concordancia no es validez.** PRR y BCPNN son dos umbrales sobre los mismos datos, y ninguno es patrón de oro. La validez se mide en la 1.9 y la 1.10.
- **Efecto en «Conjuntos listos».** La vista «Conjuntos listos» de la interfaz mostrará las columnas nuevas (`ic`, `ic025` e `ic_significativo`) sin explicación. Destino: la 2.5 y la 3.9.

**Cifras sobre datos reales** (`senales_prr_ror` v10, ejecución `20261229-51e71700`, medida de la 1.4). Las columnas nuevas de `senales_principio_activo` no se publican (guarda C6).

- Combinaciones: 859.334. Señales según criterio PRR: 455.796, sin cambio. Señales según criterio BCPNN (IC025 > 0): 380.258. Cumplen los dos criterios: 361.334.
- Hasta a = 12, toda señal BCPNN es también PRR. Desde a = 13, toda señal PRR es también BCPNN. Es efecto de cómo se construyen los dos umbrales, no una confirmación entre criterios.

Por estratos de `a` (casos reales):

| `a` real | Combinaciones | PRR+ | IC+ | Las dos | Solo PRR | Solo BCPNN | Solo PRR, sin bandas | Solo BCPNN, sin bandas |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 3–4 | 312.903 | 160.770 | 91.383 | 91.383 | 69.387 | **0** | 64.419 | 0 |
| 5–12 | 309.513 | 164.223 | 139.148 | 139.148 | 25.075 | **0** | 20.300 | 0 |
| 13–16 | 50.267 | 26.514 | 27.154 | 26.514 | 0 | 640 | 0 | 60 |
| 17–19 | 25.356 | 13.489 | 14.406 | 13.489 | **0** | 917 | 0 | 434 |
| *5–19* | 385.136 | 204.226 | 180.708 | 179.151 | 25.075 | 1.557 | 20.300 | 494 |
| ≥ 20 | 161.295 | 90.800 | 108.167 | 90.800 | **0** | 17.367 | 0 | 13.882 |
| **Total** | 859.334 | 455.796 | 380.258 | 361.334 | 94.462 | 18.924 | 84.719 | 14.376 |

En negrita, los ceros duros. «Sin bandas» quita las filas a ≤ 0,05 en log2 de cualquiera de los dos umbrales.

Estabilidad: marcas dentro de su banda (a ≤ w en log2 del umbral):

| `a` real | BCPNN, w = 0,05 | PRR, w = 0,05 | BCPNN, w = 0,10 | PRR, w = 0,10 | Señales BCPNN que cambian con la ecuación 13 (no se usa) |
| --- | --- | --- | --- | --- | --- |
| 3–4 | 4,18 % | 0,73 % | **8,35 %** | 1,46 % | 1,79 % |
| 5–19 | 2,20 % | 1,28 % | 4,38 % | 2,67 % | 1,87 % |
| ≥ 20 | 1,57 % | 1,87 % | 3,16 % | 3,67 % | 1,31 % |
| Total | 2,50 % | 1,21 % | 4,99 % | 2,44 % | 1,69 % |

- Con a = 3, quitar un caso borra cualquier marca de los dos criterios. Por eso dependen de un solo caso 49.879 señales BCPNN (13,1 % del total) y 99.371 señales PRR (21,8 %). El 4,18 % de 3–4 no se lee como «estable».
- La ecuación 13 cambiaría 6.435 de las 380.258 señales BCPNN (1,69 %; límite 2 %), todas de + a − y con IC025 en (0; 0,0493]. Por eso se vetó y el IC025 usa δ exacta.
- Predicciones blandas S1 a S4: se cumplen. S5 (alarma si más del 5 % de las marcas cae en su banda): con w = 0,05 no salta; con w = 0,10 salta en BCPNN, a = 3–4 (8,35 %).
- Esta medida no mide sensibilidad ni especificidad. Veredicto del dictamen final: favorable con condiciones, en [2026-12-29_1.4-dictamen-final.md](ciencia/2026-12-29_1.4-dictamen-final.md).

## España y geografía

- **Alcance desde 2025Q3:** FAERS pasa a `EU` el país de **todo el EEE**: los 27 países de la UE, Noruega (NO) e Islandia (IS), y España con ellos. No es solo España. `occr_country` tampoco lo conserva: en 2025q3, el 98,9 % de los reportes con `reporter_country` = `EU` tienen también `occr_country` = `EU`. Lo midió la 0.6 en bronce (ver [ADR 0055](decisiones/0055-espana-a-eee-en-textos.md) y «Controles por trimestre»).
- **País:** se usa `reporter_country`, sin nulos en `demo_geo`.
- **Corte:** `geo_analizable` es falso en los trimestres recodificados. El análisis geográfico y los cruces por país exigen `geo_analizable` y `nivel_geografico = NACIONAL`. Por tanto:
  - El corte afecta a **todos los países**, no solo a España, y deja 22 trimestres (2020q1–2025q2).
  - `NACIONAL` excluye también los reportes `EU` anteriores al corte (663) y los que no tienen país identificable.
  - El corte se aplica después de deduplicar: mira el trimestre de la última versión del caso.
- **Señal en España:** a ≥ 5 casos españoles, PRR ≥ 2 y χ² ≥ 4. Cifras de la 1.12, versión 8 de `oro/geo_senales_espana`, ejecución `20261226-150b2408`, comprobado con scripts/ciencia/consulta.py: N = 74.803 reportes españoles (el mismo filtro `NACIONAL` analizable que `geo_perfil_paises`), 8.398 combinaciones y 6.843 señales (`es_senal_es`). Antes de la 1.0 eran 75.609 reportes (N incluye los que no forman ningún par; con pares, 75.503), 8.579 combinaciones y 6.991 señales. La N «con pares» y sus señales, tras la 1.0: sin medir tras la 1.0. `geo_senales_espana` guarda la comparación con el PRR global y está retirada del catálogo «Conjuntos listos» de la interfaz.
- **Categorías:** exclusivas (señal en España y no global; 1.410 en la versión 8, comprobado con scripts/ciencia/consulta.py; antes de la 1.0, 1.443), amplificadas (señal en ambos y razón de PRR > 1) y atenuadas (señal global y razón de PRR < 1). Son lecturas de consola, no columnas guardadas.
- **Subconjunto filtrado (medido en la 1.12):** de fuera de EE. UU., la norma de la FDA (21 CFR 314.80) solo exige a los fabricantes los casos graves e inesperados. La 1.12 lo midió en la población geográfica (casos `NACIONAL` analizables, 2020q1–2025q2, última versión), con `plata/demo_geo` v5, `plata/outc_curado` v6 y `oro/geo_perfil_paises` v8 de la ejecución `20261226-150b2408` (commit `f5f40ab`). La medición final es la de CF1 (commit `fb0803e`). Las cifras están en `outputs/sesgo_pais.json`.
  - España: 74.803 casos. El 95,3 % se notificó como grave (al menos uno de los 7 desenlaces de la FDA) y el 93,7 % llegó por la vía urgente de 15 días (`EXP`).
  - EE. UU.: 5.446.043 casos, con el 41,9 % y el 35,0 %.
  - Diferencia: 53,4 pp (IC95 de Newcombe, 53,3–53,6) en graves y 58,8 pp (58,6–58,9) en `EXP`.
  - No es propio de España. Los 40 países de fuera de EE. UU. con ≥ 5.000 casos superan a EE. UU. en 39,9 pp o más en graves y en 43,8 o más en `EXP`, y España cae en su rango intercuartílico. Puerto Rico, que es doméstico, se parece a EE. UU. (48,7 % y 39,5 %).
  - Se mantiene en cada año de 2020 a 2025, sin `DIR`, sin los trimestres con país sin especificar, sin literatura y con el país del suceso (`occr_country`).
  - Dentro del mismo nombre de fármaco (Mantel-Haenszel), la diferencia baja a 32,9 pp en graves y a 41,4 en `EXP`: la mezcla de fármacos explica una parte, y no se atribuye a la norma ninguna parte cuantificada. Esa comparación cambia además de subconjunto: solo entran los casos con un único nombre PS, y la cobertura en EE. UU. de ese subconjunto es del 69,8 %. Así que no toda la bajada de 53 a 33 pp es atribuible a la mezcla de fármacos.
  - Los IC no recogen el agrupamiento por remitente.
  - Conclusión: España en FAERS es un subconjunto filtrado, como los demás países de fuera de EE. UU., de forma coherente con esa norma. Sus porcentajes de casos graves y sus señales no se comparan con los de EE. UU. ni describen la notificación en España (FEDRA y EudraVigilance). Son proporciones de casos notificados, no incidencias.
  - Ver el [dictamen final de la 1.12](ciencia/2026-12-26_1.12-dictamen-final.md) y el [ADR 0101](decisiones/0101-espana-subconjunto-filtrado.md), que complementa el [ADR 0004](decisiones/0004-numerador-espanol.md).
- **Indicador de graves:** un caso cuenta como grave si tiene al menos un desenlace en `outc_curado`. Un 10,5 % de los casos `EXP` de EE. UU. no tiene ninguno (1,2 % en España), así que el indicador infravalora algo los graves de EE. UU. Contando como graves esos casos (cota exploratoria, fuera de la regla), la diferencia sigue en 50,9 pp.
- **País del notificador y del suceso (R11, 1.12):** `occr_country` coincide con `reporter_country` en el 94,7 % de los casos de España y en el 92,1 % de los de EE. UU. Casi todo el resto es `occr_country` nulo (3,0 % y 7,8 %), y entre los que lo tienen, coinciden el 97,7 % y el 99,9 %. Con `occr_country`, el resultado de la 1.12 no cambia. Recomendación para la 1.6: decidir si la vista avisa de esta diferencia. Cambiar la variable de país del Método es P4.

## Filtro de señales triviales

La casilla «Ocultar señales triviales» y el listado de consola exigen `c ≥ 100` y `a + b ≥ 200` **sobre valores corregidos**. `c ≥ 100` equivale a 100 reales; `a + b ≥ 200` equivale a 199 reportes reales del fármaco (ver «Fallos conocidos»).

## «Lectura fiable»

La columna «Lectura fiable» del catálogo de la interfaz **solo mide volumen**: un fármaco la tiene con ≥ 5000 reportes como sospechoso primario y una reacción con ≥ 1000 casos, ambos en toda la ventana. No dice nada de la fiabilidad estadística de una señal ni de causalidad, y no depende del respaldo de 20 casos. Las entidades por debajo se consultan igualmente, con una advertencia y solo sobre el total del periodo. El nombre se revisa en la Fase 3.

## Fallos conocidos

No se corrigen todavía. Cada uno tiene su destino.

| Fallo | Efecto medido | Destino |
| --- | --- | --- |
| `d` sin +0,5: queda en d real − 1, en `prr_ror.py`, `analisis_geografico.py` y `medir_escalabilidad.py`; `tests/test_prr_ror.py` lo da por bueno | Con `d` corregida, y también con N + 2 en χ², no cambia ninguna señal global ni de España | Fase 1, en la 1.5 (D7 de la 1.4: la 1.4 no la corrige; la 1.5 la corrige con su ADR) |
| `a + b ≥ 200` se compara con valores corregidos: equivale a 199 reportes reales | 227 combinaciones con 199 reportes; 186 son señal y 183 de ellas pasan también `c ≥ 100` | Fase 1, en la 1.3 (D8 de la 1.4: la 1.4 no lo corrige; la 1.3 lo corrige con su ADR) |
| Filas hijas duplicadas en los casos de empate de la deduplicación: aunque la 1.0 ya desempata (trimestre más reciente) y `demo_curado` deja una sola fila, DRUG, REAC, OUTC, INDI, THER y RPSR se alinean solo por `primaryid`, que es el mismo en los dos trimestres, y conservan las filas de los dos | Medido en raw el 12/12 (sin Spark): 144 casos con empate, los 144 con `primaryid` en dos trimestres y con filas hijas en los dos; sobran del orden de 1.101 filas de DRUG, 477 de REAC, 137 de OUTC, 560 de INDI, 176 de THER y 58 de RPSR (suma aproximada). Los análisis cuentan reportes distintos, así que `a`, `b`, `c` y N no cambian por esto; sí podrían cambiar recuentos de filas | Fallo anterior a la 1.0 que esta no corrige (alinear por `primaryid` y `trimestre` cambiaría las tablas hijas, y la 1.0 no lo pide). A decidir con la 1.7 y la 1.8 (duplicados) |
| Reaparecidos: un `caseid` eliminado que vuelve a aparecer en un trimestre posterior a su lista sale igual, sin suponer que la FDA lo reabrió | Se cuentan con el control `eliminado_reaparecido` (solo vigilado). Con la semántica B cambian 13 de 859.315 combinaciones, ninguna de forma material (3 con `a` ≥ 20, por la fragilidad del umbral). Los 33 vienen de listas de 2020Q2 a 2021Q3 | Decisión [ADR 0095](decisiones/0095-exclusion-total-tras-h7.md): se mantiene la regla (semántica A). Dictamen final, sección 6 |
| Umbral duro frágil: `es_senal` exige PRR ≥ 2, y las señales con `a` ≥ 20 cercanas a 2 pueden cambiar de lado con un caso o una corrección pequeña | 152 señales con `a` ≥ 20 están menos de un 0,61 % por encima de PRR = 2 (dictamen final, sección 6). Con la semántica B, 3 de las 13 que cambian tienen `a` ≥ 20. Medido en la 1.4 (ejecución `20261229-51e71700`, `senales_prr_ror` v10): el 1,21 % de las marcas de PRR cae dentro de una banda de w = 0,05 en log2 alrededor del umbral, y el 2,44 % con w = 0,10 (por estratos, en «Señal según criterio BCPNN (1.4)») | Fase 1, con la 1.4 (medida), la 1.5 y la 1.6: banda de tolerancia alrededor del umbral (F3 del dictamen final) |
| Casos que salen del análisis nacional: la última versión cae en un trimestre recodificado, en cualquier país (en el EEE, la versión queda como `EU`) | 133.312 casos en todos los países (medido en la 1.12). España, 1.411 (1,85 %); EE. UU., 76.708 (1,39 %). En 16 de los 40 países con ≥ 5.000 casos sale ≥ 2 %, y el máximo es ZA, con un 9,3 %. Los que salen tienen más graves que los que quedan (+2,8 pp en España y +9,5 en EE. UU.; en los 40, como mucho 6,7). Sumarlos movería ES − US 0,08 pp | Medido en la 1.12, sin tarea. Se cumple la condición preregistrada para recomendar una (≥ 2 % en algún país); la decide Santos (P5) |
| Ventanas distintas al comparar: España usa 22 trimestres y el PRR global 24 | Afecta a la lectura de las 1.410 exclusivas de la versión 8 (comprobado con scripts/ciencia/consulta.py; antes de la 1.0, 1.443). Sin medir cuánto | Con la 1.6 |
| España sin ROR | `geo_senales_espana` no tiene columnas de ROR | Con la 1.6 |
| La interfaz muestra PRR sin ROR: la regla anterior decía «siempre juntos» y el código nunca la cumplió | Panel de señales en pantalla, Inicio, familias y constructor | Con la 1.6 en España (fila anterior) y con la 3.9 en la interfaz |
| Trimestres futuros: lo que no esté en `trimestres_recodificados` cuenta como analizable | Hoy ninguno. Un trimestre posterior a `ultimo_trimestre_es` sin clasificar hace fallar `trimestre_sin_clasificar` (2026Q1 y 2026Q2, en la 3.1) | Cubierto con la 0.6: el control falla y el pipeline para en `validacion` (código 65) |
| N distinto: en España cuenta todos los reportes y en `prr_ror.py` solo los que forman pares | Antes de la 1.0: 75.609 frente a 75.503 reportes españoles; con 75.503 salían 6.987 señales en vez de 6.991 (4 menos). Tras la 1.0, sin medir tras la 1.0 | Con la 1.6 |
| `drugname_norm` puede acabar en espacio: «FARMACO X .» da «farmaco x » porque no se recorta tras quitar la puntuación final (`curar_drug.py`:100-111) | Sin medir | Fase 1, con la 1.1 (RxNorm) |
| La puntuación final que se quita es solo `[.,;]+$` (`curar_drug.py`:106): un guion final se conserva («FARMACO X-» es otro fármaco), aunque el docstring (`curar_drug.py`:22) dice que se quitan guiones. Los paréntesis cerrados se quitan en cualquier punto del nombre; uno sin cerrar se queda | Sin medir | Fase 1, con la 1.1 (RxNorm) |
| Un `reporter_country` de solo espacios queda como `""` y acaba en nivel `NACIONAL`, no en `NO_ESPECIFICADO` (`curar_demo.py`:108; `curar_geografia.py`:78-86) | 0 casos en la población de `plata/demo_geo` v5 (medido en la 1.12). No tiene efecto hoy, y solo puede aparecer con trimestres nuevos | 3.1, antes de cargar el primer trimestre nuevo: se corrige la regla o se añade un control que falle ([ADR 0102](decisiones/0102-pais-solo-espacios-a-3-1.md)) |
| `age_cod` se compara sin normalizar: «yr» o « YR» dan edad nula (`curar_demo.py`). Desde la 1.0 `HR` ya se convierte a años y deja de ser un fallo conocido | No hay «yr» ni « YR» en los datos (medido el 05/12 en a845ce2). `HR`: 208 casos antes de la 1.0, con edad nula | Control con la 0.6 (`age_cod_sin_normalizar`: fallo, y `HR` ya no salta); sin corregir `yr` y ` YR` |
| Edad informada sin unidad: `age_cod` nulo con `age` informada deja `age_years` nula, también tras la 1.0 | 33 filas en raw (medido el 11/12); el control `age_sin_unidad` las cuenta en `demo_curado` | Vigilado, sin corregir: imputar `YR` inventaría la unidad |
| Los divisores `365`, `52` y `12` de la edad (`DY`, `WK`, `MON`) están a mano en `curar_demo.py`; solo `HR` va a `config.toml` (`[curacion] horas_por_anio`) | Sin efecto en las cifras | Deuda anotada en la 1.0; sin tarea asignada |
| `COUNTRY NOT SPECIFIED` cae de 2022q4 a 2023q2 (fin de un episodio de codificación de un remitente), y el denominador de `geo_evolucion_espana` (reportes `NACIONAL` del trimestre) cambia con él | En bronce, este código pesa el 8,8 % y el 8,7 % en 2021q1 y 2021q2; entre el 2,1 % y el 4,2 % de 2021q3 a 2022q3, y entre el 0,1 % y el 0,2 % desde 2022q4. Sale de `NACIONAL`, así que parte de la evolución del peso de España, y de cualquier recuento de US, es un artefacto de codificación. Medido en bronce y en plata (1.12). En plata (`demo_geo` v5, casos analizables), ≥ 1 % en los 11 trimestres de 2020q1 a 2022q3 (2,1–9,0 %; 8,7 % y 9,0 % en 2021q1 y 2021q2) y 0,1–0,3 % desde 2022q4. El peso de España cambia como mucho 0,07 pp según el denominador | 1.6: elegir el denominador con un ADR y enseñar la banda entre los dos. La gráfica del peso de España ya lleva la nota (1.12) |
| Unidad contaminada `carbidopa / levodopa` (`senales_principio_activo`, versión 4): contiene foscarbidopa y foslevodopa, profármacos con DCI propia (una palabra, «fos-») que RxNorm trata como PIN de carbidopa y levodopa. Fundirlos con su fracción activa es «DCI distinta → IN» (ADR 0099 y anexo C5, §3.2) | En la versión 4, 4.332 de las 38.682 filas PS de la unidad (11,20 %) vienen de foscarbidopa y foslevodopa. Medido el 25/12 con la hoja del censo de H2 (2.931 filas como error principal). Otras 1.401 filas ya llegaban a la misma unidad por el nombre, y también son error | 1.2 (ATC con RxClass). Guarda C6 del dictamen final: ninguna tarea lee `oro/senales_principio_activo` hasta corregir las tres clases de sobrefusión de su sección 3 |

### Normalización por principio activo (1.1)

Los límites de la normalización por principio activo de RxNorm. Las cifras vienen del [dictamen final](ciencia/2026-12-25_1.1-dictamen-final.md) y de sus anexos [C4](ciencia/2026-12-25_1.1-anexo-c4.md) y [C5](ciencia/2026-12-25_1.1-anexo-c5.md); lo que no se midió figura como «sin medir». Una señal es una hipótesis de trabajo, no una prueba de causalidad, y una tasa de notificación no es una incidencia. Un principio activo asignado por la normalización es una agrupación de nombres, no una confirmación de la sustancia notificada.

#### Guarda de consumo de `senales_principio_activo` (C6)

**Ninguna tarea lee `oro/senales_principio_activo`** (interfaz, informe, prioridad, ficha de la señal, detección temprana) hasta que se corrijan y midan las tres clases de sobrefusión de abajo. Su destino es la 1.2 (ATC con RxClass); si el arquitecto juzga que no cabe en ella, es tarea nueva (puerta P5 para Santos). Mientras tanto, la interfaz sigue con `senales_prr_ror` (D1). `tests/test_guarda_senales_principio_activo.py` falla si algún fichero de `src/app/` nombra la tabla.

Por qué importa: con la unidad «trastuzumab» tal cual, la enfermedad pulmonar intersticial notificada con trastuzumab deruxtecan aparecería como señal de trastuzumab, con un 40 % de Enhertu y Kadcyla dentro. Fundir sustancias distintas invalida la señal por sustancia (EMA, GVP IX).

La H2 del dictamen (¿la unidad asignada a cada fila es la correcta?) da una cota inferior del 99,567 % (criterio principal) y del 99,030 % (estricto), las dos por encima del 97 % (censo de C5; `cumple_c5` verdadero). La cota reparte el error entre 8,8 millones de filas y no ve estas unidades: por eso existe la guarda.

**Las tres clases de sobrefusión.** Filas PS de `drug_curado` por unidad (censo de H2 del dictamen final, §3; solo se dan las cifras que figuran en esos ficheros):

| Clase | Unidad contaminada | Contaminación medida | Qué se funde |
| --- | --- | --- | --- |
| Conjugado anticuerpo–fármaco → anticuerpo desnudo | «trastuzumab» | **39,7 %** de las 32.511 filas que llegan por `prod_ai` (12.903 filas, 4 claves en total para la clase: fam-trastuzumab deruxtecan 7.599, ado-trastuzumab emtansine 2.636, trastuzumab deruxtecan 2.588, trastuzumab emtansine 80) | Enhertu y Kadcyla con el anticuerpo sin conjugar |
| Radiofármaco → elemento o ligando | «dotatate» | 5.137 filas (Lu-177 oxodotreotide 5.062; Ga-68 dotatate 75). Porcentaje de la unidad: sin medir | Terapéutico y diagnóstico |
| | «technetium» | 10 agentes de Tc-99m. Filas y porcentaje: sin medir | Agentes distintos marcados con el mismo elemento |
| | «sodium iodide» | I-131 e I-123. Filas y porcentaje: sin medir | Yodo radiactivo con el yoduro de sodio |
| | «3-iodobenzylguanidine» | Iobenguano I-131 e I-123. Filas y porcentaje: sin medir | Terapéutico y diagnóstico |
| | (clase en conjunto) | 5.877 filas en 22 claves; también In-111 (sin repartir entre las unidades) | |
| DCI distinta → IN de clase | «epoetin alfa» | 2.228 filas (eritropoyetina). Porcentaje: sin medir | DCI distintas en un IN |
| | «C1 esterase inhibitor» | 1.649 filas (conestat alfa). Porcentaje: sin medir | |
| | «lymphocyte immune globulin, anti-thymocyte globulin» | 1.562 filas (ATG de conejo y de caballo en una unidad). Porcentaje: sin medir | |
| | «factor IX» | 850 filas (Benefix). Porcentaje: sin medir | |
| | vacuna ARNm genérica | 800 filas (tozinameran, raxtozinameran, bnt162b2 y elasomeran). Porcentaje: sin medir | |
| | «chorionic gonadotropin» | 728 filas (choriogonadotropin alfa). Porcentaje: sin medir | |
| | «factor VIII» | 540 filas (FVIII con DCI propia). Porcentaje: sin medir | |
| | «asparaginase» | 386 filas (asparaginasa de Erwinia). Porcentaje: sin medir | |
| | «ketoconazole» | 272 filas (levoketoconazol). Porcentaje: sin medir | Enantiómero con DCI propia |
| | «teriparatide» | 97 filas (palopegteriparatida). Porcentaje: sin medir | |
| | «carbidopa / levodopa» | 4.332 de 38.682 filas PS de la unidad en la versión 4: **11,20 %** (foscarbidopa y foslevodopa, profármacos con DCI propia; ver el fallo de arriba) | |
| | (clase en conjunto) | 9.153 filas en 23 claves en el censo de la §3 del dictamen. Las diez primeras unidades de la lista suman 9.112; las 41 restantes, sin desglosar. Carbidopa/levodopa se midió después (anexo C5) y lleva la clase a 24 claves | |
| Sustancia equivocada | «isosorbide» | 248 filas (isosorbide mononitrate llevado a «isosorbide»). Porcentaje: sin medir | |
| | (clase en conjunto) | 267 filas en 5 claves: además, periguard 11; «omega 3» con `prod_ai` capsaicin 6; amyl nitrate → amyl acetate 1; NADPH → NADH 1 | |

Las tres primeras clases, con tres claves o más cada una, cumplen la regla del preregistro («se arregla en la regla y se vuelve a medir»). No se arreglan en la 1.1: RxNorm modela los conjugados y los radiofármacos como PIN del IN del anticuerpo o del ligando, y distinguirlos sin heurística propia exige la ATC (L01FD01, L01FD03 y L01FD04 frente a V10XX04 y V09…, sin verificar los códigos en el WHOCC).

#### Cobertura, vía y límites del diccionario (C7)

- **Cobertura oficial.** Filas PS con principio activo (contando `conflicto` como cubierta) frente a todas las filas PS. En la ejecución 2 era del **95,93 %** (8.506.463 de 8.867.613). La bitácora decía 95,85 %, que no contaba las 6.776 filas `conflicto`: era un error de cuenta y se corrige. Tras separar por RxCUI y corregir el resolutor (C2), la cobertura actual es del **98,93 %** (8.772.490 de 8.867.613; `ambiguo` 763 y `sin_pa` 94.360, frente a 278.595 y 82.555).
- **`search=1` hace más que cambiar mayúsculas, orden y puntuación.** Es una coincidencia normalizada de RxNav que también acerca nombres. Ejemplo: «transamin» no da nada con `search=0` y con `search=1` da 91119 «tranylcypromine sulfate», que no es un cambio de puntuación. Entran solo por esa vía 46.551 filas (0,55 %), casi todas correctas en el censo (barras invertidas, «hcl», marcas extranjeras como «voltarene»), con dos errores en `prod_ai_norm`. Se marca con el sufijo `_norm` en `metodo` y se vigila con H6. La cita literal de la documentación de RxNav no se ha verificado.
- **Errores latentes de la vía por nombre.** Hoy no asignan nada porque `prod_ai` los corrige: «transamin» → tranylcypromine (solo con `search=1`), «human immunoglobulin» → immunoglobulin A, «jasmine» → Jasminum, «insulin» → insulina regular humana (3 filas).
- **Desacuerdo entre `prod_ai` y el nombre (H6).** `conflicto` es el 0,087 % (6.923 de 7.988.562 filas). Gana `prod_ai`. Se reparte entre varios IN de RxNorm para la misma fracción activa, un `prod_ai` menos específico que el nombre («insulin human» para Humulin N y Novolin N, «follitropin»), errores de la vía por nombre y un `prod_ai` erróneo («omega 3» con capsaicin).
- **MIN degeneradas y nombre visible.** RxNorm crea MIN que son «IN/PIN or PIN/PIN combinations of the same base ingredient» (por ejemplo, betametasona con su acetato, la unidad de Celestone en la versión 3). La unidad se identifica por `rxcui_pa` y no por su nombre visible, porque dos unidades podían compartirlo. En la versión 4 ninguna unidad tiene nombre repetido; el par `mismo_nombre_otro_rxcui` queda en 105 filas. La guarda es preventiva.
- **Envases conjuntos sin MIN.** Quedan `sin_pa` por el «todo o nada»: Paxlovid (51.021 filas), Cabenuva (5.203), Evusheld (2.021) y bamlanivimab/etesevimab (805). Explican la caída de cobertura de 2022q2 y 2022q3 (2,37 y 3,04 puntos). Limitación declarada; propuesta de destino, la 1.2.
- **Subfusión por varios IN.** Una misma fracción activa con más de un IN de RxNorm queda partida en varias unidades: dabigatran y dabigatran etexilate, lithium y lithium carbonate, mycophenolate y mycophenolic acid, ceftaroline y ceftaroline fosamil, psyllium, Plantago seed e ispaghula. Es el error conservador: diluye la señal, no la inventa.
- **Combinaciones no repartidas.** Una combinación es una unidad propia, identificada por su MIN, y no se reparte entre sus componentes: sus notificaciones no cuentan en la unidad de cada ingrediente. Está declarado como límite (D4 del dictamen previo) y sin medir cuánto pesa.
- **Combinaciones sin MIN en RxNorm por no comercializarse en EE. UU.** 11.805 filas PS (107 claves `prod_ai` nuevas, todas combinaciones) pasan de `ambiguo` a `sin_pa`: no tenían principio activo antes y no lo tienen ahora, así que la cobertura no cambia. Ejemplos: inmunoglobulina G con hialuronidasa (7.860 filas en dos grafías), metformina/vildagliptina (1.284), glicopirronio/indacaterol/mometasona (139), timolol/travoprost (131), brinzolamida/timolol (120). RxNorm cubre los medicamentos «available in the United States», así que es un sesgo de cobertura contra lo notificado fuera de EE. UU. Su efecto sobre España **no está medido**. Mientras no se mida (primera tarea que publique cifras por principio activo de España, la 1.6 o la 1.12), ninguna cifra por principio activo de España se publica sin esa cobertura al lado.
- **136.892 filas PS de más frente a N.** Hay 8.867.613 filas PS y N = 8.730.721 notificaciones en el 2x2 (1,57 %). 136.890 se explican por claves repetidas de (`primaryid`, `drug_seq`) en las filas PS (136.746 dentro de un trimestre y 144 entre trimestres, desde 2021q4, con el mismo recuento en las versiones 3 y 4); **2 filas siguen sin medir**. El 2x2 cuenta `primaryid` distintos, así que las repetidas no inflan `a`, `b`, `c` ni N: solo pesan en las medidas por filas (cobertura, H2 y H6). Queda abierto de dónde vienen (¿ASCII de la FDA o curación?) y si las series por trimestre cuentan dos veces un mismo `primaryid` publicado en dos trimestres.
- **Sesgo sobre España del paso de `ambiguo` a `sin_pa`.** Las 11.805 filas de arriba son una diferencia de vía entre versiones; si pesan más en España que en el resto, la cobertura por principio activo de España sería menor. **Sin medir.**

## Prueba de referencia

La prueba de referencia (tarea 0.5) lanza ingesta, curación y `prr_ror.py` sobre una muestra sintética y compara el resultado con un esperado calculado a mano desde este documento. La especificación de plata, una línea por regla con su fichero y línea, está en [tests/referencia/LEEME.md](../tests/referencia/LEEME.md), sección «Especificación de plata». Su tabla de reglas es normativa para la prueba. Si discrepa del código, manda el código, y se corrigen los dos documentos.

### Alcance

> La prueba comprueba que, sobre una muestra sintética, ingesta, curación y `prr_ror.py` dan las cifras calculadas a mano según este documento. No valida el criterio, no protege las cifras reales y no dice nada de causalidad.

### Lo que no cubre

- **Scripts fuera de la prueba.** Están en `[[referencia.fuera]]` de `config.toml`, con su motivo:
  - `validar_curacion.py`: no escribe tablas.
  - `analisis_geografico.py`: sus umbrales (5.000 reportes por país, 30 y 150 casos en la divergencia) no los alcanza una muestra pequeña. España entra en la tarea 1.6.
  - `analisis_temporal.py`: usa familias reales y 24 trimestres; la muestra tiene 2.
  - `analisis_explorador.py` y `analisis_explorador_cruces.py`: umbrales de miles de reportes y casos.
  - `validar_senales.py`: sus controles son pares reales, que la muestra no contiene.
- El LEEME, en «Lo que no cubre», añade `familias.py`, `traducir_terminos.py`, los listados de consola, la interfaz y `consultas_explorador.py`. La prueba no ve ninguno.
- La copia de la fórmula en `medir_escalabilidad.py`. Si una tarea corrige `prr_ror.py` y no corrige esa copia, la prueba no lo detecta.
- Un cambio no intencionado en el código propio de un script que queda fuera no lo ve la prueba. Un cambio en ingesta o curación sí, porque la huella cubre bronce y plata.
- Escala: particiones, memoria, rendimiento y orden no determinista con muchos datos.
- Datos reales: duplicados entre `caseid` distintos, ids de eliminados no numéricos o de más de 9 cifras, un empate dentro del mismo trimestre y `primaryid` (el hash de la fila), caracteres no ASCII, comillas, tabuladores, sinónimos de fármaco, MedDRA y los trimestres de 2026.
- Validez del método: sensibilidad, especificidad y sesgos de notificación. Una prueba de software con datos sintéticos no los mide.
- Las cifras reales (868.093 combinaciones, 460.897 señales según el criterio PRR, 459.213 confirmadas y la N). Las protegen `git diff main`, las versiones Delta y la comparación manual con `scripts/comparar_tablas.py`, no esta prueba.

### Datos sintéticos y señal

- La muestra es sintética. Solo las cabeceras vienen de FAERS. Los fármacos, reacciones, indicaciones y casos son inventados, y las «señales» de la muestra son artefactos de su diseño, sin significado clínico.
- Una señal es una hipótesis de trabajo, no una prueba de causalidad. Una tasa de notificación no es una incidencia.

### Normalización que fija la prueba

Estas reglas cambian cifras de la muestra. Describen lo que hace el código; no lo corrigen.

- **Fármaco** (`drugname_norm`, `curar_drug.py`:100-111). En este orden:
  1. Se quita cada paréntesis cerrado, con su contenido y los espacios que lo preceden. Un paréntesis sin cerrar se queda.
  2. Se pasa a minúsculas y se recorta.
  3. Se quitan los `.`, `,` y `;` del final (`[.,;]+$`). Los guiones no se quitan.
  4. Cada tramo de espacios pasa a un solo espacio. No se vuelve a recortar: «FARMACO ALFA .» da `farmaco alfa ` con un espacio final.
  5. Se descartan los nombres que quedan vacíos, como «(50 MG)» o «.».
- **Término** (`pt_norm`, `curar_reac.py`:73-78). Cada tramo de espacios pasa a uno, se pasa a minúsculas y se recorta. Un término nulo o vacío se descarta.
- **Rol** (`rol`, `curar_drug.py`:82-89). `role_cod` se recorta y se pasa a mayúsculas, así que « ps » cuenta como `PS`. `PS`, `SS`, `C` e `I` se conservan. Cualquier otro valor, nulo incluido, es `UNK`.
- **Casos eliminados** (`curar_demo.py`, regla 0). Se quitan antes de deduplicar, con la regla de «Datos que entran».
- **`caseversion`** (`curar_demo.py`). Se compara como entero: 10 gana a 9. Si se ordenara como texto, ganaría la 9. Con el mismo `caseversion` gana el trimestre más reciente; después, el `primaryid` mayor (entero) y el hash de la fila.
- **N del χ²** (`prr_ror.py`:186-194). Es la N real de reportes con al menos un par fármaco-reacción. No es la suma de las casillas corregidas, que da N + 0,5, y no se le suma la corrección.

Cambiar una de estas reglas cambia cifras. Pide su propia tarea, con la bitácora que enumera las cifras que cambian.

## Controles por trimestre

Los controles por trimestre (tarea 0.6) leen raw, bronce y plata sin Spark. Se ejecutan en la fase `validacion`, antes de `validar_curacion.py`. Si uno falla, el pipeline para con código 65 y no se calcula ninguna cifra de oro.

- **No cambian ninguna cifra.** Solo deciden si el pipeline sigue.
- **Miden notificaciones y códigos, no casos ni pacientes.** Un cambio en el número de notificaciones de un país es un cambio en la notificación, no en la incidencia. Una señal es una hipótesis de trabajo, no una prueba de causalidad.
- Sus reglas las fijan sus pruebas con datos sintéticos (`tests/test_controles_*.py`). El JSON de cada ejecución va a `outputs/controles/`.

### Catálogo

| Control | Capa | Regla | Severidad |
| --- | --- | --- | --- |
| `cabecera` | raw | Primera línea igual a la de `[controles.cabeceras]`, sin terminador. Distingue mayúsculas; un BOM, un espacio o un `$` final cuentan como diferencia | fallo |
| `tabla_falta`, `tabla_repetida` | raw | Exactamente un `{TABLA}*.txt` por trimestre | fallo |
| `carpeta_mal_formada` | raw | Carpeta que casa con `faers_ascii_*` pero no con `faers_ascii_<aaaa>q<1-4>`, que la ingesta leería | fallo |
| `carpeta_desconocida` | raw | Carpeta que no casa con ningún patrón de trimestre | aviso |
| `trimestre_falta` | raw | Hueco en la secuencia de trimestres entre el primero y el último | fallo |
| `suma_distinta`, `suma_sin_fichero` | raw | Cada fichero, PDF incluidos, tiene su sha256 registrado y coincide; una suma sin su fichero también es fallo | fallo |
| `linea_excedida` | raw | Una línea sin terminador que supera el tope de 16 MiB de lectura | fallo |
| `filas_raw_bronce` | raw y bronce | Líneas físicas − líneas en blanco − 1 = filas de bronce, por tabla y trimestre | fallo |
| `filas_cambio` | bronce | Razón (n+1)/(m+1) fuera de [1/1,5; 1,5] frente a la mediana de los 4 trimestres anteriores | aviso |
| `nulos_cambio` | bronce | Proporción de nulos que se separa más de 0,20 de la mediana, en cada columna | aviso |
| `primaryid_demo` | bronce (DEMO) | `primaryid` nulo o repetido dentro del trimestre | fallo |
| `huerfanos` | bronce | Registros de detalle cuyo `primaryid` no está en el DEMO del mismo trimestre | fallo |
| `codigo_cambio` | bronce (DEMO `reporter_country`; DRUG `role_cod`) | Por código: max(n, m) ≥ 100 y razón (n+1)/(m+1) fuera de [1/3; 3] | fallo; aviso si sale de [1/2; 2] |
| `trimestre_sin_clasificar` | bronce y `config.toml` | Trimestre posterior a `ultimo_trimestre_es` que no está en `trimestres_recodificados` | fallo |
| `age_cod_sin_normalizar` | plata (`demo_curado`) | `age_cod` no nulo fuera de `YR`, `DEC`, `MON`, `WK`, `DY` y `HR` (que la 1.0 ya convierte) | fallo |
| `age_sin_unidad` | plata (`demo_curado`) | Filas con `age` informada (no vacía) y `age_cod` nulo, por trimestre: su `age_years` queda nula (1.0) | aviso (vigilado) |
| `deleted_fichero_por_trimestre` | raw | Exactamente un `.txt` en las carpetas `Deleted` o `DELETED` de cada trimestre, con uno de los tres formatos de nombre (1.0) | fallo |
| `deleted_id_invalido` | bronce (`deleted`) | Líneas de las listas de eliminados cuyo id no es solo de cifras o pasa de `[ingesta] eliminados_max_cifras` (9), por trimestre de la lista (1.0) | fallo |
| `eliminado_reaparecido` | bronce (`deleted` y DEMO) | `caseid` eliminado con un DEMO más reciente que su primera lista, contado por el trimestre de esa lista. Sale igual de `demo_curado` (1.0) | aviso (vigilado) |
| `aceptacion_sin_uso` | `config.toml` | Una aceptación que no cubre ningún hallazgo | aviso |

### Definiciones

- **Línea.** Como Hadoop: termina en LF, en CRLF o en un CR suelto. La última línea sin terminador cuenta. Las líneas con solo caracteres de U+0000 a U+0020 se cuentan aparte, porque Spark las descarta. El JSON informa, por fichero, de las líneas en blanco y de los CR sueltos.
- **Mediana.** `statistics.median` de los 4 trimestres anteriores presentes, en orden cronológico. Con 4 valores, la media de los dos centrales. Los 4 trimestres de 2020 no tienen historial («sin historial»): los controles relativos cubren 20 trimestres y los absolutos, 24.
- **Códigos.** Se evalúa la unión de los códigos del trimestre y de los 4 anteriores. Un código ausente vale 0, en n y en la mediana.
- **Nulo y vacío.** El nulo y el texto vacío o de solo espacios son categorías propias en `codigo_cambio`.
- **Valores tal cual.** Sin `trim` ni `upper`. `age_cod` se compara con la igualdad exacta de `curar_demo.py`.
- **Bordes.** El factor salta si la razón es estrictamente mayor que g o menor que 1/g. El suelo es inclusivo: max(n, m) ≥ 100. Los nulos saltan si la diferencia es estrictamente mayor que 0,20.
- **Trimestres.** Se comparan como (año, trimestre), no como texto.

Los umbrales están en `[controles]` de `config.toml`: `historial_trimestres` = 4, `filas_factor_max` = 1,5, `nulos_dif_max` = 0,20, `codigo_min_reportes` = 100, `codigo_factor_max` = 3,0 y `codigo_factor_aviso` = 2,0. Se preregistraron el 06/12 y no cambian dentro de la 0.6. No están en la tabla de valores de arriba.

### Aceptaciones

- Hay 27 entradas `[[controles.aceptados]]` en `config.toml` (28 hasta la 1.0). Cada una es la tupla exacta (control, tabla, columna, código, trimestres, sentido), sin comodines, con su clase, motivo, evidencia y referencia. Un sentido distinto no casa.
- Cubren 52 fallos: 46 de la clase A1 (el EEE pasa a `EU`), 3 de A2 (fin de un episodio de codificación de un remitente) y 3 de clase B (volumen sin cambio de codificación). Ninguno es de clase C ni D. La K1 (`HR` en `age_cod`, 24 trimestres, fallo conocido) se retiró en la 1.0 en el mismo cambio que convirtió `HR` a años: ya no hay hallazgo que aceptar.
- Regla de evidencia y decisión en el [ADR 0043](decisiones/0043-aceptaciones-controles-0-6.md).
- Medido el 07/12 con datos reales (antes de la 1.0): sin aceptaciones, el código es 65 con 76 fallos; con ellas, el código es 0, con 76 aceptados, 0 abiertos y 22 avisos. Las cifras de las señales no cambian. Con la 1.0, los 24 de K1 desaparecen (52 fallos y 52 aceptados); aún no se ha vuelto a medir con datos reales.

### Límites

- **T9 · Límite de detección.** Con factor 3 y suelo 100 no se detectan las recodificaciones parciales ni las de países con pocas notificaciones. Con datos reales, siete países del EEE (CY, EE, IS, LT, LU, LV y MT) caen a 0 y quedan bajo el suelo: no dan hallazgo. Una recodificación limitada a países pequeños pasaría sin verse. El aviso a 2,0 reduce el problema sin parar el pipeline.
- **T10 · Enmascaramiento entre remitentes.** El control cuenta por código, sumando todos los remitentes. Un cambio de codificación de un solo remitente puede compensarse con otro o quedar pequeño frente al total del código. El inicio del episodio de codificación de 2021q4 no saltó. Un control por remitente queda como estudio para la 3.2 (aviso, no obligatorio).
- **T7 y R7 · Controles que se saltan.** `--desde analisis` y `--solo analisis` calculan oro sin pasar por `validacion`, y el lanzador no lo impide. El aviso del lanzador (R7) va a la 3.2.
- **Columnas sin vigilar.** `occr_country`: R11 medido en la 1.12 (ver «España y geografía»); sigue sin control; las versiones de MedDRA; los nulos de columnas clave por debajo de 0,20 (R5, 3.2); las edades con `age_cod` nulo se vigilan desde la 1.0 con `age_sin_unidad` (R6), sin corregirlas.
- **Sin validar.** El umbral `codigo_factor_max` = 3,0 no se ha validado con datos no vistos. Eso se hace con 2026q1 y 2026q2 en la 3.1. Los controles tampoco dicen nada de la sensibilidad ni la especificidad de las señales: eso es de las tareas 1.9 y 1.10. La 1.12 mide el filtro de España, no el rendimiento de las señales.
