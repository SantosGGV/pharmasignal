# 0095 · Un código por caso en `integrar.sh --auto` y puerta de nivel A con marcas estructuradas

- Fecha: 2026-12-13 · Tarea: 0.16 (0.16-codigos) · Estado: aceptada (decidida por el equipo) · Agente: sesión principal; revisión de seguridad
- Numeración: la 0095 es el siguiente número libre. La rama de la 1.0 renumera sus ADR propios a 0088–0094.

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

Pendiente, porque tocar `config.toml` lanza Spark en el pre-commit (hook `referencia`): añadir `tests/test_referencia` y `src/lanzador.py` a `rutas_nivel_a`.
