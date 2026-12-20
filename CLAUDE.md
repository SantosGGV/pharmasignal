# PharmaSignal — instrucciones para Claude Code

## Qué es
- Sistema de detección y triaje de señales de farmacovigilancia sobre FAERS 2020–2025: 146,5 M de registros en bruto, 113,3 M curados, 868.000 combinaciones fármaco–reacción evaluadas y 460.000 señales.
- Nació como el TFB de Santos (aprobado el 16/10/2026) y evoluciona a producto por fases. La hoja de ruta completa es privada y vive fuera del repositorio, en `$PHARMASIGNAL_PRIVADO/hoja_de_ruta.md`. Si discrepa de este fichero, manda la hoja.
- Pipeline por lotes con PySpark y Delta Lake. La interfaz actual (Streamlit + Plotly) lee tablas ya calculadas con `deltalake`, sin Spark; la definitiva será una web estática con DuckDB-WASM (tareas 2.9 y 3.9). Docker solo empaqueta la interfaz.

## Principios del proyecto
1. Señal no es causalidad, y una tasa de notificación no es una incidencia. Se dice en cada pantalla, informe y texto.
2. Cada cifra es trazable: versión de datos (trimestres y versión Delta) y de código (commit).
3. Método antes que pantallas.
4. Lo pesado, una vez (Spark); lo ligero, al momento (sin Spark).
5. Abierto por defecto, respetando las licencias de terceros.
6. Español primero.
7. Nada del empleador de Santos: ni datos, ni clientes, ni conocimiento de producto. No se nombra al empleador en nada de lo que se versiona.
8. Coste cero: nada de APIs, servicios, licencias ni dependencias de pago, ni los modelos `fable` o `best`, que pueden gastar créditos de uso. Si algo cuesta dinero, para y pregunta.
9. Todo queda escrito: cada sesión deja su entrada en la bitácora.

## Reglas de trabajo
1. Una tarea de la hoja por rama: `faseN/<id>-<nombre-corto>`, por ejemplo `fase0/0.3-orden`. Nunca trabajes en `main` ni mezcles tareas en una rama.
2. **Commits en la rama, nunca en main.** Claude Code hace commit en la rama de la tarea tras cada paso en verde, con el prefijo `[<id>]`, sin `Co-Authored-By` ni `Claude-Session` y sin saltarse pre-commit. Integra en main `scripts/autonomo.sh` con `integrar.sh --auto` (copia instalada de solo lectura, fuera de Claude) cuando la tarea está cerrada, todo está en verde y no toca ficheros protegidos; espera al CI y, si falla, revierte solo. Lo protegido (`[autonomia].ficheros_protegidos`) lo integra Santos a mano con `scripts/git/integrar.sh`. Claude nunca lanza `integrar.sh` ni hace push.
3. **Autonomía.** Las tareas se llevan con `/avanza`. El equipo planifica, decide, implementa, revisa y documenta sin pedir validación a Santos. Cada decisión con alternativas queda en un ADR «aceptada (decidida por el equipo)». Solo se para en las puertas duras.
4. Pasos pequeños y `pytest tests/ -q` después de cada cambio. Una tarea con pruebas en rojo no está terminada.
5. Spark, siempre con el lanzador y su candado, y nunca dos ejecuciones a la vez: una fase completa tarda minutos y el pico de memoria llega a unos 15,7 GB. El equipo lo lanza sin esperar a Santos si hay memoria (ver «Spark sin esperar»).
6. Nunca modifiques ni borres nada en `data/raw/`. Las tablas de datos solo se regeneran ejecutando su script.
7. Conserva los comentarios del código tal cual, incluidas las grafías informales intencionadas («pandemos», «órden», «distringuir», «fronten»).
8. Comentarios, mensajes, documentación y textos de la interfaz, en español. No renombres funciones, tablas ni columnas sin que lo pida la tarea.
9. Umbrales y rutas, solo desde `config.toml` a través de `src/config.py`. Ni números mágicos ni rutas escritas a mano.
10. Instalar paquetes fuera de los bloqueos y borrar datos que no se regeneran son puertas duras; lo demás se decide sin preguntar. CI y Docker los lleva devops.
11. Al terminar, el «## Cierre de la tarea <id>» resume qué cambió, cifras de antes y después, pruebas, decisiones del equipo con su ADR, puertas abiertas y la orden de integrar. Nunca inventes una cifra: si no se midió, dilo.

