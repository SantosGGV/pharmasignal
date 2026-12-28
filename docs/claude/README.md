# docs/claude: lo que salió de CLAUDE.md

En la tarea 0.20 (ADR 0106), `CLAUDE.md` pasó de 31,6 KB a 13,7 KB: se carga en cada sesión y en cada agente, así que cada KB se paga muchas veces. Se quedaron enteros los principios, las reglas de trabajo, la autonomía con las puertas duras, la seguridad, los niveles y reglas del equipo y la bitácora. Lo descriptivo pasó aquí, tal cual:

| Fichero | Qué tiene | Cuándo leerlo |
| --- | --- | --- |
| `proyecto.md` | Qué es, con sus cifras; el método completo; el resumen de la hoja | Antes de tocar el método o al planificar |
| `equipo.md` | Tabla de los 14 agentes: modelo, esfuerzo, qué hace y dónde escribe; avisos y worktrees | Al elegir a quién encargar |
| `entorno.md` | Máquina, versiones, bloqueos y `config.toml` por secciones | Al tocar dependencias o configuración |
| `comandos.md` | Lanzador, comparador, consultas, integrar, prueba de referencia, autonomía y Docker | Al ejecutar algo que no sea pytest |
| `estructura.md` | Carpetas, tablas Delta por capas, sello y rastro de sesiones | Al buscar dónde está algo |

## Dónde quedó cada línea del CLAUDE.md anterior

Una fila por cada punto (viñeta, regla numerada o fila de tabla) del `CLAUDE.md` de antes de la 0.20. «Íntegra» quiere decir que la línea sigue igual, letra por letra; «tal cual», que se movió sin cambiar.

