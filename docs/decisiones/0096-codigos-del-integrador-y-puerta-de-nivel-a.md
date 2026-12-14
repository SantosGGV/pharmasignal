# 0096 · Un código por caso en `integrar.sh --auto` y puerta de nivel A con marcas estructuradas

- Fecha: 2026-12-13 · Tarea: 0.16 (0.16-codigos) · Estado: aceptada (decidida por el equipo) · Agente: sesión principal; revisión de seguridad
- Numeración: escrito como 0095 el 13/12 y renumerado a 0096 el 14/12, porque la 1.0 integró antes en main su propio 0095 (`0095-exclusion-total-tras-h7.md`). Los ADR de la 1.0 son 0088–0095.

## Contexto
El 12/12 el modo autónomo dejó `estado.json` en «ci_rojo: CI en rojo y el revert falló», y `supervisor.log` decía «CI en rojo sin poder revertir (código 1) | 97a3c1a789c8». Pero no hubo push ni CI: main estaba limpio y el commit 97a3c1a ya no existía.

Qué dice la evidencia:
- La rama era `fase1/1.0-casos-eliminados-r2`. Lo dicen el aviso de `estado.md` y el reflog del clon, con el último commit de esa rama el 12/12 a las 15:22.
- El JSON del integrador traía `sha`. `integrar.sh --auto` solo lo rellena después de crear la fusión en su clon temporal, así que pasaron todas las comprobaciones y las puertas: Cierre, protegidos, gitleaks, términos, rutas personales, historial y release.
- Después de crear la fusión, solo dos salidas daban código 1 con `sha`: «el push a main ha fallado» y «origin main no coincide con la fusión». Como main no tiene la fusión, lo que falló fue el push. El commit desapareció con el clon temporal (`trap rm -rf`).
- La causa del push no se sabe. `integrar.sh` mandaba el stderr de `git push` a `/dev/null`, y `autonomo.py` descartaba la salida del integrador y no anotaba su `motivo`. Los logs de `$PHARMASIGNAL_PRIVADO/autonomo/` no se pudieron leer desde Claude Code: los bloquea una regla `deny`.
- `autonomo.py` trataba cualquier código distinto de 0, 3 y 4 como «CI en rojo y revert fallido». Con `set -e`, además, cualquier orden que fallara sin estar prevista salía con su propio código, a menudo 1, y sin JSON.
- La 1.0 es de nivel A y llegó hasta el push sin la medición sobre datos reales ni el dictamen final del científico. Ninguna comprobación miraba el nivel.

## Opciones
Códigos:
- (a) Un código por caso, con traducción explícita en `autonomo.py`: 0 integrada, 1 comprobación previa, 3 puerta, 4 CI rojo revertido, 5 CI rojo con revert fallido, 6 push fallido con main intacto y 7 error inesperado. El 7 lo pone un `trap EXIT` cuando no se llamó a `sale`, y también cuando origin/main no coincide tras el push. **Elegida.**
- Meter el push fallido en el 1. Descartada: es justo el caso del incidente, y «main intacto tras intentar subir» no es lo mismo que una comprobación previa.
- Leer solo el campo `resultado` del JSON. Descartada: si el script muere sin JSON no queda nada, y el código de salida siempre existe.

Cómo se detecta el nivel A:
- Columna de la hoja de ruta. Descartada: la hoja no tiene nivel y la sesión autónoma puede escribir en ella.
- Solo una marca en el Cierre. Descartada: la escribe la propia sesión y podría bajar el nivel.
- (b) Unión de criterios, sin forma de bajar el nivel. **Elegida.** Una tarea es de nivel A si se cumple cualquiera de estas condiciones:
  - el diff toca `[autonomia].rutas_nivel_a`;
  - cambia una sección de `[autonomia].secciones_nivel_a`;
  - el Cierre dice `- Nivel: A`;
  - el Cierre no trae la marca `- Nivel:`, con lo que el fallo queda cerrado.

  Las listas se leen de la copia instalada. Cambiar `[autonomia]` ya es puerta.

Qué se exige a una tarea de nivel A:
- (c) Dos marcas dentro de la sección «## Cierre de la tarea <id>». **Elegida.**
  - `- Medición sobre datos reales:` con un id de ejecución del lanzador (`AAAAMMDD-xxxxxxxx`) y sin «sin medir» ni «pendiente».
  - `- Dictamen final del científico: docs/ciencia/<fichero>.md`. El fichero tiene que estar en la fusión, su título tiene que empezar por «# Dictamen final» con el id de la tarea y su primer veredicto no puede ser desfavorable, porque es el veto del científico.

  Si falta algo, sale con 3 y la integra Santos.