## Autonomía y puertas duras
### Regla general
**El equipo decide y documenta; no pregunta.** Cada decisión con alternativas reales acaba en un ADR con estado «aceptada (decidida por el equipo)», con las opciones, la elegida y por qué. Santos puede revisar y revertir cualquier ADR después. Una decisión que no es una puerta dura **no se le pregunta**.

### Puertas duras: lo único que para el trabajo y le llega a Santos
| # | Puerta | Ejemplos |
| --- | --- | --- |
| P1 | Publicar fuera de main | Releases de datos, etiquetas, DOI, web pública, reescribir el historial |
| P2 | Irreversible sobre datos | Borrar `data/raw` o tablas que no se regeneran; VACUUM por debajo de 7 días |
| P3 | Dinero, legal o empleador | Cualquier coste, licencias de terminologías o de datos, cualquier cosa del empleador |
| P4 | Decisión cerrada del proyecto | Cambiar «Método» o los principios de CLAUDE.md fuera de una tarea que lo pida |
| P5 | Fuera de la hoja | Tarea nueva o ampliar una más de un 25 % |
| P6 | Seguridad real | Secreto, dato personal o término de la lista privada en algo ya commiteado |

Integrar en `main` y hacer push ya no es puerta (0.16): lo hace `autonomo.sh` cuando todo pasa, y un push a main se deshace con `git revert`. Cambiar `.claude/` o CLAUDE.md (la antigua P7) es una decisión del equipo con ADR, salvo que afloje una puerta, una regla `deny`, `guarda_git.py` o `autorizar.py`: eso es P4. Lo protegido no se integra solo: lo integra Santos.

Al llegar a una puerta, el equipo deja hecho todo el trabajo preparatorio, escribe la decisión pendiente con las opciones y su recomendación, y para. Si puede, sigue con otra parte de la tarea que no dependa de esa puerta.

### Cómo se resuelven los desacuerdos sin preguntar a Santos
- Un revisor marca «hay que arreglar» → se arregla. Como mucho dos vueltas por revisor.
- Si tras dos vueltas sigue el desacuerdo → **arbitra el arquitecto** y su decisión queda en un ADR.
- En la validez científica del método, la última palabra es del **científico**; en seguridad, de **seguridad**. Los dos tienen veto en su área. Un veto solo llega a Santos si choca con una puerta dura.

### Spark sin esperar
El equipo puede lanzar el pipeline él mismo, pero solo con el lanzador y su candado. Antes comprueba que hay al menos 18 GB de memoria disponible (`free -g`, columna *available*) y que no hay otra ejecución en marcha. Si no hay memoria, espera y lo dice; nunca fuerza.