| Sección | Punto | Dónde queda |
| --- | --- | --- |
| Qué es | Sistema de detección y triaje de señales de farmacovigilancia sobre FAERS 2020–2025: 146,5… | `docs/claude/proyecto.md`, tal cual |
| Qué es | Nació como el TFB de Santos (aprobado el 16/10/2026) y evoluciona a producto por fases. La… | `docs/claude/proyecto.md`, tal cual |
| Qué es | Pipeline por lotes con PySpark y Delta Lake. La interfaz actual (Streamlit + Plotly) lee t… | `docs/claude/proyecto.md`, tal cual |
| Principios del proyecto | 1. Señal no es causalidad, y una tasa de notificación no es una incidencia. Se dice en cad… | CLAUDE.md, íntegra |
| Principios del proyecto | 2. Cada cifra es trazable: versión de datos (trimestres y versión Delta) y de código (comm… | CLAUDE.md, íntegra |
| Principios del proyecto | 3. Método antes que pantallas.… | CLAUDE.md, íntegra |
| Principios del proyecto | 4. Lo pesado, una vez (Spark); lo ligero, al momento (sin Spark).… | CLAUDE.md, íntegra |
| Principios del proyecto | 5. Abierto por defecto, respetando las licencias de terceros.… | CLAUDE.md, íntegra |
| Principios del proyecto | 6. Español primero.… | CLAUDE.md, íntegra |
| Principios del proyecto | 7. Nada del empleador de Santos: ni datos, ni clientes, ni conocimiento de producto. No se… | CLAUDE.md, íntegra |
| Principios del proyecto | 8. Coste cero: nada de APIs, servicios, licencias ni dependencias de pago, ni los modelos … | CLAUDE.md, íntegra |
| Principios del proyecto | 9. Todo queda escrito: cada sesión deja su entrada en la bitácora.… | CLAUDE.md, íntegra |
| Reglas de trabajo | 1. Una tarea de la hoja por rama: `faseN/<id>-<nombre-corto>`, por ejemplo `fase0/0.3-orde… | CLAUDE.md, íntegra |
| Reglas de trabajo | 2. **Commits en la rama, nunca en main.** Claude Code hace commit en la rama de la tarea t… | CLAUDE.md, íntegra |
| Reglas de trabajo | 3. **Autonomía.** Las tareas se llevan con `/avanza`. El equipo planifica, decide, impleme… | CLAUDE.md, íntegra |
| Reglas de trabajo | 4. Pasos pequeños y `pytest tests/ -q` después de cada cambio. Una tarea con pruebas en ro… | CLAUDE.md, íntegra |
| Reglas de trabajo | 5. Spark, siempre con el lanzador y su candado, y nunca dos ejecuciones a la vez: una fase… | CLAUDE.md, íntegra |
| Reglas de trabajo | 6. Nunca modifiques ni borres nada en `data/raw/`. Las tablas de datos solo se regeneran e… | CLAUDE.md, íntegra |
| Reglas de trabajo | 7. Conserva los comentarios del código tal cual, incluidas las grafías informales intencio… | CLAUDE.md, íntegra |
| Reglas de trabajo | 8. Comentarios, mensajes, documentación y textos de la interfaz, en español. No renombres … | CLAUDE.md, íntegra |
| Reglas de trabajo | 9. Umbrales y rutas, solo desde `config.toml` a través de `src/config.py`. Ni números mági… | CLAUDE.md, íntegra |
| Reglas de trabajo | 10. Instalar paquetes fuera de los bloqueos y borrar datos que no se regeneran son puertas… | CLAUDE.md, íntegra |
| Reglas de trabajo | 11. Al terminar, el «## Cierre de la tarea <id>» resume qué cambió, cifras de antes y desp… | CLAUDE.md, íntegra |
| Regla general | **El equipo decide y documenta; no pregunta.** Cada decisión con alternativas reales acaba… | CLAUDE.md, íntegra |
| Puertas duras: lo único que para el trabajo y le llega a Santos | P1 / Publicar fuera de main / Releases de datos, etiquetas, DOI, web pública, reescribir e… | CLAUDE.md, íntegra |
| Puertas duras: lo único que para el trabajo y le llega a Santos | P2 / Irreversible sobre datos / Borrar `data/raw` o tablas que no se regeneran; VACUUM por… | CLAUDE.md, íntegra |
| Puertas duras: lo único que para el trabajo y le llega a Santos | P3 / Dinero, legal o empleador / Cualquier coste, licencias de terminologías o de datos, c… | CLAUDE.md, íntegra |
| Puertas duras: lo único que para el trabajo y le llega a Santos | P4 / Decisión cerrada del proyecto / Cambiar «Método» o los principios de CLAUDE.md fuera … | CLAUDE.md, íntegra |
| Puertas duras: lo único que para el trabajo y le llega a Santos | P5 / Fuera de la hoja / Tarea nueva o ampliar una más de un 25 % /… | CLAUDE.md, íntegra |
| Puertas duras: lo único que para el trabajo y le llega a Santos | P6 / Seguridad real / Secreto, dato personal o término de la lista privada en algo ya comm… | CLAUDE.md, íntegra |
| Puertas duras: lo único que para el trabajo y le llega a Santos | Integrar en `main` y hacer push ya no es puerta (0.16): lo hace `autonomo.sh` cuando todo … | CLAUDE.md, íntegra |
| Puertas duras: lo único que para el trabajo y le llega a Santos | Al llegar a una puerta, el equipo deja hecho todo el trabajo preparatorio, escribe la deci… | CLAUDE.md, íntegra |
| Cómo se resuelven los desacuerdos sin preguntar a Santos | Un revisor marca «hay que arreglar» → se arregla. Como mucho dos vueltas por revisor.… | CLAUDE.md, íntegra |
| Cómo se resuelven los desacuerdos sin preguntar a Santos | Si tras dos vueltas sigue el desacuerdo → **arbitra el arquitecto** y su decisión queda en… | CLAUDE.md, íntegra |
| Cómo se resuelven los desacuerdos sin preguntar a Santos | En la validez científica del método, la última palabra es del **científico**; en seguridad… | CLAUDE.md, íntegra |
| Spark sin esperar | El equipo puede lanzar el pipeline él mismo, pero solo con el lanzador y su candado. Antes… | CLAUDE.md, íntegra |
| Seguridad | El repositorio es público. En lo que se versiona no puede haber secretos, rutas personales… | CLAUDE.md, íntegra |
| Seguridad | Secretos: nunca en código, logs, salidas, bitácora ni capturas. `.env`, `.env.*` y `.strea… | CLAUDE.md, íntegra |
| Seguridad | La lista de términos prohibidos solo la lee `scripts/git/terminos_prohibidos.sh`, que ense… | CLAUDE.md, íntegra |
| Seguridad | Código: `bandit` sin hallazgos de severidad media o alta. Nada de `eval`, `exec`, `pickle`… | CLAUDE.md, íntegra |
| Seguridad | Dependencias: versiones fijadas, `pip-audit` cada vez que cambien y licencias compatibles … | CLAUDE.md, íntegra |
| Seguridad | Red: descargas solo de las fuentes de la hoja (FDA y openFDA, NLM/RxNav, AEMPS/CIMA, EMA, … | CLAUDE.md, íntegra |
| Seguridad | `pre-commit` pasa antes de cada commit gitleaks, bandit y la lista privada de términos pro… | CLAUDE.md, íntegra |
| Seguridad | Docker sin usuario root (tarea 3.6). La web futura, con CSP estricta y sin cookies de segu… | CLAUDE.md, íntegra |
| Seguridad | Permisos (0.16): `.claude/hooks/autorizar.py` resuelve en PreToolUse y PermissionRequest l… | CLAUDE.md, íntegra |
| Seguridad | Ante la duda, para y pregunta.… | CLAUDE.md, íntegra |
| Equipo de agentes | Decisión / **arquitecto** / opus / xhigh / Plan, riesgos, nivel de la tarea, decisiones té… | CLAUDE.md y `docs/claude/equipo.md`: esfuerzo high; xhigh si la tarea cambia el método (0.20) |
| Equipo de agentes | Decisión / **cientifico** / opus / xhigh / Validez científica de las decisiones de método:… | CLAUDE.md y `docs/claude/equipo.md`: esfuerzo high; xhigh si la tarea cambia el método (0.20) |
| Equipo de agentes | Decisión / **metodo** / opus / high / Verifica fórmulas, cifras de antes y después y lengu… | `docs/claude/equipo.md`, tal cual |
| Equipo de agentes | Construcción / **estadistico** / opus / high / Implementa los métodos estadísticos: PRR/RO… | `docs/claude/equipo.md`: pasa a sonnet; las fórmulas nuevas, cientifico o metodo (0.20) |
| Equipo de agentes | Construcción / **ingeniero-datos** / sonnet / high / Spark, Delta, lanzador, sello, curaci… | `docs/claude/equipo.md`, tal cual |
| Equipo de agentes | Construcción / **fuentes** / sonnet / medium / Fuentes nuevas: RxNorm, RxClass, CIMA, open… | `docs/claude/equipo.md`, tal cual |
| Equipo de agentes | Construcción / **interfaz** / sonnet / medium / Streamlit hoy y la web definitiva después … | `docs/claude/equipo.md`, tal cual |
| Equipo de agentes | Construcción / **devops** / sonnet / medium / CI, Docker, pre-commit, dependencias y el pa… | `docs/claude/equipo.md`, tal cual |
| Equipo de agentes | Revisión / **calidad** / sonnet / medium / Pruebas, cifras de antes y después y reglas de … | `docs/claude/equipo.md`, tal cual |
| Equipo de agentes | Revisión / **seguridad** / sonnet / high / Secretos, lista privada, datos personales, códi… | `docs/claude/equipo.md`, tal cual |
| Equipo de agentes | Apoyo / **investigador** / sonnet / low / Documentación oficial, artículos y licencias en … | `docs/claude/equipo.md`, tal cual |
| Equipo de agentes | Apoyo / **jefe-proyecto** / sonnet / low / Elige la siguiente tarea por dependencias, llev… | `docs/claude/equipo.md`, tal cual |
| Equipo de agentes | Apoyo / **documentador** / haiku / medium / Bitácora, índice, ADR, CHANGELOG, README y «Pa… | `docs/claude/equipo.md`, tal cual |
| Equipo de agentes | Apoyo / **supervisor** / sonnet / medium / Solo en modo autónomo (`autonomo.sh`, `--agent … | `docs/claude/equipo.md`, tal cual |
| Equipo de agentes | Qué agentes entran según el nivel de la tarea. El arquitecto la clasifica al planificarla;… | CLAUDE.md, íntegra |
| Equipo de agentes | **A · Crítica** / Toca el método, las cifras de señales, los datos de entrada, la segurida… | CLAUDE.md, íntegra |
| Equipo de agentes | **B · Normal** / Código o configuración sin tocar el método ni las cifras / arquitecto → c… | CLAUDE.md, íntegra |
| Equipo de agentes | **C · Ligera** / Solo documentación, configuración pequeña o menos de 2 h / plan corto de … | CLAUDE.md, íntegra |
| Equipo de agentes | Los permisos los imponen hooks, no solo los prompts: `solo_en.py` limita dónde escribe cad… | CLAUDE.md, íntegra |
| Equipo de agentes | La sesión principal va en sonnet y orquesta. Opus solo en arquitecto, cientifico, metodo y… | CLAUDE.md, «Equipo»: reescrita con los modelos de la 0.20 |
| Equipo de agentes | Nunca dos agentes de opus a la vez.… | CLAUDE.md, íntegra |
| Equipo de agentes | Búsquedas en el código con el agente integrado Explore, no leyendo ficheros enteros.… | `docs/claude/equipo.md`, tal cual |
| Equipo de agentes | `guarda_git.py` (en `.claude/settings.json`, para la sesión principal y todos los agentes)… | CLAUDE.md, íntegra |
| Equipo de agentes | Los avisos al móvil son los de Remote Control: en `/config`, «Push when Claude decides» y … | `docs/claude/equipo.md`, tal cual |
| Equipo de agentes | La sesión principal implementa los pasos que el plan no da a un constructor. Los revisores… | CLAUDE.md, íntegra |
| Equipo de agentes | El límite de uso del plan es compartido: los revisores solo entran cuando cambia su área y… | CLAUDE.md, íntegra |
| Equipo de agentes | Varias tareas a la vez: una por worktree (`git worktree add ../pharmasignal-<id> -b faseN/… | `docs/claude/equipo.md`, tal cual |
| Bitácora y trazabilidad | `docs/bitacora/AAAA-MM-DD_<id>-<tema>.md`: una entrada por sesión, con `docs/bitacora/PLAN… | CLAUDE.md, «Bitácora»: las tres líneas, condensadas en una |
| Bitácora y trazabilidad | `docs/decisiones/NNNN-<titulo>.md`: un ADR por decisión con alternativas, con `docs/decisi… | CLAUDE.md, «Bitácora»: condensada con la anterior |
| Bitácora y trazabilidad | `CHANGELOG.md` con el formato Keep a Changelog; lo nuevo va en «Sin publicar».… | CLAUDE.md, «Bitácora»: condensada con la anterior |
| Bitácora y trazabilidad | La bitácora es pública: sin horas de trabajo de Santos (reales o estimadas), sin datos per… | CLAUDE.md, íntegra |
| Bitácora y trazabilidad | Una tarea se cierra con un mensaje que empieza por «## Cierre de la tarea <id>», y cualqui… | CLAUDE.md, íntegra |
| Bitácora y trazabilidad | Rastro sin IA (`rastro_sesion.py`): al salir, cada sesión deja en `$PHARMASIGNAL_PRIVADO/s… | CLAUDE.md, «Bitácora» (resumida); íntegra en `docs/claude/estructura.md` |
| Bitácora y trazabilidad | Las capturas para «Para contar» van en `docs/img/AAAA-MM-DD_<tema>.png` y las revisa el ag… | CLAUDE.md, íntegra |
| Entorno | WSL2 con Ubuntu 24.04, 24 GB de RAM y 12 núcleos. Proyecto en `~/pharmasignal` y entorno v… | `docs/claude/entorno.md`, tal cual |
| Entorno | Versiones: PySpark 4.1.1, delta-spark 4.3.1, deltalake 1.6.2, pyarrow 24.0.0, pandas 3.0.3… | `docs/claude/entorno.md`, tal cual |
| Entorno | Bloqueos completos (0.7), con las transitivas: `requirements.txt` (pipeline e interfaz), `… | `docs/claude/entorno.md`, tal cual |
| Entorno | pyarrow va fijado en 24.0.0: la 25.0.0 provoca SIGSEGV con deltalake 1.6.2 y el proceso mu… | `docs/claude/entorno.md`, tal cual |
| Entorno | Spark en local: `local[*]`, driver de 16g, executor de 8g y `spark.sql.shuffle.partitions`… | `docs/claude/entorno.md`, tal cual |
| Entorno | Nunca uses `inferSchema=True` al leer el ASCII de FAERS: hay campos con varios valores sep… | `docs/claude/entorno.md`, tal cual |
| Entorno | El hook de inicio de sesión activa el entorno virtual para las órdenes de Claude, también … | `docs/claude/entorno.md`, tal cual |
| Entorno | Variables de entorno (en `~/.bashrc`, nunca en el repo): `PHARMASIGNAL_BASE` (raíz de los … | `docs/claude/entorno.md`, tal cual |
| Configuración | Umbrales y rutas en `config.toml`, leídos con `src/config.py`, que los expone con el prefi… | `docs/claude/entorno.md`, tal cual |
| Configuración | Secciones: `[rutas]` (raw, bronce, plata, oro, diccionarios, outputs, logs, ejecuciones y … | `docs/claude/entorno.md`, tal cual |
| Configuración | Si esta sección no coincide con lo que dejó la tarea 0.2, manda el código: corrígela aquí.… | `docs/claude/entorno.md`, tal cual |
| Configuración | `[autonomia]` (0.16): espera al CI (30 min), `ficheros_protegidos` (no se integran solos),… | `docs/claude/entorno.md`, con `estado_max_kb` añadido (0.20) |
| Comandos | Entorno: `source .venv/bin/activate`… | `docs/claude/comandos.md`, tal cual |
| Comandos | Pruebas: `pytest tests/ -q`. El CI (`.github/workflows/pruebas.yml`) instala el bloqueo en… | `docs/claude/comandos.md`, con la forma en paralelo (0.20); la orden básica sigue en CLAUDE.md |
| Comandos | Calidad antes del commit: `pre-commit run --all-files`… | `docs/claude/comandos.md`, tal cual |
| Comandos | Pipeline, siempre con el lanzador (0.3): `python src/lanzador.py --lista` (plan, sin ejecu… | `docs/claude/comandos.md`, tal cual |
| Comandos | Comparar tablas sin Spark (0.4), siempre con el candado: `python scripts/comparar_tablas.p… | `docs/claude/comandos.md`, tal cual |
| Comandos | Avanzar: `/avanza` o `/avanza <id>` (`/tarea <id>` queda como alias). Estado: `/estado`. S… | `docs/claude/comandos.md`, tal cual |
| Comandos | Integrar una tarea (Santos): `scripts/git/integrar.sh faseN/<id>-<nombre>`. Pasa pruebas y… | `docs/claude/comandos.md`, tal cual |
| Comandos | Prueba de referencia (0.5): `pytest tests/test_referencia_pipeline.py -q --referencia` lan… | `docs/claude/comandos.md`, tal cual |
| Comandos | Consultas del cientifico, sin Spark y solo agregadas (0.14): `python scripts/ciencia/consu… | `docs/claude/comandos.md`, tal cual |
| Comandos | Interfaz, comprobación: `python scripts/comprobar_interfaz.py` (12 recorridos con AppTest)… | `docs/claude/comandos.md`, tal cual |
| Comandos | Interfaz: `streamlit run src/app/streamlit_app.py`… | `docs/claude/comandos.md`, tal cual |
| Comandos | Modo autónomo (0.16), lo lanza Santos: `scripts/autonomo.sh --instalar` (una vez, y tras i… | `docs/claude/comandos.md`, tal cual |
| Comandos | Docker, solo la interfaz: `docker build -f docker/Dockerfile -t pharmasignal:1.0 .` y `doc… | `docs/claude/comandos.md`, tal cual |
| Comandos | Otra tarea en paralelo: `git worktree add ../pharmasignal-<id> -b faseN/<id>-<nombre>`, `c… | `docs/claude/comandos.md`, tal cual |
| Estructura | `src/ingesta` (2): `ingesta_faers.py` lee `data/raw/faers_ascii_*/ASCII/{DEMO,DRUG,REAC,OU… | `docs/claude/estructura.md`, tal cual |
| Estructura | `src/curacion` (12): un `curar_*.py` por tabla, `curar_geografia.py`, `traducir_terminos.p… | `docs/claude/estructura.md`, tal cual |
| Estructura | `src/analisis` (8): `prr_ror.py`, `analisis_geografico.py`, `analisis_temporal.py`, `anali… | `docs/claude/estructura.md`, tal cual |
| Estructura | `src/app` (2): `streamlit_app.py` y `consultas_explorador.py`.… | `docs/claude/estructura.md`, tal cual |
| Estructura | `src/config.py` y `config.toml` (0.2); `src/lanzador.py` (0.3); `src/sello.py` y `scripts/… | `docs/claude/estructura.md`, tal cual |
| Estructura | `docs/criterio.md` (0.8), `docs/bitacora`, `docs/decisiones`, `docs/ciencia` (dictámenes d… | `docs/claude/estructura.md`, tal cual |
| Estructura | Autonomía total (0.16): `.claude/hooks/autorizar.py` y `saneado.py`, `.claude/agents/super… | `docs/claude/estructura.md`, tal cual |
| Estructura | `.claude/agents` (14, 0.14 y 0.16), `.claude/skills/avanza`, `estado`, `tarea` (alias), `c… | `docs/claude/estructura.md`, tal cual |
| Datos | `data/raw/`: 24 carpetas, de `faers_ascii_2020q1` a `faers_ascii_2025q4`. Cada una tiene `… | `docs/claude/estructura.md`, tal cual |
| Datos | Desde el 11/03/2026 la FDA publica FAERS como AEMS. Los extractos trimestrales siguen en e… | `docs/claude/estructura.md`, tal cual |
| Datos | `data/diccionarios/`: `paises.txt` y `terminos_es.txt`.… | `docs/claude/estructura.md`, tal cual |
| Datos | Tablas Delta por capas (0.11), 40 en total; cada fase lee la capa anterior y escribe la su… | `docs/claude/estructura.md`, tal cual |
| Datos | `data/bronce/` (7, ingesta): `demo`, `drug`, `indi`, `outc`, `reac`, `rpsr`, `ther`.… | `docs/claude/estructura.md`, tal cual |
| Datos | `data/plata/` (9, curación): los 7 `*_curado`, `demo_geo` y `trad_terminos`.… | `docs/claude/estructura.md`, tal cual |
| Datos | `data/oro/` (24, análisis; la temporal `_tmp_expl_cruce` también va aquí): `senales_prr_ro… | `docs/claude/estructura.md`, tal cual |
| Datos | `data/ejecuciones/` (0.4): tabla Delta del lanzador, fuera de las capas, con una fila por … | `docs/claude/estructura.md`, tal cual |
| Datos | Sello (0.4, ADR 0024): cada tabla lleva en el `userMetadata` del commit que escribió sus d… | `docs/claude/estructura.md`, tal cual |
| Datos | `outputs/`: logs (`outputs/logs/`, del lanzador), fotos del comparador (`outputs/comparaci… | `docs/claude/estructura.md`, tal cual |
| Método | El criterio completo, con sus valores y los fallos conocidos, está en `docs/criterio.md`. … | `docs/claude/proyecto.md`, tal cual |
| Método | Criterio de señal (`es_senal`): PRR ≥ 2, a ≥ 3 y χ² ≥ 4; en España, a ≥ 5. Corrección: +0,… | `docs/claude/proyecto.md`, tal cual |
| Método | ROR con su IC95: columna aparte (`ror_significativo`, límite inferior > 1), que no entra e… | `docs/claude/proyecto.md`, tal cual |
| Método | Solo el fármaco sospechoso principal. Se deduplica por caso, con la mayor `caseversion`. L… | `docs/claude/proyecto.md`, tal cual |
| Método | Desde 2025Q3, FAERS pasa a `EU` el país de todo el EEE (España incluida), así que el análi… | `docs/claude/proyecto.md`, tal cual |
| Método | De fuera de EE. UU., la FDA solo exige los casos graves e inesperados: España en FAERS es … | `docs/claude/proyecto.md`, tal cual |
| Método | Nunca un denominador común entre bases distintas (FAERS, EudraVigilance, VAERS, MAUDE): ca… | `docs/claude/proyecto.md`, tal cual |
| Método | Las tasas por exposición (2.10) son tasas de notificación, no incidencias.… | `docs/claude/proyecto.md`, tal cual |
| Hoja de ruta | **Fase 0 · Base técnica (hasta el 26/11/2026):** 0.1 etiqueta, ramas y CHANGELOG · 0.2 con… | `docs/claude/proyecto.md`, tal cual |
| Hoja de ruta | **Fase 1 · Método creíble (27/11/2026–20/02/2027):** 1.0 casos eliminados (primero) · 1.1 … | `docs/claude/proyecto.md`, tal cual |
| Hoja de ruta | **Fase 2 · Triaje útil (21/02–18/06/2027):** 2.1 etiquetas FDA · 2.2 ficha de CIMA · 2.3 e… | `docs/claude/proyecto.md`, tal cual |
| Hoja de ruta | **Fase 3 · Plataforma (19/06–12/11/2027):** 3.1 carga incremental · 3.2 orquestación · 3.3… | `docs/claude/proyecto.md`, tal cual |
| Hoja de ruta | **Después:** puerta «producto digno» (hacia el 15/11/2027), ronda de contactos y Fase 5 co… | `docs/claude/proyecto.md`, tal cual |
