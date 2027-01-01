# Cambios

Formato basado en [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Se publica una versión por fase cerrada.

## [Sin publicar]

### Añadido
- Fase `duplicados` (1.7, ADR 0109): mide candidatos a copia entre remitentes distintos sobre la plata, sin tocar las tablas de señales y con salida en `data/_base_1.7/`. Ejecución `20270101-b60d0158`: 3.226.174 casos evaluables y 579.570 candidatos sobrantes (N1 + N2). Son candidatos, no duplicados; no hay tasa hasta etiquetar.
- Fichas para revisar y validación de etiquetas en `src/analisis/duplicados_revision.py` (1.7). Las 200 etiquetas son de Santos y aún no existen.
- Precisiones A1 a A3 del científico en el dictamen previo de la 1.7 (anexo del 01/01/2027), fijadas antes de la primera ejecución con datos (1.7).
- Medida de la 1.4 sobre datos reales (ejecución `20261229-51e71700`): N 8.730.721 y 859.334 combinaciones sin cambio en las señales PRR (455.796); 380.258 señales según criterio BCPNN, 361.334 de ellas también PRR. Script `scripts/ciencia/medir_1_4.py` (7032b7d) y salida en `outputs/medida_1.4_20261229-51e71700.json` (1.4).
- `scripts/comparar_tablas.py`, modo `cruzar --columnas-nuevas`, para medir H1 con `ic`, `ic025` e `ic_significativo` (002795a, fd14b0d) (1.4).
- Dictamen final del científico de la 1.4, en `docs/ciencia/` (1.4).
- IC y IC025 con BCPNN en `senales_prr_ror` y `senales_principio_activo`, en `desproporcion.py`: columnas `ic`, `ic025` e `ic_significativo` (IC025 > 0), con δ(a) exacta (ADR 0103). No entran en `es_senal`. Medidas sobre datos reales en la ejecución `20261229-51e71700`, sin cambio en las señales PRR (1.4, d915936).
- Decisiones 0107 (la corrección de `d` pasa a la 1.5) y 0108 (`a + b ≥ 200` pasa a la 1.3), del dictamen previo de la 1.4 (1.4).
- `docs/criterio.md`, sección «Señal según criterio BCPNN (1.4)»: dónde se usa, límites del dictamen previo y destino de «Conjuntos listos»; α = ½ y 0,025 en «Otros umbrales» (1.4).
- Dictamen previo del científico de la 1.4 (IC y IC025 con BCPNN), aprobado con condiciones, en `docs/ciencia/` (7c026fa) (1.4).
- Decisión 0103: el IC025 de la 1.4 usa δ(a) exacta en vez de la ecuación 13, que supera la tolerancia (error de 0,0493 log2 frente a 0,005) (1.4).
- Rendimiento del equipo (0.20, ADR 0106): `docs/parches/0.20-rendimiento.patch` con el hook `.claude/hooks/rendimiento.py`, que deniega el `sleep` a ciegas y el encargo sin `subagent_type` (en modo autónomo, solo agentes del equipo); el supervisor, limitado a `Agent(…)` del equipo; estadistico en sonnet; arquitecto y cientifico en esfuerzo high (xhigh si cambia el método); dictámenes de dos páginas como mucho; y `CLAUDE.md` de 31,6 a 13,7 KB, con lo descriptivo en `docs/claude/` y la tabla de dónde quedó cada línea en `docs/claude/README.md`. Lo aplica Santos con `git apply` (0.20).
- Pruebas en paralelo con pytest-xdist 3.9.0 y execnet 2.1.2 en `requirements-dev.txt`: `scripts/git/pruebas.sh` y el CI usan `-n auto --dist loadfile`; sin xdist, en serie y con aviso (0.20).
- `autonomo.py`: `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` en el entorno de la sesión, y `estado.md` con tope (`[autonomia] estado_max_kb = 5`): antes de cada sesión, los resúmenes más antiguos pasan a `estado_archivo.md` (0.20).
- Medición del sesgo de España en FAERS frente a EE. UU. (1.12): `src/analisis/medir_sesgo_pais.py`, sin Spark, con `outputs/sesgo_pais.json` y 50 pruebas en `tests/test_medir_sesgo_pais.py`. La regla preregistrada se confirma y es coherente con la norma de la FDA: 74.803 casos de España y 5.446.043 de EE. UU.; diferencia de 53,42 pp en graves (IC95 53,26 a 53,58) y de 58,76 pp en `EXP`. Una señal no es causalidad y una tasa de notificación no es una incidencia (1.12).
- Aviso sin cifras sobre el sesgo fuera de EE. UU. en la vista geográfica y en el pie del mapa, en español e inglés (1.12, CF2). Prueba: `tests/test_aviso_geografico.py`.
- Dictámenes del científico de la 1.12, previo y final, en `docs/ciencia/` (1.12).
- ADR 0101 (España en FAERS es un subconjunto filtrado; complementa el 0004) y ADR 0102 (`pais_solo_espacios` pasa a la 3.1; actualiza el 0035 sin reescribirlo) (1.12).
- Guarda de consumo de `oro/senales_principio_activo` (1.1, C6): `tests/test_guarda_senales_principio_activo.py` falla si `src/app/` nombra la tabla; `docs/criterio.md` recoge las unidades contaminadas y los límites del diccionario de RxNorm (7792a28) (1.1).
- Cierre de la tarea 1.1 (normalización por principio activo): cobertura PS del 98,93 % y `senales_principio_activo` con 673.229 combinaciones en la versión 4; la interfaz sigue con `senales_prr_ror`. Una señal no es causalidad y una tasa de notificación no es una incidencia (1.1).
- Censo de H2 de la normalización por principio activo (1.1, C5): `medir_normalizacion.py censo`, con unión por (`primaryid`, `drug_seq`) y ordinal dentro de la clave repetida (variante b), revisión de la hoja y cotas por clase de error con `--cotas`; sección `[rxnorm]` con `palabras_sal`, `censo_volumen_min` y `h2_cota_min` (e52e268, fae95b7). Decisión 0099 (ADR de la variante b) (1.1).
- Anexo del científico con la revisión de la hoja del censo y sus veredictos, en `docs/ciencia/` (3d29fd9) (1.1).
- Normalización por principio activo (1.1, sin cerrar): cliente de RxNav con caché y equivalencias versionadas (b4a8efd); columnas `principio_activo`, `pa_origen` y `rxcui_pa` en la curación de medicamentos (146e662); y la tabla `senales_principio_activo` en oro, con la misma función de desproporción que `senales_prr_ror` (`src/analisis/desproporcion.py`, 8645982).
- `autonomo.py`: motivo de salida `sigue` (tarea a medias), que relanza con la misma tarea y para tras `[autonomia] sesiones_sigue_max` sesiones seguidas sin commits nuevos en la rama (2 por defecto); manda la última línea de motivo y el texto de la sesión llega a la terminal sin controles C1 ni bidi (ADR 0097) (0.16).
- `docs/parches/0.16-sigue.patch` (supervisor, `/continuo` y `/avanza`) y `docs/parches/0.16-sigue-config.patch` (`config.toml` y CLAUDE.md), para aplicar a mano (0.16).
- `integrar.sh --auto`: un código por caso (6 push fallido con main intacto, 7 error inesperado y 130/143 señal, con JSON), stderr del push en el log del día y puerta de nivel A: sin medición sobre datos reales ni dictamen final del científico en el Cierre, sale con 3 (ADR 0096) (0.16).
- `autonomo.py`: cada código del integrador se traduce a un solo estado con el motivo real; `ci_rojo` solo con el 5; `--instalar` avisa si la maquinaria de la rama del clon difiere de origin/main y da la orden con `merge=union` (ADR 0096) (0.16).
- `[autonomia].rutas_nivel_a` y `secciones_nivel_a` en `config.toml` (con `[ingesta]`, `[curacion]` y `[controles]` de la 1.0, y `tests/test_referencia` y `src/lanzador.py`); marcas del Cierre en la plantilla de la bitácora (0.16).
- `data/_base_*/` en el `.gitignore` (0.16).
- `autonomo.py`: el main local del clon queda igual a origin/main recién traído antes de cada sesión y en `--instalar`. Una rama nueva que no sale de ese origin/main no se integra (ADR 0096, 0.16).
- `autonomo.py`: al pararlo (Ctrl+C, SIGTERM o SIGHUP) o al terminar la sesión, se termina la sesión `claude -p` con todos sus descendientes y se comprueba que no queda ninguno; `[autonomia] sesion_espera_terminar_s` (ADR 0096, 0.16).
- `docs/parches/0.16-avanza-marcas.patch`: las marcas del Cierre y la rama desde origin/main en `/avanza`, para aplicar a mano (0.16).
- Casos eliminados por la FDA (1.0): tabla de bronce `deleted` con la lista de los 24 trimestres, normalización de ids y `valido` (ADR 0090 y 0091) (1.0).
- Exclusión de los casos eliminados en todas sus versiones y trimestres, antes de deduplicar DEMO y en las tablas hijas curadas (ADR 0088 y 0089) (1.0).
- Controles `deleted_id_invalido` (fallo), `deleted_fichero_por_trimestre` (fallo), `eliminado_reaparecido` y `age_sin_unidad` (solo vigilados) (1.0).
- Sección `[curacion]` en `config.toml` con `horas_por_anio = 8760`, leída como `config.CURACION_HORAS_POR_ANIO` (ADR 0092) (1.0).
- Decisiones 0088 a 0095 de la 1.0 (1.0). El 0095 revisa D1 tras falsarse H7: se mantiene la exclusión total de los reaparecidos (1.0).
- Visor web del modo autónomo: agents-observe (MIT) fijado al commit `b3a7238`, con el parche `docs/visor/agents-observe-b3a7238.patch` (sin autoarranque, sin servidor MCP, sin red, sin callbacks, guarda de `Host` y `Origin`, CSP y XSS corregido), `scripts/visor.sh` (solo en `127.0.0.1:4981`, contenedor de solo lectura y sin DNS, `verificar` del plugin instalado, datos en `$PHARMASIGNAL_PRIVADO/visor`), guía `docs/visor/README.md` y `tests/test_visor.py` (ADR 0086) (0.18).
- `scripts/autonomo.sh --seco`: prueba de arranque del supervisor, sin integrar nada (ADR 0085) (0.16).
- El hook de términos se salta avisando dentro del sandbox, sin lista legible; la revisión la hace `integrar.sh --auto` fuera del sandbox en cada commit de la rama (ADR 0084) (0.16).
- Autonomía total: `.claude/hooks/autorizar.py` y `saneado.py` deciden los permisos por hook; en autónomo, lista blanca (ADR 0074 y 0082) (0.16).
- `scripts/git/integrar.sh --auto`, que corre solo desde una copia instalada de solo lectura, fuera de Claude (ADR 0075) (0.16).
- `scripts/autonomo.sh` y `scripts/autonomo.py`: bucle sin cabeza en un clon aparte, con huellas sha256 de la instalación, tope de sesiones y retrocesos por límite de uso (ADR 0076) (0.16).
- Agente supervisor (`.claude/agents/supervisor.md`) y skill `/continuo` (0.16).
- Sección `[autonomia]` en `config.toml` (0.16).
- Sandbox de bubblewrap con dominios exactos en `.claude/settings.json` (ADR 0077) (0.16).
- Avisos sin servicio de pago: la puerta abierta y el CI en rojo van al final de `estado.md`, a `supervisor.log` y a `estado.json` (ADR 0078) (0.16).
- Consulta del CI por la API pública de GitHub, sin credenciales; revert si sale en rojo; revisión de cada commit antes del push (ADR 0079) (0.16).
- Decisiones 0074 a 0082 (0.16).
- Controles de calidad por trimestre en `src/curacion/controles_trimestre.py`, sin Spark y como primer script de la fase `validacion`: cabeceras, tablas, sumas, líneas, filas, claves, huérfanos, cambios de códigos de país y de `role_cod`, `age_cod` y trimestres sin clasificar (0.6).
- Código de salida 65 del pipeline cuando un control falla; el lanzador deja de ejecutar la fase en ese punto y da una pista (0.6).
- Salida de los controles en `outputs/controles/` con un JSON completo: todas las evaluaciones, versiones Delta antes y después, sha256 del fichero de sumas y contadores por control. Códigos de salida 0, 2, 3, 65 y 75 (0.6).
- Opción `--sin-aceptados` en los controles, para ver los fallos sin aceptar ninguno (0.6).
- Secciones `[controles]` y `[controles.cabeceras]` en `config.toml`, leídas y validadas en `src/config.py`, con los umbrales preregistrados el 06/12 (0.6).
- 28 aceptaciones `[[controles.aceptados]]` en `config.toml`, que cubren 76 fallos de la primera ejecución real: 46 de cambio de codificación del EEE a `EU`, 3 de fin de un episodio de codificación de un remitente, 3 de volumen real y 24 de `HR` en `age_cod` (0.6).
- Pruebas de los controles en `tests/test_controles_config.py`, `tests/test_controles_trimestre.py` y `tests/test_controles_lanzador.py` (0.6).
- Sección «Controles por trimestre» en `docs/criterio.md`, con el catálogo, las definiciones, las aceptaciones y los límites (0.6).
- Dictamen previo, hallazgos de la primera ejecución real y dictamen final de la 0.6 en `docs/ciencia/` (0.6).
- Decisiones 0043 a 0055: aceptaciones, lugar de los controles, capa y sin Spark, regla relativa, severidad, salida y código 65, preregistro, cabecera de ASC_NTS, `age_cod` solo vigilado, referencia, rutas de las sumas, nombre del JSON y textos del EEE (0.6).
- Umbrales y rutas en config.toml (0.2).
- Bitácora, decisiones (ADR) y trazabilidad de commits (0.12).
- Hooks de pre-commit: gitleaks, bandit, pip-audit, términos prohibidos, pruebas y prefijo de tarea; dependencias de desarrollo en requirements-dev.txt (0.12).
- Hooks de Claude Code: contexto al iniciar sesión y bitácora obligatoria al cerrar una tarea (0.12).
- Equipo de agentes de Claude Code: arquitecto, metodo, calidad, seguridad y documentador, con guardas de escritura y de Bash de solo lectura y la skill /tarea (0.13).
- Lanzador del pipeline `src/lanzador.py` con los modos `todo`, `--desde`, `--solo`, `--lista` y `--confirmar`; candado `flock` global, logs por fase en `outputs/logs/` y comprobaciones previas (0.3).
- Sección `[lanzador]` y fases en `config.toml`, leídas desde `src/config.py` (0.3).
- Tres capas de tablas en `data/`: bronce (7 tablas), plata (9) y oro (24), con rutas en `config.toml` y `src/config.py` (0.11).
- `src/migrar_capas.py`: traslado de un solo uso de las tablas de `data/curated` a las capas, con `--confirmar` y `--revertir`; mueve con `os.rename` y nunca pisa ni borra (0.11).
- Paquete de demo `datos-demo-v2`, con solo la versión vigente de cada tabla Delta, y `docker/preparar_demo.sh` con comprobación final (0.11).
- Hook `check-added-large-files` de pre-commit, con límite de 1 MB para ficheros nuevos (0.11).
- Pruebas de capas, traslado y paquete de demo en `tests/test_capas.py` (0.11).
- Rastro automático de cada sesión, sin IA: `.claude/hooks/rastro_sesion.py` guarda el estado al empezar y escribe el rastro al salir en la carpeta privada. Avisa si una sesión tocó algo fuera de `docs/` sin entrada de bitácora (0.13).
- Skill `/cerrar` para cualquier sesión, y hook `.claude/hooks/guardar_cierre.py` que guarda el Cierre de la tarea o de la sesión en la carpeta privada (0.13).
- Pruebas de rastro, cierre y casos límite en `tests/test_hooks_sesion.py` y `tests/test_hooks_sesion_limites.py` (0.13).
- `scripts/git/pruebas.sh` pone el `.venv` en el PATH antes de lanzar pytest, para que los scripts que lanzan pruebas usen su Python (0.13).
- Decisiones 0016 (rastro con git), 0017 (horas en CSV privado) y 0018 (Cierre por hook Stop) (0.13).
- `requirements-interfaz.txt` (39 paquetes, bloqueo de la imagen Docker) y `requirements-traduccion.txt` (89 paquetes, para un venv aparte `.venv-traduccion`) (0.7).
- `scripts/deps/comprobar_bloqueo.py`, que compara lo instalado con un bloqueo, y `scripts/deps/argos_modelos.sha256` con el sha256 de los modelos de stanza de argos (0.7).
- `scripts/comprobar_interfaz.py`: 12 recorridos AppTest de la interfaz (0.7).
- Pruebas de dependencias en `tests/test_dependencias.py` (0.7).
- Trabajos «pruebas» e «imagen» en `.github/workflows/pruebas.yml`: venv limpio, comparador, `pip-audit` de los tres bloqueos, pytest, `docker build` y AppTest dentro de la imagen (0.7).
- Hooks de pre-commit: `pip-audit` por cada bloque de dependencias (0.7).
- Decisiones 0019 (bloqueo completo y comparador) y 0020 (argostranslate en venv aparte y excepción de stanza) (0.7).
- `tests/test_repo_limpio.py`: comprueba que el `.gitignore` no repite líneas, que no hay `.pyc`, `__pycache__` ni `.venv` versionados, y que no hay rutas personales en lo versionado (0.9).
- Pruebas `TABLAS_ORO` y `test_nadie_usa_la_carpeta_vieja` en `tests/test_capas.py`, que sustituyen a las de `migrar_capas` (0.9).
- Decisión 0021 (historial sin `.venv`: reescribir con filter-repo; ejecutada el 03/11/2026) (0.9).
- Licencia AGPL-3.0-only con el fichero `LICENSE` (texto oficial sin cambios) y sección corta en el README (0.10).
- Decisión 0022 (licencia AGPL-3.0-only para el código, y paquetes CUDA de NVIDIA fuera de la licencia) (0.10).
- `THIRD_PARTY_NOTICES.md` con las licencias de los paquetes de los bloqueos, y `scripts/deps/generar_avisos.py` que lo genera sin instalar nada (0.10).
- Enlaces al código y a la licencia en el pie de la barra lateral de la interfaz, en español e inglés (0.10).
- Sección `[proyecto]` en `config.toml` con las dos URL (0.10).
- `LICENSE` y `THIRD_PARTY_NOTICES.md` en la imagen Docker (0.10).
- Pruebas de licencia y avisos en `tests/test_licencia.py` (0.10).
- `docs/criterio.md`: documento único del criterio que afecta a las cifras, con la tabla de valores, los datos, las fórmulas, los nombres de la interfaz y los fallos conocidos (0.8).
- `tests/test_criterio.py`: 16 pruebas que comparan la tabla de valores de `docs/criterio.md` con `config.toml` (0.8).
- Decisión 0023 (criterio en un único documento, con prueba contra `config.toml`) (0.8).
- Sello de ejecución en el `userMetadata` de cada commit de Delta, con el JSON de versión, ejecución, origen, commit, fase, trimestres y versiones de entrada (0.4).
- Tabla `data/ejecuciones`, con tabla y versión escritas por cada ejecución, también si falla o se interrumpe (0.4).
- Procedencia de cada tabla en la interfaz, con «sin sello» cuando falta (0.4).
- `scripts/comparar_tablas.py`: compara tablas por lotes, sin Spark, con las comprobaciones «empates», «acotar», «agregada» y «senales» (0.4).
- Paquete de demo `datos-demo-v3` (0.4).
- Decisión 0024 (sello en el `userMetadata` del commit de Delta, con tabla de ejecuciones) (0.4).
- Equipo de 13 agentes en `.claude/agents/` (cientifico, estadistico, ingeniero-datos, fuentes, interfaz, devops, investigador y jefe-proyecto son nuevos), con modelo, esfuerzo y permisos propios (0.14).
- Skills `/avanza`, que lleva una tarea entera salvo en las puertas duras, y `/estado`, con informe de 15 líneas. `/tarea` queda como alias de `/avanza` (0.14).
- `.claude/hooks/guarda_git.py`: guarda de Bash para la sesión principal y los agentes. Bloquea commit en main o master, push, merge en main, rebase, `reset --hard`, tags, `--no-verify` y `git -c`; pregunta ante el resto de órdenes que cambian el repositorio (0.14).
- `scripts/git/integrar.sh`: fusiona una rama en main con pruebas, pre-commit, resumen, aviso de release de datos pendiente y comparación con `origin/main` (0.14).
- `scripts/ciencia/consulta.py`: consultas agregadas de solo lectura sobre tablas Delta, por lotes, con tope de memoria y de grupos, y sección `[ciencia]` en `config.toml` y `src/config.py` (0.14).
- Pruebas de la guarda, la integración y la consulta en `tests/test_hooks_autonomia.py` (89 casos), `tests/test_integrar.py` y `tests/test_consulta.py` (0.14).
- Decisión 0025 (equipo autónomo con puertas duras y guardas de git en el sistema) (0.14).
- Prueba de referencia (0.5): muestra sintética en `tests/referencia/` con dos trimestres y 1.030 reportes con pares, especificación de plata, esperado calculado a mano y cálculo independiente en pandas. Las cabeceras son de FAERS; el contenido, inventado (0.5).
- Prueba de extremo a extremo con el pipeline real sobre la muestra, con `--referencia`, huella de tablas con `--huella-nueva`, y cuatro mutaciones reales sobre una copia con `--referencia-mutaciones` (0.5).
- Hook de pre-commit `referencia` y sus pruebas en `tests/test_hooks_commit.py` (0.5).
- Sección `[referencia]` en `config.toml` y `src/config.py`, con la muestra, la memoria mínima, `rtol` y los scripts que quedan fuera (0.5).
- Sección «Prueba de referencia» en `docs/criterio.md`: alcance, lo que no cubre, datos sintéticos y la normalización que fija la prueba (0.5).
- Decisiones 0026 a 0042 de la 0.5: muestra sintética, dos pruebas con hook, alcance, esperado a mano y huella, preregistro, umbrales, recálculo a ciegas, mutaciones en copia, fallos fijados, determinismo, P5, `rtol`, fallo sin Java o memoria, precondición de rama y rutas exactas (0.5).

### Cambiado
- `docs/criterio.md` (1.4): cifras BCPNN de `senales_prr_ror` v10 (ejecución `20261229-51e71700`), «Señal global» (455.796 PRR, 454.045 confirmadas, 1.751 y 26.395), N de la tabla 2x2 (8.730.721), «Multiplicidad» (859.334 combinaciones) y la fila «Umbral duro frágil» con la banda medida.
- `docs/claude/comandos.md` (1.4): `cruzar --columnas-nuevas` y `scripts/ciencia/medir_1_4.py`.
- `docs/criterio.md`, «España y geografía»: la viñeta «Límite de la fuente» pasa al resultado de la 1.12, con cifras y versiones. Se añaden las viñetas del indicador de graves y de R11 (1.12).
- `docs/criterio.md`, «Fallos conocidos»: casos que salen medidos (133.312 casos; 16 de los 40 países con ≥ 5.000 casos superan el 2 %), `COUNTRY NOT SPECIFIED` medido en plata y `pais_solo_espacios` a la 3.1 (1.12). «Columnas sin vigilar» y «Sin validar» se actualizan (1.12).
- Pie del mapa «Gravedad de lo que se notifica» y eje de la gráfica del peso de España, con su nota (1.12, CF2).
- `docs/criterio.md`: fallo conocido de la unidad `carbidopa / levodopa` (foscarbidopa y foslevodopa, 11,20 % de sus filas PS en la versión 4; destino 1.2 y guarda C6) (1.1).
- `curar_drug.py`: reglas R2, R5 y R6 cambiadas según la decisión D7 de la 1.1, con la huella de la prueba de referencia regenerada (146e662) (1.1).
- Oro pasa de 24 a 25 tablas, con `senales_principio_activo` escrita por `prr_ror.py` (8645982) (1.1).
- `docs/criterio.md`: la causa de las eliminaciones se cuenta como la cuenta la FAQ 44 de la FDA, no como hecho; la fila de reaparecidos remite al ADR 0095 con la medición (13 de 859.315 combinaciones cambian con la semántica B); fallo conocido nuevo: el umbral duro de `es_senal` es frágil (152 señales con `a` ≥ 20 a menos de un 0,61 % de PRR = 2) (1.0).
- La deduplicación de DEMO desempata de forma total: `caseversion`, `trimestre`, `primaryid` y hash `sha2` de la fila, todo descendente (ADR 0094) (1.0).
- `docs/criterio.md`: edad en `HR`, fallos conocidos de la 1.0 y deuda de los divisores 365, 52 y 12 (1.0).
- Spark escribe su temporal y su caché de Ivy en `[lanzador] temporal` e `ivy` (`~/.cache/pharmasignal/`), no en `/tmp` ni en `~/.ivy2.5.2`, para funcionar dentro del sandbox; el control de espacio del lanzador mide esa temporal (ADR 0083) (0.16).
- CI: `actions/checkout@v7`, `actions/setup-python@v7` y `actions/setup-java@v6` (0.16).
- CLAUDE.md: Parte D con las puertas P1 a P6; la antigua P7 pasa a decisión del equipo, salvo que afloje una puerta, y entonces es P4 (0.16).
- CLAUDE.md, regla 7: la lista de fuentes amplía `pypi.org`, `files.pythonhosted.org`, `repo1.maven.org` y los dominios de consulta (ADR 0077) (0.16).
- `docs/criterio.md`: en «España y geografía», desde 2025Q3 el cambio de codificación afecta a todo el EEE (los 27 de la UE, NO e IS), no solo a España. La fila de `ultimo_trimestre_es` delimita qué trimestres deben estar clasificados. «Trimestres futuros» queda cubierto por el control, `age_cod` pasa a vigilado con su corrección en la 1.0, y hay una fila nueva por A2 con destino 1.12 (0.6).
- Comentarios de `config.toml`, `src/curacion/curar_geografia.py`, `src/analisis/analisis_geografico.py` y `src/app/streamlit_app.py`: el cambio de codificación es del EEE, no de España ni de «los estados miembros de la UE». Solo cambia el texto; ninguna cifra cambia (0.6).
- La fase `validacion` del lanzador ejecuta primero los controles por trimestre (0.6).
- CLAUDE.md: secciones Configuración, Comandos y Estructura, con `tests/referencia/`, las opciones de la prueba de referencia y `huella.json` (0.5).
- `docs/criterio.md`: en «Fallos conocidos», las medidas de `pais_solo_espacios` y `age_cod_sin_normalizar` sustituyen a «sin medir» (0.5).
- Los scripts que escriben tablas exigen el lanzador. Los que se lanzan fuera salen con código 2 (0.4).
- Las lecturas de tablas Delta fijan la versión con `versionAsOf` (0.4).
- La imagen Docker descarga `datos-demo-v3` (0.4).
- `scripts/comprobar_interfaz.py` exige el aviso de causalidad y la procedencia de las tablas (0.4).
- Los comandos del pipeline se lanzan con el lanzador, según CLAUDE.md (0.3).
- Las pruebas locales se lanzan con `pytest tests/ -q`. El CI sigue con `-v` (0.13).
- `exigir_bitacora.py` reconoce el cierre de sesión solo si el mensaje empieza por la marca (0.13).
- `bandit` revisa también `.claude/hooks/`, y el hook de pruebas de pre-commit salta con cualquier cambio en `.claude/` (0.13).
- La regla de horas separa las horas de trabajo, que no se escriben, de los tiempos de ejecución, los permisos y las versiones, que sí (0.13).
- Cada fase del lanzador escribe en su capa: ingesta de raw a bronce, curación de bronce a plata, análisis de plata a oro y control de oro a `outputs/` (0.11).
- La interfaz lee las tablas de oro, y `trad_terminos` de plata (0.11).
- La imagen Docker descarga `datos-demo-v2`. `datos-demo` se mantiene para la imagen `v1.0-tfb` (0.11).
- `.gitignore` y `.dockerignore` ignoran `data/bronce`, `data/plata` y `data/oro` (0.11).
- `requirements.txt` es un bloqueo completo de 44 paquetes, con las transitivas de deltalake. Se quitan 9 paquetes sin uso y 8 huérfanos (0.7).
- Streamlit 1.59.1 → 1.66.1, que acepta pillow 13 (0.7).
- La imagen Docker instala desde `requirements-interfaz.txt` y no con pines en el Dockerfile (0.7).
- pytest fijado a 9.1.1 en `requirements-dev.txt` (0.7).
- argostranslate sale del `.venv` principal. `traducir_terminos.py` sigue fuera del lanzador y se ejecuta a mano con su venv (0.7).
- El [ADR 0010](docs/decisiones/0010-traducir-fuera-del-lanzador.md) queda sustituido por el 0020 (0.7).
- CLAUDE.md actualizado tras el visto bueno de Santos (0.9).
- Historial de Git reescrito sin `.venv` (0.9, ADR 0021): cambian todos los hashes de commit; las etiquetas conservan nombre y árbol.
- `tests/test_repo_limpio.py` ampliada: las líneas repetidas cuentan igual con y sin barra final, y el patrón de ruta personal ya no cuenta la carpeta del ejecutor de GitHub Actions. Son 7 casos parametrizados (0.9).
- Los umbrales de `es_senal_es` en `src/analisis/analisis_geografico.py` se leen de `config.toml`, en vez de estar escritos a mano. Los valores no cambian (0.8).
- Nombres en la interfaz, en español e inglés: «Señales según criterio PRR» / «PRR-criterion signals» para `es_senal`, y «Señales con respaldo» / «Supported signals» para `es_senal` con al menos 20 casos. «Señales confirmadas» queda solo para PRR y ROR a la vez (0.8).
- README: enlace al criterio, nota de que el manual en PDF describe `v1.0-tfb`, y versiones y comandos actuales (Streamlit 1.66.1, pipeline con el lanzador y `pytest tests/ -q`) (0.8).
- CLAUDE.md (sección Método) y `.claude/agents/metodo.md` dicen lo que hace el código y enlazan a `docs/criterio.md` (0.8).
- CLAUDE.md: reglas 2, 3, 5 y 11 nuevas, sección «Autonomía y puertas duras» (P1 a P7), tabla de niveles A, B y C, y comandos `/avanza`, `/estado`, `integrar.sh` y `consulta.py` (0.14).
- `/cerrar` ajustada a la regla nueva de commits de rama (0.14).
- `integrar.sh` pasa las pruebas con `scripts/git/pruebas.sh` y pre-commit con el entorno virtual del proyecto exportado, aunque no esté activado (0.14).
- CLAUDE.md, regla 10: se pide confirmación para instalar paquetes nuevos o borrar ficheros; `.claude/` y las reglas son la puerta P7, y CI y Docker los lleva devops (0.14).
- `.claude/settings.json`: permisos para `git commit`, `git add`, creación de ramas y el lanzador; denegados `git push`, `git merge`, `git tag` y `gh release`; sin `Co-Authored-By` en commits y PR (0.14).
- `solo_en.py` con las opciones `--excepto` y `--privado`; `solo_lectura.py` deja lanzar `consulta.py` (0.14).

### Eliminado
- Sala de control (0.17): se retira por no aportar lo suficiente para su coste (ADR 0081).
- `src/migrar_capas.py`, el traslado de un solo uso de la 0.11 (0.9).
- La clave `curated` de `[rutas]` en `config.toml`, `RUTAS_CURATED` en `src/config.py` y la carpeta `data/curated/` (0.9).

### Corregido
- `scripts/comparar_tablas.py`, `cruzar --columnas-nuevas`: compara los tipos de Arrow y no los de pandas (f81bc0c) (1.4).
- La edad en horas (`HR`) se convierte a años. Antes quedaba nula: 208 casos medidos el 05/12 (ADR 0092) (1.0).
- Empates de `caseversion` entre trimestres: el desempate ya no depende del orden de lectura (144 casos medidos en raw) (1.0).
- Atascos del modo autónomo: con `motivo=atasco`, `scripts/autonomo.py` para con estado «parado», aviso y código 1, en vez de relanzar la sesión hasta el tope diario (7 sesiones seguidas: gitleaks, en `~/.local/bin`, no estaba en el PATH de las sesiones, y la caché de pre-commit estaba vacía). Las sesiones llevan en el PATH la copia instalada de gitleaks y no se lanzan si no lo encuentran. `scripts/autonomo.sh --instalar` puebla la caché de pre-commit con `install-hooks` y la configuración de `origin/main`, y se niega si el clon tiene cambios sin commit; el bucle no lanza ninguna sesión si a la caché le falta algún repo (ADR 0087) (0.16).
- `generar_ajustes` cambia el intérprete solo en los comandos de los hooks; antes también habría reescrito una regla de `permissions` con `python3` (0.16).
- Las guardas de la copia instalada corren todas con `/usr/bin/python3 -I`; `guarda_git.py` iba sin `-I` y leía el `site-packages` del usuario (0.16).
- `.claude/agents/arquitecto.md` hablaba de las puertas «P1 a P7»; la P7 ya no existe (0.16).
- El modo autónomo no arrancaba («--agent 'supervisor' not found»): la sesión se lanzaba con `--setting-sources user`, que no carga `.claude/agents`, las skills ni CLAUDE.md del proyecto. Ahora usa `user,project`, y `ajustes.json` solo añade las guardas, para no duplicar hooks; el `.claude` del clon no puede tener ficheros que git no vea (ADR 0085) (0.16).
- Si `claude` sale con un código distinto de 0, `autonomo.py` para en voz alta: estado «parado» con el motivo saneado y en una línea, aviso en la terminal y código 1, sin quedarse en «trabajando» (0.16).
- CI: las pruebas del modo `--auto` de `tests/test_integrar.py` ya no exigen gitleaks instalado; solo la detección real de secretos se salta, con su motivo, si falta (ADR 0083) (0.16).
- Contadores de los controles: en cada control, evaluados = pasan + bajo el suelo + hallazgos. `suma_sin_fichero` daba 433 evaluados y 0 pasan; se corrigió con una prueba de la igualdad (0.6).
- `.gitignore` sin las líneas repetidas `.venv/`, `__pycache__/` y `*.pyc` (0.9).
- Comentarios que describían mal el código, solo texto y sin cambio de comportamiento: empate en la deduplicación de `curar_demo.py`, roles del sospechoso en `curar_drug.py`, N de España y d en `analisis_geografico.py`, d en `prr_ror.py` y `tests/test_prr_ror.py`, y secciones `[senal]`, `[interfaz]` y `[listados]` y `min_casos_global` en `config.toml` (0.8).

### Seguridad
- `guarda_git.py` bloquea los comandos `scripts/git/integrar.sh` y `scripts/autonomo.sh` (0.16).
- `autorizar.py` (ADR 0082): en interactivo, el hook no decide las reglas, la maquinaria ni lo que esté fuera del repo; deniega credenciales, `/proc` y `dangerouslyDisableSandbox`; deniega escribir en `data/`, también con `cp`, redirección, `tee`, `dd` y `sed -i` (0.16).
- Un fallo de `autorizar.py` por un módulo retirado bloqueó todas las herramientas. Se sustituye por `saneado.py`, y una prueba exige que `autorizar.py` no dependa de módulos retirables (0.16).
- Los nombres de los JSON de los controles no llevan la hora del día: `controles_manual-AAAAMMDD-NN.json`, o con el id del lanzador (0.6).
- La prueba de referencia y sus mutaciones escriben solo en carpetas temporales y comprueban que la base real no cambia (0.5).
- Validación estricta del sello antes de mostrarlo: `fullmatch`, sin rutas absolutas ni «..», porque el sello viaja en el paquete público (0.4).
- anyio 4.14.2, GitPython 3.1.60 y urllib3 2.8.0, que corrigen 10 vulnerabilidades conocidas (0.12).
- Candado del lanzador con `O_NOFOLLOW` y comprobación de dueño, tipo y permisos de fichero y carpeta; si falla, código 2 (0.3).
- Logs del lanzador con permisos 0600 (0.3).
- El paquete de demo no lleva rutas personales ni nombres de usuario en el registro Delta, y todos sus ficheros pertenecen a 0:0 (0.11).
- El CSV de horas de sesión está en la carpeta privada, con permisos 0600 y solo se añaden líneas. Read y Edit están denegados a Claude, y los agentes revisores no pueden leerlo (0.13).
- Certifi 2026.10.18 (PYSEC-2026-4320), pillow 13.0.0 (39 vulnerabilidades) y GitPython 3.2.1 (6, que después sale del bloqueo). `pip-audit` de `requirements.txt` pasa de 47 vulnerabilidades a 0 (0.7).
- filelock 4.2.1 (12 vulnerabilidades) y setuptools 84.1.0 (1) en el bloque de traducción (0.7).
- Excepción aceptada en `pip-audit`: stanza 1.10.1 (PYSEC-2026-3075), solo en el bloque de traducción, por el [ADR 0020](docs/decisiones/0020-argostranslate-venv-aparte.md) (0.7).
- El CI tiene `permissions: contents: read` (0.7).
- `guarda_git.py` bloquea el commit cuando no sabe la rama, y las abreviaturas de `--no-verify` ya no saltan la guarda (0.14).
- `git add -f`, comillas invertidas y `export SKIP=` pasan a preguntar o bloquear, según el caso; `SKIP=` solo cuenta fuera de los here-docs (0.14).
- `.claude/settings.json` deniega Edit y Write de la lista de términos prohibidos y de los ficheros de horas, también en la sesión principal (0.14).

### Sala de control (0.17)

#### Añadido
- Sala de control: web privada para ver qué agente trabaja, en qué, cómo va la tarea, los recursos y las puertas abiertas (0.17).
- Hook asíncrono `.claude/hooks/sala_evento.py`, que guarda una línea saneada por evento en la carpeta privada (0.17).
- `herramientas/sala/preparar_terminos.py`: huellas con sal de la lista privada de términos (0.17).
- `herramientas/sala/lectores.py`: lecturas sin efectos de eventos, agentes, recursos, candado, git, bitácora y estado (0.17).
- `herramientas/sala/servidor.py` y `ordenes.py`: servidor con la biblioteca estándar, SSE y cola de órdenes v1 con `estado`, `pausar` y `anular_pausa` (0.17).
- `herramientas/sala/arrancar.sh`, `parar.sh` y `medir.py`: arranque con límites de systemd de usuario o modo de respaldo, parada y medida de CPU y memoria (0.17).
- Web de la sala en `herramientas/sala/web/`, sin framework y sin CDN (0.17).
- Sección `[sala]` en `config.toml` y constantes `SALA_*` en `src/config.py` (0.17).
- Decisiones 0060 a 0073 (0.17).

#### Cambiado
- `.claude/settings.json`: bloques de hooks para todos los eventos de Claude Code, asíncronos (0.17).
- Guardas de escritura: la interfaz escribe en `herramientas/sala/web/` y devops en el resto de `herramientas/sala/` (0.17).
- Pre-commit: bandit y las pruebas cubren `herramientas/` (0.17).
- CLAUDE.md: en «Método», desde 2025Q3 FAERS pasa a `EU` el país de todo el EEE, España incluida (corrección de un hecho, sin cambio de cifras ni de método); en «Seguridad», la lista privada la lee también `herramientas/sala/preparar_terminos.py`, que solo escribe huellas con sal (puerta P7, opción A, aceptada por Santos) (0.17).

#### Seguridad
- Servidor solo en `127.0.0.1`, con `Host` en lista blanca, `Origin` obligatorio en los POST, cuerpos de 4 KB como mucho y CSP estricta (0.17).
- Cookie `HttpOnly; Secure; SameSite=Strict` derivada de la clave con HMAC; 5 intentos fallidos por minuto; 32 conexiones a la vez y 10 s por petición (0.17).
- Clave en la carpeta privada, con permisos 0600 y rotable con `--clave-nueva`; la sala no la abre y Claude Code la tiene denegada (0.17).
- El hook sanea secretos, valores de variables, correos y rutas personales, y descarta las líneas con un término de la lista privada. Guarda 160 caracteres saneados de cada prompt y de cada orden Bash, durante 30 días (0.17).
- La sala no coge el candado del lanzador, no ejecuta `git status` y no abre la lista privada, las huellas, la clave ni los ficheros de horas (0.17).
- Correcciones de la revisión intermedia de seguridad: saneado sin cortes y con más credenciales, término en el corte, clave vedada a los revisores, tope de conexiones, progreso malformado y capturas (0.17).

## [1.0-tfb] - 2026-10-16
- Versión defendida del TFB (etiqueta v1.0-tfb).