## Seguridad
- El repositorio es público. En lo que se versiona no puede haber secretos, rutas personales, nombres de usuario, correos, horarios de trabajo ni nada del empleador. Lo privado vive en `$PHARMASIGNAL_PRIVADO`, fuera del repo.
- Secretos: nunca en código, logs, salidas, bitácora ni capturas. `.env`, `.env.*` y `.streamlit/secrets.toml` no se leen ni se versionan. gitleaks se lanza siempre con `--redact`. Las credenciales de la carpeta personal (`~/.ssh`, `~/.git-credentials`, `~/.config/gh` y `~/.netrc`) están bloqueadas en `.claude/settings.json`.
- La lista de términos prohibidos solo la lee `scripts/git/terminos_prohibidos.sh`, que enseña fichero:línea y nunca el término. Ni la lista, ni `horas.csv`, ni `horas_sesiones.csv` ni el token de `autonomo.sh` se abren desde Claude Code.
- Código: `bandit` sin hallazgos de severidad media o alta. Nada de `eval`, `exec`, `pickle` con datos externos, `subprocess` con `shell=True` ni `yaml.load` sin `SafeLoader`. Los ficheros de FAERS/AEMS y las respuestas de las APIs son entrada externa: se validan.
- Dependencias: versiones fijadas, `pip-audit` cada vez que cambien y licencias compatibles (nada «no comercial» ni de pago).
- Red: descargas solo de las fuentes de la hoja (FDA y openFDA, NLM/RxNav, AEMPS/CIMA, EMA, CMS, AHRQ, OCDE y Europe PMC), con suma sha256 y fecha registradas.
- `pre-commit` pasa antes de cada commit gitleaks, bandit y la lista privada de términos prohibidos; pip-audit, si cambian los requisitos; y las pruebas, si cambia código. Nunca se salta con `--no-verify`.
- Docker sin usuario root (tarea 3.6). La web futura, con CSP estricta y sin cookies de seguimiento.
- Permisos (0.16): `.claude/hooks/autorizar.py` resuelve en PreToolUse y PermissionRequest lo que antes se preguntaba: aprueba lo que no es puerta y deniega P1–P6 con motivo, y anota cada decisión, saneada, en `$PHARMASIGNAL_PRIVADO/autorizaciones.log`. Si falla, bloquea (`onFailure: "block"`), y no puede depender de ningún módulo que se pueda retirar (`tests/test_autorizar.py`). En modo autónomo es de lista blanca. Sandbox de Bash (bubblewrap y socat) con los dominios exactos de `[autonomia].dominios`; en modo autónomo es obligatorio.
- Ante la duda, para y pregunta.

## Equipo de agentes (`.claude/agents/`, 0.13, 0.14 y 0.16)
| Grupo | Agente | Modelo | Esfuerzo | Qué hace | Dónde escribe |
| --- | --- | --- | --- | --- | --- |
| Decisión | **arquitecto** | opus | xhigh | Plan, riesgos, nivel de la tarea, decisiones técnicas y arbitraje | Nada (solo lee) |
| Decisión | **cientifico** | opus | xhigh | Validez científica de las decisiones de método: hipótesis, amenazas a la validez, falsación y bibliografía. Veto en método | `docs/ciencia/` |
| Decisión | **metodo** | opus | high | Verifica fórmulas, cifras de antes y después y lenguaje (señal ≠ causalidad) | Nada (Bash de solo lectura) |
| Construcción | **estadistico** | opus | high | Implementa los métodos estadísticos: PRR/ROR, BCPNN, MGPS, validación OMOP | `src/analisis/`, `tests/` |
| Construcción | **ingeniero-datos** | sonnet | high | Spark, Delta, lanzador, sello, curación e ingesta; rendimiento y memoria | `src/ingesta/`, `src/curacion/`, `src/lanzador.py`, `src/sello.py`, `src/config.py`, `config.toml`, `scripts/` (salvo `scripts/git/` y `scripts/deps/`), `tests/` |
| Construcción | **fuentes** | sonnet | medium | Fuentes nuevas: RxNorm, RxClass, CIMA, openFDA, Europe PMC; contratos de datos, sumas sha256 y licencias | `src/ingesta/fuentes/`, `data/diccionarios/`, `tests/` |
| Construcción | **interfaz** | sonnet | medium | Streamlit hoy y la web definitiva después (2.9 y 3.9): accesibilidad, rendimiento y avisos | `src/app/`, `scripts/comprobar_interfaz.py`, `tests/` |
| Construcción | **devops** | sonnet | medium | CI, Docker, pre-commit, dependencias y el paquete de la demo (sin publicarlo) | `.github/`, `docker/`, `requirements*.txt`, `.pre-commit-config.yaml`, `scripts/git/`, `scripts/deps/` |
| Revisión | **calidad** | sonnet | medium | Pruebas, cifras de antes y después y reglas de CLAUDE.md | `tests/` |
| Revisión | **seguridad** | sonnet | high | Secretos, lista privada, datos personales, código, dependencias, Docker y licencias. Veto en seguridad | Nada (Bash de solo lectura) |
| Apoyo | **investigador** | sonnet | low | Documentación oficial, artículos y licencias en la web, con cita | Nada (solo lee) |
| Apoyo | **jefe-proyecto** | sonnet | low | Elige la siguiente tarea por dependencias, lleva el estado y avisa de los retrasos | `$PHARMASIGNAL_PRIVADO/hoja_de_ruta.md` (solo la columna Estado) y `$PHARMASIGNAL_PRIVADO/estado.md` |
| Apoyo | **documentador** | haiku | medium | Bitácora, índice, ADR, CHANGELOG, README y «Para contar» | `docs/` (salvo `docs/ciencia/`), `CHANGELOG.md`, `README.md` |
| Apoyo | **supervisor** | sonnet | medium | Solo en modo autónomo (`autonomo.sh`, `--agent supervisor`): encadena tareas con el flujo de /avanza delegando cada paso, arbitra los atascos y termina con `motivo=…` | `$PHARMASIGNAL_PRIVADO/estado.md`, `supervisor.log` y `progreso.json` |


