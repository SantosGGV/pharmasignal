# 0086 · El visor del autónomo es agents-observe, fijado a un commit, parcheado sin red y solo en 127.0.0.1

- Fecha: 2026-12-11 · Tarea: 0.18 · Estado: aceptada (decidida por el equipo; la herramienta la propuso Santos en el enunciado)

## Contexto
Santos quiere ver en una web, en tiempo real, qué hace cada agente del modo autónomo (el supervisor y los 13), qué herramienta usa, en qué tarea está y si hay problemas. La sala de control propia se retiró (ADR 0081), así que no se programa un visor: se integra uno que ya existe. Los eventos de los hooks llevan comandos, rutas, código y salidas, así que no pueden salir de la máquina ni entrar en el repo. Además, el visor no puede bloquear ni tumbar una sesión de `autonomo.sh`.

## Opciones
1. **simple10/agents-observe (MIT), tal como viene del marketplace.** Hooks de plugin → servidor Hono con SQLite en Docker → React. Tiene jerarquía de subagentes, repetición y tokens. Pero sin fijar trae `latest`. `SessionStart` es síncrono, puede esperar 30 s y arranca Docker con `docker pull` desde ghcr.io. Su servidor MCP también arranca Docker en cada sesión interactiva. El servidor descarga precios de `models.dev` y el panel consulta `api.github.com`.
2. **agents-observe fijado a un commit, con un parche local mínimo e imagen construida en local** (elegida).
3. **disler/claude-code-hooks-multi-agent-observability.** Es la alternativa del enunciado. Está pensada para copiar sus hooks de Python en `.claude/settings.json` del proyecto, y eso toca ficheros de maquinaria (protegidos y comprobados por huella en `autonomo.sh`). Hace falta Bun, que no está instalado, y no se ha revisado su código. Solo se usaría si la opción 2 no pasa la revisión.
4. **Visor propio.** Descartado por el ADR 0081.

## Decisión
Opción 2. El clon está en `~/herramientas/agents-observe`, fuera del repo, en el commit `b3a7238b3913976c10da052f75c73e29ad084c61` (v0.9.12, 4/9/2026). Sobre él se aplica `docs/visor/agents-observe-b3a7238.patch`:

- `SessionStart` usa `hook.sh` como los demás eventos: en segundo plano, siempre sale con 0 y nunca autoarranca.
- `hook.sh` fija `AGENTS_OBSERVE_API_BASE_URL=http://127.0.0.1:4981/api`, lo que también desactiva el autoarranque. También fija `AGENTS_OBSERVE_ALLOW_LOCAL_CALLBACKS=none`, para que el servidor no pueda pedir al hook que lea ficheros, y lleva los logs a `$PHARMASIGNAL_PRIVADO/visor`.
- Se quita `.mcp.json`, cuyo servidor MCP arrancaba Docker.
- Sin red en tiempo de ejecución: los precios de `models.dev` solo salen de la caché de disco, si la hay, y el panel no consulta `api.github.com`.
- `npm ci` en lugar de `npm install`, para respetar los `package-lock.json`.
- Tras la primera revisión del agente seguridad, el parche suma tres cambios más. Primero, una guarda en el servidor que devuelve 403 si el `Host` o el `Origin` no son de loopback; corta el DNS rebinding y las escrituras de otras webs con un POST «simple». Segundo, una CSP estricta (`default-src 'self'`, `img-src 'self' data:`, `connect-src 'self'` y `frame-ancestors 'none'`). Tercero, el panel ya no pinta imágenes en el markdown de los eventos (antes se cargaban desde fuera) y la etiqueta emergente del tema «constelación» escapa el `slug` y el proyecto (había XSS almacenado).
- Si falta `PHARMASIGNAL_PRIVADO`, el hook no envía ni registra nada.

La imagen `agents-observe:b3a7238-ps` se construye en local desde el clon parcheado. `scripts/visor.sh` la arranca con estas opciones:

- Publicación solo en `127.0.0.1:4981`.
- Usuario de Santos, `--cap-drop ALL` y `no-new-privileges`.
- Datos en `$PHARMASIGNAL_PRIVADO/visor` (permisos 700).
- Sistema de ficheros de solo lectura con `/tmp` en memoria, sin DNS (`--dns 127.0.0.1`), sin aviso de actualizaciones de npm y `docker logs` limitado a 1 MB.
- Sin autoapagado y con el borrado por la API en `deny`.
- `~/.claude/projects` montado de solo lectura, para contar los tokens.

El plugin se instala en el ámbito de usuario desde la copia local. Las sesiones de `autonomo.sh` lo cargan con `--setting-sources user,project` (ADR 0085).

`scripts/visor.sh verificar` comprueba que la copia instalada en `~/.claude/plugins` lleva el parche. `tests/test_visor.py` comprueba que el parche y el lanzador mantienen estas garantías.

## Consecuencias
- El visor no puede bloquear el autónomo: el hook sale con 0 en unos 13 ms y sin salida, con y sin servidor, con JSON mal formado y sin `node` en el PATH (probado en la sesión de hoy). Al no escribir nada, no decide permisos: `autorizar.py` y `guarda_git.py` deciden igual que antes.
- Claude no puede instalarlo ni arrancarlo: `autorizar.py` le niega `docker` y github.com, y `~/.claude/plugins` y `~/.claude/settings.json` están bloqueados. Lo hace Santos con `scripts/visor.sh` y `claude plugin install`.
- `scripts/visor.sh` está en `scripts/`, que es una ruta protegida, así que la rama la integra Santos a mano.
- Riesgos que quedan:
  - El contenedor tiene red. Sin DNS no sale por nombre, pero una salida por IP directa solo la impide el parche, no el cortafuegos.
  - El panel no tiene autenticación: su barrera es el loopback más la guarda de `Host` y `Origin`. Cualquier proceso local de la máquina puede leerlo.
  - Los eventos pueden llevar secretos si una herramienta los imprime. Van a SQLite en la carpeta privada (700). Los errores del servidor, que pueden citar trozos de eventos, quedan además en `docker logs` (en `/var/lib/docker`, fuera de la carpeta privada, como mucho 1 MB).
  - En la construcción, `npm ci` ejecuta los scripts de instalación de las dependencias, no se pasa `npm audit` al lock y `better-sqlite3` descarga su binario de github.com.
  - Cada evento lanza un `node` en segundo plano con un tope de 5 s. Si el servidor se cuelga en vez de rechazar las conexiones, esos procesos se acumulan unos segundos. El riesgo es bajo, pero hay que tenerlo en cuenta con Spark en marcha.
  - La imagen base `node:22-slim` no va fijada por digest (se anota el id de la imagen construida).
  - La base guarda el contenido entero de los eventos: comandos, código y salidas.
  - El contenedor lee todas las transcripciones de `~/.claude/projects`, también las de otros proyectos.
- Pasar a otro commit de agents-observe exige repetir la revisión de seguridad y regenerar el parche. Es una tarea nueva.
- El visor no conoce la tarea de la hoja. Se deduce de la rama y el `cwd` de los eventos y de `estado.md`.
