# El proyecto, el método y la hoja

Sacado de `CLAUDE.md` en la tarea 0.20 (ADR 0106) para que no se cargue en cada sesión. Es descriptivo: las reglas, las puertas y la seguridad siguen en `CLAUDE.md`. Se lee cuando hace falta. El método completo, con sus valores y fallos conocidos, está en `docs/criterio.md`.

## Qué es
- Sistema de detección y triaje de señales de farmacovigilancia sobre FAERS 2020–2025: 146,5 M de registros en bruto, 113,3 M curados, 868.000 combinaciones fármaco–reacción evaluadas y 460.000 señales.
- Nació como el TFB de Santos (aprobado el 16/10/2026) y evoluciona a producto por fases. La hoja de ruta completa es privada y vive fuera del repositorio, en `$PHARMASIGNAL_PRIVADO/hoja_de_ruta.md`. Si discrepa de este fichero, manda la hoja.
- Pipeline por lotes con PySpark y Delta Lake. La interfaz actual (Streamlit + Plotly) lee tablas ya calculadas con `deltalake`, sin Spark; la definitiva será una web estática con DuckDB-WASM (tareas 2.9 y 3.9). Docker solo empaqueta la interfaz.

## Método (no se cambia sin una tarea explícita)
- El criterio completo, con sus valores y los fallos conocidos, está en `docs/criterio.md`. `tests/test_criterio.py` lo compara con `config.toml`.
- Criterio de señal (`es_senal`): PRR ≥ 2, a ≥ 3 y χ² ≥ 4; en España, a ≥ 5. Corrección: +0,5 en a, b y c; d queda en d real − 1 (fallo conocido).
- ROR con su IC95: columna aparte (`ror_significativo`, límite inferior > 1), que no entra en `es_senal`. Nombres: «señales según criterio PRR» (`es_senal`), «señales confirmadas» (PRR y ROR a la vez; es estadístico, no una confirmación clínica) y «señales con respaldo» (`es_senal` y ≥ 20 casos). PRR y ROR se calculan juntos en la tabla global; España no calcula ROR y varias vistas de la interfaz enseñan el PRR sin el ROR (fallos conocidos).
- Solo el fármaco sospechoso principal. Se deduplica por caso, con la mayor `caseversion`. La geografía usa `reporter_country` (0 % de nulos).
- Desde 2025Q3, FAERS pasa a `EU` el país de todo el EEE (España incluida), así que el análisis geográfico de todos los países se limita a los casos cuya última versión cae en 2020Q1–2025Q2.
- De fuera de EE. UU., la FDA solo exige los casos graves e inesperados: España en FAERS es un subconjunto filtrado (se mide en la 1.12).
- Nunca un denominador común entre bases distintas (FAERS, EudraVigilance, VAERS, MAUDE): cada una se calcula por separado y, como mucho, se replica la señal.
- Las tasas por exposición (2.10) son tasas de notificación, no incidencias.

## Hoja de ruta (resumen; el detalle está en la hoja privada)
- **Fase 0 · Base técnica (hasta el 26/11/2026):** 0.1 etiqueta, ramas y CHANGELOG · 0.2 configuración única · 0.3 orden única y relanzado por fase, con candado · 0.4 sello de ejecución · 0.5 prueba de referencia · 0.6 controles por trimestre · 0.7 dependencias e imagen en CI · 0.8 criterio documentado · 0.9 repo limpio · 0.10 licencia · 0.11 capas · 0.12 bitácora y trazabilidad · 0.13 equipo de agentes.
- **Fase 1 · Método creíble (27/11/2026–20/02/2027):** 1.0 casos eliminados (primero) · 1.1 RxNorm · 1.2 ATC con RxClass · 1.3 ruido · 1.4 BCPNN · 1.5 MGPS · 1.6 España con corrección bayesiana · 1.7 y 1.8 duplicados · 1.9 OMOP · 1.10 referencia PRAC/FDA · 1.11 READUS-PV · 1.12 sesgo de España en FAERS.
- **Fase 2 · Triaje útil (21/02–18/06/2027):** 2.1 etiquetas FDA · 2.2 ficha de CIMA · 2.3 emparejamiento con LLM local · 2.4 prioridad · 2.5 ficha de la señal · 2.6 detección temprana · 2.7 listas de vigilancia · 2.8 informe · 2.9 análisis de la interfaz definitiva · 2.10 denominadores de exposición · 2.11 Europe PMC · 2.12 notas de la AEMPS · 2.13 antigüedad del fármaco.
- **Fase 3 · Plataforma (19/06–12/11/2027):** 3.1 carga incremental · 3.2 orquestación · 3.3 Parquet y GitHub Pages · 3.4 demo pública · 3.5 repo abierto con DOI · 3.6 seguridad en CI · 3.7 memoria · 3.8 compactación · 3.9 interfaz definitiva.
- **Después:** puerta «producto digno» (hacia el 15/11/2027), ronda de contactos y Fase 5 con nuevas fuentes (VAERS, EudraVigilance y, si procede, MAUDE).