Qué agentes entran según el nivel de la tarea. El arquitecto la clasifica al planificarla; en el nivel C, la sesión principal.

| Nivel | Cuándo | Flujo |
| --- | --- | --- |
| **A · Crítica** | Toca el método, las cifras de señales, los datos de entrada, la seguridad o algo cercano a una puerta | arquitecto → cientifico (dictamen previo) → constructores → metodo, calidad y seguridad en paralelo → cientifico (dictamen final) → documentador |
| **B · Normal** | Código o configuración sin tocar el método ni las cifras | arquitecto → constructores → calidad y seguridad en paralelo → documentador |
| **C · Ligera** | Solo documentación, configuración pequeña o menos de 2 h | plan corto de la sesión principal → un constructor o la sesión principal → seguridad → documentador. Sin opus |

- Los permisos los imponen hooks, no solo los prompts: `solo_en.py` limita dónde escribe cada agente y `solo_lectura.py` deja a los revisores un Bash de solo lectura. Solo corren en carpetas de confianza.
- La sesión principal va en sonnet y orquesta. Opus solo en arquitecto, cientifico, metodo y estadistico.
- Nunca dos agentes de opus a la vez.
- Búsquedas en el código con el agente integrado Explore, no leyendo ficheros enteros.
- `guarda_git.py` (en `.claude/settings.json`, para la sesión principal y todos los agentes) bloquea el commit en main, el push, el merge en main, rebase, reset --hard, clean, tag, branch -D, cualquier forma de saltarse pre-commit y lanzar `integrar.sh` o `autonomo.sh` (0.16).
- Los avisos al móvil son los de Remote Control: en `/config`, «Push when Claude decides» y «Push when actions required». En modo autónomo (`claude -p`) no hay avisos push: las puertas y el CI en rojo quedan al final de `estado.md` y en `supervisor.log`.
- La sesión principal implementa los pasos que el plan no da a un constructor. Los revisores devuelven «hay que arreglar sí o sí» y «opcional/menor»; lo primero se corrige antes de cerrar, con dos vueltas de revisión como mucho.
- El límite de uso del plan es compartido: los revisores solo entran cuando cambia su área y nunca se lanzan agentes «por si acaso».
- Varias tareas a la vez: una por worktree (`git worktree add ../pharmasignal-<id> -b faseN/<id>-<nombre>` y `claude` dentro). Los datos se comparten con `PHARMASIGNAL_BASE`; Spark, de uno en uno.

## Bitácora y trazabilidad
- `docs/bitacora/AAAA-MM-DD_<id>-<tema>.md`: una entrada por sesión, con `docs/bitacora/PLANTILLA.md`; índice en `docs/bitacora/README.md`.
- `docs/decisiones/NNNN-<titulo>.md`: un ADR por decisión con alternativas, con `docs/decisiones/PLANTILLA.md`.
- `CHANGELOG.md` con el formato Keep a Changelog; lo nuevo va en «Sin publicar».
- La bitácora es pública: sin horas de trabajo de Santos (reales o estimadas), sin datos personales y sin nada del empleador; los tiempos de ejecución, los permisos y las versiones sí caben. Las horas las lleva Santos en su registro privado.
- Una tarea se cierra con un mensaje que empieza por «## Cierre de la tarea <id>», y cualquier otra sesión con `/cerrar` («## Cierre de la sesión»). El hook de cierre comprueba que hay entrada de bitácora de hoy y `guardar_cierre.py` guarda el Cierre tal cual en `$PHARMASIGNAL_PRIVADO/cierres/`.
- Rastro sin IA (`rastro_sesion.py`): al salir, cada sesión deja en `$PHARMASIGNAL_PRIVADO/sesiones/` su rama, sus commits y sus ficheros tocados; si tocó algo fuera de `docs/` sin entrada de bitácora, el inicio siguiente avisa para que el documentador la escriba desde el rastro. Las sesiones de más de 24 h sin salida se cierran como «sesión sin cierre». Las horas de inicio y fin solo van en `horas_sesiones.csv`, que Claude no lee.
- Las capturas para «Para contar» van en `docs/img/AAAA-MM-DD_<tema>.png` y las revisa el agente de seguridad antes de versionarlas.

