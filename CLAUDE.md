# PharmaSignal — instrucciones para Claude Code

## Qué es
- Detección y triaje de señales de farmacovigilancia sobre FAERS 2020–2025, con PySpark y Delta Lake; la interfaz (Streamlit) lee tablas ya calculadas sin Spark. Nació como el TFB de Santos y evoluciona a producto por fases.
- La hoja de ruta es privada: `$PHARMASIGNAL_PRIVADO/hoja_de_ruta.md`. Si discrepa de este fichero, manda la hoja.
- Lo descriptivo, en `docs/claude/` (se lee cuando hace falta): `proyecto.md`, `equipo.md`, `entorno.md`, `comandos.md` y `estructura.md`; qué regla quedó dónde, en su `README.md`.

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
12. **Esperas (0.20).** Nada de `sleep` a ciegas ni sondeos encadenados. Lo largo (Spark, pytest completo, commit) va en segundo plano y se retoma con su aviso de fin; si hay que esperar en primer plano, una sola orden que termine en cuanto acabe el proceso o aparezca su «rc=», con tope (`timeout`). A un subagente no se le espera: avisa él. Lo impone `.claude/hooks/rendimiento.py`.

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

## Equipo de agentes
Catorce agentes en `.claude/agents/`; quién es cada uno, su modelo y dónde escribe, en `docs/claude/equipo.md`.

Qué agentes entran según el nivel de la tarea. El arquitecto la clasifica al planificarla; en el nivel C, la sesión principal.

| Nivel | Cuándo | Flujo |
| --- | --- | --- |
| **A · Crítica** | Toca el método, las cifras de señales, los datos de entrada, la seguridad o algo cercano a una puerta | arquitecto → cientifico (dictamen previo) → constructores → metodo, calidad y seguridad en paralelo → cientifico (dictamen final) → documentador |
| **B · Normal** | Código o configuración sin tocar el método ni las cifras | arquitecto → constructores → calidad y seguridad en paralelo → documentador |
| **C · Ligera** | Solo documentación, configuración pequeña o menos de 2 h | plan corto de la sesión principal → un constructor o la sesión principal → seguridad → documentador. Sin opus |

- Los permisos los imponen hooks, no solo los prompts: `solo_en.py` limita dónde escribe cada agente y `solo_lectura.py` deja a los revisores un Bash de solo lectura. Solo corren en carpetas de confianza.
- La sesión principal va en sonnet y orquesta. Opus solo en arquitecto, cientifico y metodo (0.20). arquitecto y cientifico van en esfuerzo high; solo si la tarea cambia el método se lanzan con `effort: xhigh`. El estadistico va en sonnet: una fórmula o un estimador nuevo lo fija antes el dictamen del cientifico o lo revisa metodo.
- Nunca dos agentes de opus a la vez.
- Todo encargo lleva `subagent_type`: un agente del equipo, o Explore para las búsquedas en el código (no leyendo ficheros enteros). El supervisor solo puede encargar a agentes del equipo (`Agent(…)` en su `tools`) y `rendimiento.py` deniega el encargo sin especialidad (0.20).
- Dictámenes: dos páginas como mucho más tablas; el previo no repite el plan y el final enlaza el previo (0.20, `cientifico.md`).
- `guarda_git.py` (en `.claude/settings.json`, para la sesión principal y todos los agentes) bloquea el commit en main, el push, el merge en main, rebase, reset --hard, clean, tag, branch -D, cualquier forma de saltarse pre-commit y lanzar `integrar.sh` o `autonomo.sh` (0.16).
- La sesión principal implementa los pasos que el plan no da a un constructor. Los revisores devuelven «hay que arreglar sí o sí» y «opcional/menor»; lo primero se corrige antes de cerrar, con dos vueltas de revisión como mucho.
- El límite de uso del plan es compartido: los revisores solo entran cuando cambia su área y nunca se lanzan agentes «por si acaso».
- `estado.md`, 5 KB como mucho; lo antiguo, en `estado_archivo.md` (0.20).

## Bitácora y trazabilidad
- Una entrada de bitácora por sesión (`docs/bitacora/AAAA-MM-DD_<id>-<tema>.md`, con su `PLANTILLA.md` e índice en su `README.md`), un ADR por decisión con alternativas (`docs/decisiones/NNNN-<titulo>.md`, con su plantilla) y `CHANGELOG.md` en formato Keep a Changelog, con lo nuevo en «Sin publicar».
- La bitácora es pública: sin horas de trabajo de Santos (reales o estimadas), sin datos personales y sin nada del empleador; los tiempos de ejecución, los permisos y las versiones sí caben. Las horas las lleva Santos en su registro privado.
- Una tarea se cierra con un mensaje que empieza por «## Cierre de la tarea <id>», y cualquier otra sesión con `/cerrar` («## Cierre de la sesión»). El hook de cierre comprueba que hay entrada de bitácora de hoy y `guardar_cierre.py` guarda el Cierre tal cual en `$PHARMASIGNAL_PRIVADO/cierres/`.
- Rastro sin IA de cada sesión (`rastro_sesion.py`): si tocó algo fuera de `docs/` sin bitácora, el documentador la escribe desde el rastro (detalle en `docs/claude/estructura.md`).
- Las capturas para «Para contar» van en `docs/img/AAAA-MM-DD_<tema>.png` y las revisa el agente de seguridad antes de versionarlas.

## Lo imprescindible del entorno y el método
- Entorno virtual `~/pharmasignal/.venv` (Python 3.12); pruebas `pytest tests/ -q`, calidad `pre-commit run --all-files`, pipeline solo con `python src/lanzador.py` (`--lista`, `todo`, `--desde`, `--solo`). Detalle en `docs/claude/comandos.md`.
- pyarrow va fijado en 24.0.0: la 25.0.0 provoca SIGSEGV con deltalake 1.6.2.
- Nunca uses `inferSchema=True` al leer el ASCII de FAERS: se lee todo como STRING y se tipa en la curación.
- Método cerrado (P4, no se cambia sin una tarea explícita): criterio, valores y fallos conocidos en `docs/criterio.md`, que `tests/test_criterio.py` compara con `config.toml`. Solo el sospechoso principal; nunca un denominador común entre bases distintas (FAERS, EudraVigilance, VAERS, MAUDE); las tasas por exposición son tasas de notificación, no incidencias. Resto del método, en `docs/claude/proyecto.md`.
