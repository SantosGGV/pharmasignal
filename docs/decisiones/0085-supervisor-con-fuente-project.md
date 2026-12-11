# 0085 · La sesión autónoma carga la configuración de proyecto del clon, y ajustes.json solo añade las guardas

- Fecha: 2026-12-11 · Tarea: 0.16 · Estado: aceptada (decidida por el equipo)

## Contexto
`autonomo.sh` no arrancaba: `claude -p … --agent supervisor` salía con «--agent 'supervisor' not found. Available agents: claude, Explore, general-purpose, Plan, statusline-setup». No aparecía ninguno de los 14 agentes del proyecto.

Diagnóstico, con pruebas:
- `autonomo.py` lanza `claude` con cwd en el clon (`~/pharmasignal-autonomo`), que está en main y tiene los 14 `.claude/agents/*.md`. La copia instalada también los tiene, y el frontmatter de `supervisor.md` es válido: una sesión interactiva lo carga. La retirada de la sala (94ea4b0) solo cambió el cuerpo de `supervisor.md`.
- La orden lleva `--setting-sources user` desde el primer commit de la 0.16 (c83d9dc). Sin la fuente `project`, Claude Code no carga nada del proyecto: ni `.claude/agents/`, ni `.claude/skills/` (tampoco `/continuo`), ni CLAUDE.md. El binario (2.1.345) incluye el texto «Dynamic skill discovery skipped: projectSettings disabled».
- Además, con código 1 y sin `motivo=`, el bucle esperaba 15, 30 y 60 minutos con `estado.json` en «trabajando».

`--setting-sources user` se había elegido para que los hooks salieran solo de la copia instalada de solo lectura, a través de `ajustes.json`.

## Opciones
1. **`--setting-sources user,project`, y `ajustes.json` solo con las guardas** (`PreToolUse` y `PermissionRequest`). Carga agentes, skills y CLAUDE.md del clon. Los hooks se suman entre fuentes: las guardas corren dos veces (la de la copia instalada y la del clon) y los hooks con efectos (sesión, cierre, rastro) solo una, los del clon.
2. `--setting-sources user,project` sin tocar `ajustes.json`. Todos los hooks irían dos veces: `rastro_sesion.py` duplicaría la línea de `horas_sesiones.csv` y `guardar_cierre.py` guardaría dos cierres.
3. Seguir con `user` y añadir `--add-dir` con la copia instalada. Según la documentación, carga `.claude/agents/` del directorio añadido, pero no CLAUDE.md, y no está claro que no dependa también de la fuente `project`. No se puede comprobar sin lanzar `claude`, y desde Claude Code está bloqueado (ADR 0075).
4. Seguir con `user` y pasar los agentes con `--agents` (JSON generado al instalar), la skill como texto y CLAUDE.md con `--append-system-prompt-file`. Habría que traducir el YAML del frontmatter, hooks incluidos, sin PyYAML (`python3 -I` y biblioteca estándar): frágil y mucho código para un arreglo.

## Decisión
La opción 1. Es la única que, con lo que sabemos sin lanzar `claude`, carga con seguridad los agentes, la skill `/continuo` y CLAUDE.md, y no duplica efectos. Las guardas no se debilitan: corren las de la copia instalada (con `/usr/bin/python3`) y además las del clon, y basta con que una deniegue. Los hooks del clon son los de origin/main: `preparar_clon` lo comprueba antes de cada sesión (código 3 si no) y el sandbox deniega la escritura en `{clon}/.claude`.

En el mismo cambio:
- **Fallo en voz alta**: si `claude` sale con un código distinto de 0 y no es el límite de uso, `autonomo.py` pone `estado.json` en «parado», lo anota en `supervisor.log`, lo escribe en la terminal y termina con código 1, sin reintentos. Cualquier `Fallo` del bucle deja también el estado en «parado», aunque se pierde el campo `tarea`. El candado se libera al salir. Una sesión que acaba con `motivo=lista` pero con código distinto de 0 (por ejemplo, porque falla un hook de Stop) ya no se integra: para. Es lo conservador.
- **Motivo saneado** (revisión de seguridad): se toma la última línea no vacía que dijo `claude`, en el resultado final o, si no hay, en su salida. Se quita el valor literal del token, se pasa por `sanear()` de `saneado.py` de la copia instalada (secretos, correos, rutas personales y caracteres de control), se cambia `|` por `/` para no fabricar filas en la tabla de `supervisor.log` y se recorta a 160 caracteres.
- **`.claude` del clon sin intrusos** (revisión de seguridad): la fuente `project` carga todo `.claude` del clon, también lo que git no ve (ficheros sin seguimiento o ignorados, como `settings.local.json`). Antes de cada sesión se borran los `__pycache__` y, si `git status --porcelain --ignored` sobre `.claude` no sale vacío o existe `settings.local.json`, se para con código 3. Las sesiones corren con `PYTHONDONTWRITEBYTECODE=1`.
- **Comprobación previa**: si la copia instalada no tiene `.claude/agents/supervisor.md`, `.claude/skills/continuo/SKILL.md` o `.claude/hooks/saneado.py`, no se lanza nada (código 2).
- **`--seco`**: lanza al supervisor una vez con un prompt que solo le pide decir qué tarea cogería. Cuenta para el tope diario y no se combina con `--una` ni con `--tarea`. Ojo: es de solo lectura solo por el prompt. La sesión tiene los mismos permisos que una normal, y sus hooks de cierre y de rastro se ejecutan.

## Consecuencias
- Los hooks del clon corren fuera del sandbox con el `python3` del PATH, que es el del `.venv`, y no con `/usr/bin/python3` como las guardas de la copia instalada. El `.venv` pasa a ser una dependencia de seguridad. Lo protegen `denyWrite` en el sandbox y, en `ajustes.json`, `Edit` y `Write` denegados sobre `{repo}/.venv/**`. Si el `.venv` se rompe, el `autorizar.py` del clon falla y bloquea (`onFailure: "block"`): es cerrado ante fallo, aunque el mensaje confunde.
- El sandbox y los permisos del clon se suman por unión a los de `ajustes.json`. Hoy son los mismos porque el clon es origin/main. Para que los dominios no vayan por libre, `tests/test_autonomo.py` comprueba que `allowedDomains` de `.claude/settings.json` coincide con `[autonomia].dominios`. Si el `settings.json` del proyecto trajera algún día `defaultMode`, manda `--permission-mode auto` de la orden.
- Las guardas de los agentes del frontmatter (`solo_en.py` y `solo_lectura.py`) se cargan por primera vez en modo autónomo. Nunca se han ejercitado ahí.
- Las sesiones autónomas leen el CLAUDE.md del clon (antes no lo leían) y los `permissions` y el `sandbox` de su `.claude/settings.json`. Se suman a los de `ajustes.json`: las listas se combinan, así que nada se afloja.
- `autorizaciones.log` tendrá dos líneas por decisión en modo autónomo (una por cada copia de `autorizar.py`).
- Si una versión futura de Claude Code dejara que `--settings` sustituyera los hooks de proyecto en lugar de sumarlos, se perderían los hooks con efectos en modo autónomo. Esa comprobación no está automatizada: tras la prueba en seco, Santos mira que haya un solo rastro de la sesión en `$PHARMASIGNAL_PRIVADO/sesiones/`.
- Hasta integrar y reinstalar (`scripts/autonomo.sh --instalar`), la copia instalada sigue con la orden vieja.