## Entorno
- WSL2 con Ubuntu 24.04, 24 GB de RAM y 12 núcleos. Proyecto en `~/pharmasignal` y entorno virtual en `~/pharmasignal/.venv` (Python 3.12). Java 17 (OpenJDK).
- Versiones: PySpark 4.1.1, delta-spark 4.3.1, deltalake 1.6.2, pyarrow 24.0.0, pandas 3.0.3, Streamlit 1.66.1 y Plotly 6.9.0.
- Bloqueos completos (0.7), con las transitivas: `requirements.txt` (pipeline e interfaz), `requirements-interfaz.txt` (la imagen Docker, mismas versiones) y `requirements-traduccion.txt` (venv aparte para `traducir_terminos.py`, porque argostranslate fija stanza 1.10.1). Una subida se hace a mano en el bloqueo y se comprueba con `python scripts/deps/comprobar_bloqueo.py <bloqueo>`.
- pyarrow va fijado en 24.0.0: la 25.0.0 provoca SIGSEGV con deltalake 1.6.2 y el proceso muere sin traza (código de salida 139).
- Spark en local: `local[*]`, driver de 16g, executor de 8g y `spark.sql.shuffle.partitions` = 200.
- Nunca uses `inferSchema=True` al leer el ASCII de FAERS: hay campos con varios valores separados por comas. Se lee todo como STRING y se tipa en la curación.
- El hook de inicio de sesión activa el entorno virtual para las órdenes de Claude, también en un worktree (con el del repositorio principal).
- Variables de entorno (en `~/.bashrc`, nunca en el repo): `PHARMASIGNAL_BASE` (raíz de los datos) y `PHARMASIGNAL_PRIVADO` (carpeta privada con la hoja de ruta y la lista de términos prohibidos).

## Configuración
- Umbrales y rutas en `config.toml`, leídos con `src/config.py`, que los expone con el prefijo de su sección (por ejemplo, `config.SENAL_PRR_MIN`). `PHARMASIGNAL_BASE` cambia la raíz de los datos (worktrees y Docker).
- Secciones: `[rutas]` (raw, bronce, plata, oro, diccionarios, outputs, logs, ejecuciones y comparaciones; `curated` y `migrar_capas.py` se retiraron en la 0.9); `[senal]` (prr_min 2.0, casos_min 3, chi2_min 4.0 y ror_ic_inf_umbral 1.0; su significado, en `docs/criterio.md`); `[interfaz]` (min_casos_respaldo 20); `[proyecto]` (url_codigo y url_licencia, los enlaces del pie de la interfaz); `[listados]` (trivial_min_c 100 y trivial_min_reportes_farmaco 200); `[geografia]` (min_casos_es 5, min_casos_global 20, min_casos_divergencia 30, min_global_divergencia 150, min_reportes_pais 5000, último trimestre de España 2025q2 y trimestres recodificados 2025q3 y 2025q4); `[explorador]` (min_reportes_farmaco 5000, min_casos_reaccion 1000 y min_reportes_pais 10000); `[comparador]` (rtol 1e-9, filas_lote 1.000.000 y cruzar_max_filas 2.000.000, de `scripts/comparar_tablas.py`); `[ciencia]` (memoria_gb 6, filas_lote 1.000.000, grupos_max 10.000 y limite_filas 50, de `scripts/ciencia/consulta.py`); `[lanzador]` (candado en `~/.cache/pharmasignal/pipeline.lock`, espacio_min_gb 25 en el disco con menos libre entre la base, la temporal y `discos_extra` (`/mnt/c`, el que se llena de verdad en WSL2), espera_terminar_s 30, las cinco `[[lanzador.fases]]` con sus scripts y claves de `[rutas]`, y `[[lanzador.fuera]]` con `traducir_terminos.py`); `[referencia]` (muestra en `tests/referencia/muestra`, memoria_min_gb 18, rtol 1e-9 y `[[referencia.fuera]]` con los scripts que la prueba de referencia no ejecuta y su motivo; 0.5).
- Si esta sección no coincide con lo que dejó la tarea 0.2, manda el código: corrígela aquí.
- `[autonomia]` (0.16): espera al CI (30 min), `ficheros_protegidos` (no se integran solos), `ficheros_maquinaria` (no se editan en modo autónomo), `dominios` y `dominios_consulta` (exactos), retrocesos tras el límite de uso, tope de sesiones por día, sesiones «sigue» seguidas sin commits (`sesiones_sigue_max`), horas máximas por sesión y retención de logs. `autorizar.py`, `integrar.sh --auto` y `autonomo.sh` la leen de la copia instalada, nunca del árbol de trabajo.

