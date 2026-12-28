# 0106 · Menos tiempo y menos tokens por tarea sin aflojar ninguna puerta

- Fecha: 2026-12-28 · Tarea: 0.20 · Estado: aceptada (decidida por el equipo; encargada y acotada por Santos)

## Contexto
Ocho días de registros dieron esta línea base: 1.202 minutos en 321 órdenes con `sleep`, 590 de ellos sin mirar nada («sleep 600; echo hecho»); opus, el 76 % del gasto; 11 de 65 encargos sin `subagent_type`; pytest y los commits, 220 minutos. `CLAUDE.md` pesaba 31,6 KB y se carga en cada sesión y en cada agente; `estado.md`, 18,7 KB. Santos fijó los seis frentes y sus límites: no bajar la calidad ni aflojar ninguna puerta, guarda o prueba.

## Opciones
1. **Esperas.** (a) Solo una regla escrita. (b) Regla y hook `PreToolUse` que deniega el `sleep` a ciegas. (c) Subir `BASH_MAX_TIMEOUT_MS` para esperar más en primer plano.
2. **Encargos sin especialidad.** (a) Regla en el prompt del supervisor. (b) `Agent(…)` en el `tools` del supervisor, que según la documentación oficial restringe los tipos que puede lanzar cuando corre con `claude --agent`. (c) Además, un hook que deniega el encargo sin `subagent_type`.
3. **`CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS`.** (a) Dejarla solo en `~/.claude/settings.json`. (b) Pasarla también en el entorno de las sesiones de `autonomo.py`.
4. **`estado.md`.** (a) Recortarlo a mano una vez. (b) Recortarlo una vez y que `autonomo.py` lo mantenga bajo tope antes de cada sesión.
5. **pytest-xdist.** (a) `-n auto` fijo. (b) `-n auto --dist loadfile` si xdist está instalado; si no, en serie.

## Decisión
1. **(b).** `.claude/hooks/rendimiento.py` deniega un `sleep` de más de 5 s fuera de un bucle con tope (un `for`, o un `until`/`while` dentro de `timeout`), también dentro de `bash -c`. No mira el texto entre comillas, los heredocs ni los comentarios. Si no entiende la entrada, deja pasar: es una regla de eficiencia, no de seguridad. **(c) descartada:** según la documentación, `BASH_MAX_TIMEOUT_MS` solo sube el techo de una orden en primer plano. Lo largo va en segundo plano, y una orden en primer plano que agota su tiempo pasa a segundo plano, así que subirlo solo alargaría las esperas a ciegas.
2. **(b) y (c).** El supervisor solo puede encargar a los 13 agentes del equipo. El hook deniega en cualquier sesión el encargo sin `subagent_type` y, en modo autónomo, el que no es del equipo: así queda cubierta también la vuelta a `general-purpose` cuando falta el tipo, que la documentación no aclara si `Agent(…)` bloquea.
3. **(b).** `autonomo.py` lanza `claude -p` con un entorno mínimo, y la documentación no aclara si el bloque `env` de los ajustes de usuario se aplica entonces. Con 0 se quita el tope de 10 minutos al trabajo en segundo plano (subagentes y Monitor). El límite real sigue siendo `sesion_max_h`.
4. **(b).** `[autonomia] estado_max_kb = 5`. Antes de cada sesión, `recortar_estado()` mueve a `estado_archivo.md` los «## Resumen …» más antiguos hasta que el fichero quepa. Siempre deja los dos más recientes. Nunca toca las decisiones de Santos, las puertas ni lo que no sea un resumen. Así no hace falta ampliar la lista blanca de `autorizar.py`, que sería P4. El recorte único de hoy se hizo a mano y no perdió ninguna línea, comprobado línea a línea.
5. **(b).** `--dist loadfile` mantiene cada fichero en un solo proceso: la sesión de Spark de las pruebas (`local[1]`, 1 GB y sin interfaz) se crea una vez por módulo. Antes de decidirlo se revisó que ninguna prueba comparta candado, carpeta privada, HOME, puertos (todos en el 0) ni ficheros del repositorio: todo va a `tmp_path`. La prueba de referencia sigue en serie.

Además, como pidió Santos: estadistico pasa a sonnet con esfuerzo high, y una fórmula o un estimador nuevo lo fija el cientifico en su dictamen o lo revisa metodo (los dos en opus). arquitecto y cientifico bajan de xhigh a high, y se lanzan con `effort: xhigh` solo si la tarea cambia el método. Cada dictamen ocupa dos páginas como mucho: el previo no repite el plan y el final enlaza el previo. `CLAUDE.md` deja lo descriptivo en `docs/claude/`, con una tabla que dice dónde quedó cada línea.

## Consecuencias
- Ninguna puerta, guarda, regla `deny` ni prueba se afloja. El hook nuevo solo añade denegaciones y `autorizar.py` no cambia.
- `.claude/` y `CLAUDE.md` van en `docs/parches/0.20-rendimiento.patch`, junto con `tests/test_rendimiento.py`, que prueba el hook que el parche añade. Los aplica Santos con `git apply`.
- Mientras pytest-xdist no esté en el `.venv`, `pruebas.sh` pasa las pruebas en serie y lo avisa. El CI lo instala desde `requirements-dev.txt`.
- `CLAUDE.md` baja de 31,6 KB a 13,7 KB, no a los 10 KB pedidos: solo los principios, las reglas de trabajo, la autonomía y la seguridad, que se quedan enteros, ya suman 8,4 KB.
- El ahorro de tokens y de minutos de espera no se ha medido todavía: se verá en los registros de las próximas tareas.