- Comprobar el id contra `data/ejecuciones`. Descartada por ahora: el integrador corre con `python3 -I`, solo con la biblioteca estándar y sin Delta.

Aviso de maquinaria:
- (d) `--instalar` avisa, sin cambiar nada, si la rama de tarea del clon difiere de origin/main en ficheros protegidos o de maquinaria. Da la orden exacta para traer main, con `merge=union` en `.git/info/attributes` para `CHANGELOG.md` y `docs/bitacora/README.md`. **Elegida.**
- Fusionar automáticamente. Descartada: `--instalar` se niega a tocar trabajo del clon.

## Decisión
(a), (b), (c) y (d). Además, `autonomo.py` guarda la salida completa del integrador en el log privado del día, y `integrar.sh` manda a stderr las últimas líneas del error de `git push`. Así, la próxima vez habrá evidencia.

## Consecuencias
- Si un push falla, el estado queda en «parado» y no en «ci_rojo». `ci_rojo` solo se pone con el código 5.
- Hasta que `/avanza` y el supervisor escriban la marca `- Nivel:`, ninguna tarea se integra sola: todas salen con 3 y las integra Santos. La plantilla de la bitácora ya trae las marcas. Falta añadirlas al paso 9 de `.claude/skills/avanza/SKILL.md`, que está fuera de lo que la sesión puede escribir.
- La 1.0 no se integrará sola: toca `src/curacion/`. La integra Santos.
- La medición se comprueba por su forma (un id de ejecución) y no por su existencia en `data/ejecuciones`.
- La puerta evita olvidos, no falsificaciones. La medición se comprueba solo por su forma, y una sesión podría escribir un dictamen falso en `docs/ciencia/`. Lo que sí impide es bajar el nivel, colar un dictamen de otra ronda y dar por bueno un veredicto que no sea favorable.

## Revisión de seguridad
Arreglado antes del commit:
- La orden del aviso de `--instalar` es una sola cadena de `&&`, con el clon entre comillas (`shlex.quote`). Si falla el `cd` o el `fetch`, no se escribe ni se fusiona nada.
- El dictamen tiene que añadirlo o cambiarlo la propia rama (estado A o M en el diff). Uno que ya estuviera en main no vale.
- La marca `- Nivel:` solo se acepta con una letra exacta (A, B o C). «Crítica» u otro texto cuenta como sin marca, es decir A.
- El veredicto va en lista blanca: hace falta «favorable» y no puede decir «desfavorable», «no favorable», «veto», «rechaz…» ni «pendiente». «Favorable con condiciones» sigue valiendo.
- `src/config.py`, `src/sello.py`, `tests/test_criterio.py` y `tests/test_prr_ror.py` entran en `rutas_nivel_a`.
- `AUTO_FIN=1` se pone al principio de `sale`.
- `sin_control` quita también los controles C1 y los bidi.
- La salida del integrador se lee con `errors="replace"`.
- El diff del aviso se lee con `-z`.

Queda anotado:
- Una interrupción (SIGINT o SIGTERM) durante el sondeo del CI sale con 7.
- Las secciones `[rutas]` y `[lanzador]` no cuentan como nivel A.

Segunda ronda, sobre el diff real de `integrar.sh` (escrito con la herramienta de edición, a petición de Santos). No marcó nada como «hay que arreglar». Se aplicaron también estos opcionales:
- El veredicto se ancla a toda la línea: «favorable» o «favorable con condiciones», y en todas las líneas de veredicto. «No es favorable», «poco favorable» o un veto en otra línea no valen.
- Si hay varios Cierres de la tarea, cuentan todos: un «Nivel: C» no tapa un «Nivel: A».
- Si el push falla pero origin/main ya tiene la fusión (corte después de recibirla), se sigue al CI en vez de decir «main intacto».
- Una señal sale con 130 o 143 y resultado «interrumpido». Ya no sale con 7, y `autonomo.py` lo anota como interrupción.
- Si falla el bloque Python, el motivo ya no queda vacío.

Pendiente, porque tocar `config.toml` lanza Spark en el pre-commit (hook `referencia`): añadir `tests/test_referencia` y `src/lanzador.py` a `rutas_nivel_a`. Hecho el 14/12 (anexo).