## Comandos
- Entorno: `source .venv/bin/activate`
- Pruebas: `pytest tests/ -q`. El CI (`.github/workflows/pruebas.yml`) instala el bloqueo en un entorno limpio y comprueba que da las mismas versiones, pasa pip-audit sobre los tres bloqueos, las pruebas y, en otro trabajo, construye la imagen y la recorre con AppTest.
- Calidad antes del commit: `pre-commit run --all-files`
- Pipeline, siempre con el lanzador (0.3): `python src/lanzador.py --lista` (plan, sin ejecutar), `todo`, `--desde <fase>` o `--solo <fase>`. Las fases, en su orden obligatorio, son `ingesta`, `curacion`, `validacion`, `analisis` y `control`, y se declaran en `config.toml`. Sobre la base del repositorio, las fases que escriben tablas piden `--confirmar`; para reconstruir sin pisar los datos, base aparte con `PHARMASIGNAL_BASE`. Logs en `outputs/logs/`. Códigos de salida: el del script que falle, 2 (uso o comprobaciones previas), 75 (candado ocupado) y 130 (interrumpido). Cada ejecución tiene un id que sella las tablas que escribe y queda anotada en `data/ejecuciones` (0.4); los scripts que escriben tablas salen con 2 si no los lanza el lanzador. `traducir_terminos.py` queda fuera: se ejecuta a mano con su propio venv (`requirements-traduccion.txt`) y sella como «manual».
- Comparar tablas sin Spark (0.4), siempre con el candado: `python scripts/comparar_tablas.py foto --etiqueta <e>` antes y después de reconstruir y `comparar <antes.json> <después.json>`; `cruzar` (tablas pequeñas), `empates`, `acotar` (tablas grandes, por clave), `agregada` (tablas de oro por trimestre) y `senales`. Fotos en `outputs/comparaciones/`.
- Avanzar: `/avanza` o `/avanza <id>` (`/tarea <id>` queda como alias). Estado: `/estado`. Sin cabeza: `/continuo`, solo dentro de `scripts/autonomo.sh`.
- Integrar una tarea (Santos): `scripts/git/integrar.sh faseN/<id>-<nombre>`. Pasa pruebas y pre-commit en la rama, pide `s/n`, avisa si falta publicar una release de datos, fusiona con `--no-ff`, sube y comprueba que main coincide con origin.
- Prueba de referencia (0.5): `pytest tests/test_referencia_pipeline.py -q --referencia` lanza el pipeline real con el lanzador y su candado sobre la muestra sintética de `tests/referencia/muestra`, en una base temporal, y compara con `tests/referencia/esperado.json` (calculado sin el código del pipeline) y con la huella `tests/referencia/huella.json`. Si falta memoria o Java, falla; no se salta. `--referencia-mutaciones` aplica cuatro mutaciones reales a una copia temporal del código y comprueba que se detectan (una ejecución completa cada una). `--huella-nueva <ruta>` escribe la huella fuera del repo en vez de compararla; la del repo nunca se sobrescribe sola. El hook de pre-commit `referencia` la lanza cuando cambian las rutas del pipeline.
- Consultas del cientifico, sin Spark y solo agregadas (0.14): `python scripts/ciencia/consulta.py <capa>/<tabla> [--version V] [--agrupar c…] [--filtro "c >= 5"] [--suma c…]` o `--esquema`. Coge el candado; código 3 si pasa el tope de memoria o de grupos.
- Interfaz, comprobación: `python scripts/comprobar_interfaz.py` (12 recorridos con AppTest).
- Interfaz: `streamlit run src/app/streamlit_app.py`
- Modo autónomo (0.16), lo lanza Santos: `scripts/autonomo.sh --instalar` (una vez, y tras integrar cambios de maquinaria: copia origin/main a `~/.local/lib/pharmasignal`, genera los ajustes de la sesión y el clon `../pharmasignal-autonomo`), `scripts/autonomo.sh` (bucle: una sesión `claude -p "/continuo" --agent supervisor` por tarea, integra con `integrar.sh --auto`, espera al CI y al límite de uso; Ctrl+C para pararlo), `--una`, `--tarea <id>` y `--estado`. Códigos: 0, 1, 2 (sin instalar, sin sandbox o huellas cambiadas), 3 (maquinaria del clon cambiada) y 75 (ya en marcha). `integrar.sh --auto <rama> --desde <clon>` solo corre desde la copia instalada: 0 integrada, 1 precondición, 3 puerta (protegidos, secretos, términos, rutas personales o release ausente; main intacto), 4 CI en rojo revertido (sigue en `<rama>-rN`) y 5 revert fallido. `/continuo` solo tiene sentido dentro de autonomo.sh.
- Docker, solo la interfaz: `docker build -f docker/Dockerfile -t pharmasignal:1.0 .` y `docker run --rm -p 8501:8501 pharmasignal:1.0`. Los datos de demo se descargan de la release `datos-demo-v3` de GitHub, con las tablas selladas y `data/ejecuciones` (0.4); `docker/preparar_demo.sh` regenera ese paquete y comprueba el sello. `datos-demo-v2` (capas sin sello) y `datos-demo` (estructura vieja, imagen de `v1.0-tfb`) no se borran. Cada cambio de datos publica una release con el número siguiente. El `.dockerignore` va en la raíz del repo.
- Otra tarea en paralelo: `git worktree add ../pharmasignal-<id> -b faseN/<id>-<nombre>`, `cd` allí, `source ~/pharmasignal/.venv/bin/activate` y `claude`. El worktree usa el entorno virtual y los datos del principal (`PHARMASIGNAL_BASE`).

