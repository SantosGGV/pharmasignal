# 0025 · El equipo trabaja solo hasta una puerta dura, con guardas de git en el sistema

- Fecha: 2026-11-26 · Tarea: 0.14 · Estado: aceptada (decidida por el equipo)
- Decidida por: sesión principal (agente). Nivel B, sin arquitecto.
- Entrada: [2026-11-26_0.14-equipo-autonomo.md](../bitacora/2026-11-26_0.14-equipo-autonomo.md)

## Contexto
El equipo tenía 5 subagentes y pedía validación en cada paso. Se quiere que una tarea entera se lleve sin pedir validaciones, salvo en las puertas duras (P1 a P7 en CLAUDE.md). Las puertas que más importan son las que protegen `.claude/` y CLAUDE.md (P7), el push, la rama main y el salto de pre-commit.

Una instrucción en texto puede incumplirse. Por eso lo crítico se bloquea con una guarda en el sistema, y no solo con una regla escrita.

## Opciones

### 1. Colores de agente
- A. Usar los colores que aparezcan en la documentación de Claude Code 2.1.332: red, blue, green, yellow, purple, orange, pink y cyan.
- B. Usar magenta, gray y white, como en el diseño inicial.
- Elegida: A. Magenta pasa a pink (cientifico). Gray y white no existen, así que investigador y jefe-proyecto quedan sin color.

### 2. Avisos al móvil
- A. Push gratuitos de Remote Control, en `/config`: «Push when Claude decides» y «Push when actions required».
- B. Hook Notification con OSC 777. Solo da avisos de escritorio.
- C. Servicios externos de notificación. Descartados por coste cero y privacidad.
- Elegida: A. Pendiente de activar por la persona titular del proyecto.

### 3. Tope de memoria de `consulta.py`
- A. Medir el pico RSS del proceso (`ru_maxrss`) tras cada lote, con un tope de grupos para no sacar filas sueltas.
- B. `RLIMIT_AS`. Poco fiable con las reservas de memoria de Arrow.
- C. DuckDB. Sería una dependencia nueva.
- Elegida: A. Tope de 6 GB en `config.toml`, sección `[ciencia]`. Pico medido: 0,17 GB.

### 4. Criterio de la guarda ante la duda
- A. Bloquear el commit si no se sabe la rama. Preguntar en el resto de órdenes que cambian el repositorio.
- B. Preguntar también en el commit desconocido.
- Elegida: A. Limitación conocida: en modo automático una pregunta puede aprobarse sola. Por eso push, main y saltarse pre-commit se bloquean y no se preguntan.

### 5. Alias `/tarea`
- A. `/tarea` lee `.claude/skills/avanza/SKILL.md`.
- B. `/tarea` invoca `/avanza`.
- Elegida: A. `/avanza` tiene `disable-model-invocation` y no puede invocarse desde otra skill.

### 6. Regla 5 de CLAUDE.md
- A. Reescribirla para que no contradiga «Spark sin esperar».
- B. Dejarla como estaba.
- Elegida: A.

## Decisión
1. Equipo de 13 agentes (8 nuevos). Cada agente tiene su modelo, su esfuerzo y sus permisos en `.claude/agents/`. Calidad pasa pruebas y pre-commit. Seguridad revisa por partes y tiene veto (P6).
2. Una tarea se lleva entera con `/avanza`. Se para solo en las puertas duras.
3. `guarda_git.py` aplica las reglas de git en el sistema, para la sesión principal y todos los agentes. Bloquea commit en main o master, push, merge en main, rebase, reset `--hard`, tags, `--no-verify` y `git -c`.
4. `scripts/git/integrar.sh` fusiona la rama en main. Lo lanza la persona titular del proyecto.
5. Las decisiones de las secciones de Opciones 1 a 6.

## Consecuencias
- Las tareas avanzan sin validaciones intermedias, con las guardas y las puertas como límite.
- La guarda necesita pruebas: `tests/test_hooks_autonomia.py` tiene 87 casos, que pasan.
- Un cambio en `.claude/` o en CLAUDE.md sigue pasando por P7. Esta tarea es la excepción, y el commit de esta tarea lo hace la persona titular del proyecto, y desde la siguiente lo hace Claude Code.
- Quedan pendientes: activar los avisos push, valorar los permisos de seguridad y decidir si la regla 10 de CLAUDE.md se ajusta a la autonomía de devops en CI.