## Anexo del 14/12: tras traer la 1.0 a la rama
- Estado: aceptada (decidida por el equipo) · Agente: sesión principal; revisión de seguridad.
- **Renumeración.** Este ADR se escribió como 0095; la 1.0 llegó antes a main con su propio 0095, así que este pasa a 0096.
- **Secciones nuevas de la 1.0.** `[ingesta]` (`eliminados_max_cifras`) y `[curacion]` (`horas_por_anio`) cambian los datos de entrada, y `[controles]` decide qué fallos de los datos se aceptan. Las tres entran en `secciones_nivel_a`. Alternativa descartada: dejar `[controles]` fuera porque no calcula nada. Se descarta porque una aceptación nueva puede tapar un fallo de datos sin que lo vea el científico. Una prueba (`test_cada_seccion_de_config_esta_clasificada_para_el_nivel_a`) obliga a clasificar cada sección nueva como de nivel A o con su motivo para no serlo.
- **`rutas_nivel_a`.** Entran `tests/test_referencia` y `src/lanzador.py` (el pendiente de arriba).
- **Ramas nuevas desde origin/main (punto 7).** El 13/12 se creó `fase1/1.12-sesgo-espana` desde 873ef30. El clon se había quedado en una rama a medias, y `preparar_clon` solo ponía main al día si el clon estaba en main o en una rama sin commits propios. Ahora `main_al_dia` deja el main local del clon igual a origin/main recién traído, antes de cada sesión y en `--instalar`. Si está en main, avanza con `--ff-only`; si no, con `update-ref`. Si el main local tiene commits que origin/main no tiene, para con 3 y no tira nada. Además, tras la sesión, una rama nueva que no contiene el origin/main del arranque no se integra: estado «parado» con el motivo. Alternativas descartadas:
  - Solo la instrucción en `/avanza`: depende de que el modelo la siga. Va además, en el parche `docs/parches/0.16-avanza-marcas.patch`.
  - Rebasar la rama: reescribe el trabajo de la sesión sin revisión.
- **Ninguna sesión huérfana (punto 8).** `claude -p` se lanza en su propia sesión de procesos (`start_new_session`), así que Ctrl+C no le llegaba, y `autonomo.py` no tenía ningún `finally`. Con SIGTERM o SIGHUP, Python moría sin limpiar. Ahora:
  - SIGTERM y SIGHUP se convierten en una excepción (`Interrumpido`, código 128 + señal) y Ctrl+C sigue siendo `KeyboardInterrupt` (130).
  - `lanzar_sesion` termina siempre en `terminar_sesion`, con SIGTERM, la espera de `[autonomia] sesion_espera_terminar_s` (30 s) y SIGKILL, al grupo y a todo proceso que lleve la marca de la sesión en el entorno (`PHARMASIGNAL_SESION_AUTONOMA`, para los que salen del grupo con setsid). Después comprueba en `/proc` que no queda ninguno; si queda alguno, para con 1 y lista los pid.
  - Las señales que llegan durante la limpieza se aplazan hasta el final.
  - La salida se lee en un hilo, porque un descendiente que hereda la tubería la mantenía abierta y el bucle esperaba hasta el tope de 8 h aunque `claude` hubiera terminado.
  - Alternativa descartada: un cgroup o `systemd-run --scope`. Es más robusto, pero depende de systemd en WSL2 y de permisos que no siempre hay.
- **Revisión de seguridad del 14/12, dos vueltas.**
  - Primera vuelta, tres «hay que arreglar», corregidos:
    - Una rama retomada se saltaba la comprobación de origin/main (bastaba relanzar tras el «parado»). Ahora se mira toda rama, y `integrar.sh --auto` comprueba lo mismo, con salida 1, contra el origin/main del momento.
    - `subprocess.run` mataba `integrar.sh` con SIGKILL ante una señal, a mitad de un push o del CI. Ahora va en su propia sesión: recibe SIGTERM, su trap sale con 143, y solo tras `sesion_espera_terminar_s` llega el SIGKILL de último recurso. El estado avisa: «mira main y el CI».
    - Había ventanas entre el `Popen` y el `try`. Ahora la clase `Aplazadas` anota las señales en los tramos críticos y las relanza dentro del `try`.
  - Segunda vuelta, un «hay que arreglar», corregido: `stdout.close()` se bloqueaba si el lector seguía vivo.
  - Opcionales aplicados: lector con `errors="replace"`, `killpg` solo con `claude` vivo, `update-ref` con el valor viejo, `refs/remotes/origin/main`, y `Aplazadas` guarda el manejador previo antes de instalar y restaura entrada a entrada.
  - Queda anotado, sin hacer:
    - Comprobar en una sesión real si algún proceso compartido de Claude hereda la marca, porque terminarlo cortaría otras sesiones.
    - Si origin/main avanza durante una sesión larga, `integrar.sh` para con 1 y hay que traer main a la rama.