## Estructura
- `src/ingesta` (2): `ingesta_faers.py` lee `data/raw/faers_ascii_*/ASCII/{DEMO,DRUG,REAC,OUTC,INDI,THER,RPSR}*.txt` con separador `$` y escribe Delta; `explorar_faers.py`.
- `src/curacion` (12): un `curar_*.py` por tabla, `curar_geografia.py`, `traducir_terminos.py`, `validar_curacion.py` y dos diagnósticos de geografía.
- `src/analisis` (8): `prr_ror.py`, `analisis_geografico.py`, `analisis_temporal.py`, `analisis_explorador.py`, `analisis_explorador_cruces.py`, `familias.py`, `validar_senales.py` y `medir_escalabilidad.py`.
- `src/app` (2): `streamlit_app.py` y `consultas_explorador.py`.
- `src/config.py` y `config.toml` (0.2); `src/lanzador.py` (0.3); `src/sello.py` y `scripts/comparar_tablas.py` (0.4); `scripts/deps/comprobar_bloqueo.py` y `scripts/comprobar_interfaz.py` (0.7); `scripts/git/integrar.sh` y `scripts/ciencia/consulta.py` (0.14); `LICENSE`, `THIRD_PARTY_NOTICES.md` y `scripts/deps/generar_avisos.py`, que regenera los avisos si cambia un bloqueo (0.10); `tests/` con `test_prr_ror.py`, `test_lanzador.py`, `test_capas.py`, `test_dependencias.py`, `test_repo_limpio.py` (0.9), `test_licencia.py` (0.10), `test_criterio.py` (0.8), `test_sello.py` y `test_comparar_tablas.py` (0.4) y las pruebas de los hooks (`test_hooks_commit.py`, `test_hooks_agentes.py`, `test_hooks_sesion.py` y, desde la 0.14, `test_hooks_autonomia.py`), `test_integrar.py` y `test_consulta.py`; `test_referencia.py` (rápida, sin Spark) y `test_referencia_pipeline.py` (de extremo a extremo), con `tests/referencia/` (muestra sintética, `generar_muestra.py`, `calcular_esperado.py`, `calculo_independiente.py`, `esperado.json`, `huella.json` y `LEEME.md`; 0.5).
- `docs/criterio.md` (0.8), `docs/bitacora`, `docs/decisiones`, `docs/ciencia` (dictámenes del cientifico, 0.14) y `docs/img`; `CHANGELOG.md`.
- Autonomía total (0.16): `.claude/hooks/autorizar.py` y `saneado.py`, `.claude/agents/supervisor.md`, `.claude/skills/continuo/`, `scripts/autonomo.sh` y `autonomo.py`, e `integrar.sh --auto`. Pruebas: `test_autorizar.py`, `test_autonomo.py` y `test_integrar.py`. La sala de control de la 0.17 se retiró en la 0.16 (ADR 0081).
- `.claude/agents` (14, 0.14 y 0.16), `.claude/skills/avanza`, `estado`, `tarea` (alias), `cerrar` y `continuo` (0.16), `.claude/hooks` (con `guarda_git.py`, 0.14) y `.claude/settings.json`; `scripts/git` (hooks de pre-commit); `.pre-commit-config.yaml`.

## Datos
- `data/raw/`: 24 carpetas, de `faers_ascii_2020q1` a `faers_ascii_2025q4`. Cada una tiene `ASCII/` con las 7 tablas y una carpeta `Deleted` o `DELETED` con los casos eliminados por la FDA, en cuatro formatos de nombre (se aplican en la 1.0). `integridad_faers.sha256` usa rutas relativas a `data/raw`.
- Desde el 11/03/2026 la FDA publica FAERS como AEMS. Los extractos trimestrales siguen en el mismo ASCII; 2026Q1 y 2026Q2 ya están publicados y se cargan en la 3.1.
- `data/diccionarios/`: `paises.txt` y `terminos_es.txt`.
- Tablas Delta por capas (0.11), 40 en total; cada fase lee la capa anterior y escribe la suya:
  - `data/bronce/` (7, ingesta): `demo`, `drug`, `indi`, `outc`, `reac`, `rpsr`, `ther`.
  - `data/plata/` (9, curación): los 7 `*_curado`, `demo_geo` y `trad_terminos`.
  - `data/oro/` (24, análisis; la temporal `_tmp_expl_cruce` también va aquí): `senales_prr_ror`; `serie_temporal_familias` y `serie_temporal_glp1_farmacos`; 7 tablas `geo_*` (`geo_senales_espana` está retirada del catálogo «Conjuntos listos»); y las 14 `expl_*` del constructor.
- `data/ejecuciones/` (0.4): tabla Delta del lanzador, fuera de las capas, con una fila por tabla escrita en cada ejecución (id, fecha, commit, orden, código de salida, tabla, versión y sello). Segundo anclaje del sello; va en el paquete de la demo.
- Sello (0.4, ADR 0024): cada tabla lleva en el `userMetadata` del commit que escribió sus datos el id de ejecución, el commit, si había cambios sin commitear, la fase, el script, los trimestres y la versión Delta de cada entrada. Se lee sin Spark con `sello.leer()`; la interfaz lo enseña en el pie y en «Procedencia de los datos». `trad_terminos` sigue sin sello hasta que se regenere.
- `outputs/`: logs (`outputs/logs/`, del lanzador), fotos del comparador (`outputs/comparaciones/`) y mediciones. En Git solo están `escalabilidad.json` y `validacion_senales.csv`.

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
