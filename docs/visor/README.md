# Visor web del modo autónomo (0.18)

El visor enseña en el navegador, en tiempo real, qué hace cada sesión de Claude Code: el supervisor y los subagentes que lanza, la herramienta que usa cada uno, el orden de los eventos y los fallos. No se programa uno propio, porque la sala de control se retiró (ADR 0081). Se integra [agents-observe](https://github.com/simple10/agents-observe) (MIT, Copyright (c) 2025 Joe Johnston; licencia en `docs/visor/LICENSE-agents-observe`), fijado a un commit y con un parche local (ADR 0086).

| Pieza | Dónde |
| --- | --- |
| Código del visor | `~/herramientas/agents-observe`, en el commit `b3a7238b3913976c10da052f75c73e29ad084c61` (v0.9.12), fuera del repo |
| Parche local | `docs/visor/agents-observe-b3a7238.patch` |
| Imagen Docker | `agents-observe:b3a7238-ps`, construida en local desde el clon parcheado |
| Servidor | Contenedor `agents-observe`, publicado solo en `127.0.0.1:4981` |
| Datos (SQLite) y logs | `$PHARMASIGNAL_PRIVADO/visor/` (`data/observe.db` y `logs/cli.log`), nunca en el repo |
| Orden | `scripts/visor.sh {preparar|arrancar|parar|estado|verificar}` |

Los eventos llevan comandos, rutas, código y salidas de las herramientas. Por eso van a la carpeta privada, con permisos 700, y el panel solo se publica en la interfaz de loopback: no tiene autenticación.

## Requisitos

- Docker en marcha dentro de WSL2 (Docker Engine o Docker Desktop con integración WSL). `docker info` debe responder.
- Node (los hooks son `.mjs`): basta con el `/usr/bin/node` del sistema (v22). Los hooks de las sesiones de `autonomo.sh` corren con `PATH=…:/usr/bin:/bin`, así que tiene que estar ahí.
- `git` y `curl`.

Ni Bun ni el Node del contenedor hacen falta en la máquina: la imagen trae los suyos.

## Instalación (una vez, la hace Santos)

Claude no puede hacerla: `autorizar.py` no deja usar `docker` ni salir a github.com, y `~/.claude/plugins` y `~/.claude/settings.json` están bloqueados para Claude.

```bash
# 1. Clon fijado (ya hecho el 11/12/2026). No hagas «git pull» en él.
git clone https://github.com/simple10/agents-observe ~/herramientas/agents-observe
git -C ~/herramientas/agents-observe checkout b3a7238b3913976c10da052f75c73e29ad084c61

# 2. Aplica el parche y construye la imagen (comprueba el commit antes).
scripts/visor.sh preparar

# 3. Instala el plugin desde la copia local (no desde el marketplace remoto).
claude plugin marketplace add ~/herramientas/agents-observe
claude plugin install agents-observe@agents-observe --scope user

# 4. Comprueba que la copia instalada lleva el parche.
scripts/visor.sh verificar
```

El paso 2 descarga, una sola vez y para construir, la imagen base `node:22-slim`, los paquetes de Debian para compilar `better-sqlite3` y las dependencias npm fijadas en los `package-lock.json` del commit (`npm ci`, que ejecuta los scripts de instalación de esas dependencias). `better-sqlite3` baja además su binario precompilado de github.com o, si no lo encuentra, las cabeceras de Node para compilarlo. Una vez construida, el visor no sale de la máquina.

El plugin queda en el ámbito de usuario. Las sesiones de `autonomo.sh` lo cargan porque usan `--setting-sources user,project` (ADR 0085). Sus hooks no los ejecuta el sandbox de Bash, así que llegan a `127.0.0.1:4981`.

## Arrancar, abrir y parar

```bash
scripts/visor.sh arrancar   # «visor: en marcha en http://localhost:4981»
scripts/visor.sh estado     # contenedor, puertos (debe salir 127.0.0.1:4981->4981/tcp) y salud
scripts/visor.sh parar      # los datos se quedan en $PHARMASIGNAL_PRIVADO/visor
```

En el navegador de Windows, abre **http://localhost:4981**. WSL2 reenvía al `localhost` de Windows los puertos que escuchan en el loopback de la distribución, tanto en el modo de red NAT (con `localhostForwarding`, que viene activado) como en el modo `mirrored`. Con Docker Desktop, el puerto se publica directamente en el loopback de Windows. Si no abre, prueba `http://127.0.0.1:4981` y comprueba `scripts/visor.sh estado`.

Si cambias `PUERTO` en `scripts/visor.sh`, cambia también los `ws://…:4981` del `connect-src` de la CSP en el parche (aunque los navegadores recientes ya permiten el WebSocket al mismo origen con `'self'`).

El servidor no se para solo (`AGENTS_OBSERVE_SHUTDOWN_DELAY_MS=0`) ni arranca solo: si está parado, las sesiones siguen igual y los eventos de ese rato no quedan guardados.

## Qué se ve

- Una sesión por cada `claude` y `claude -p` (las del autónomo, en el clon `pharmasignal-autonomo`), con sus subagentes anidados (`SubagentStart` y `SubagentStop`): supervisor → jefe-proyecto, arquitecto, constructores, revisores…
- Cada herramienta con su entrada y su resultado (`PreToolUse`, `PostToolUse` y `PostToolUseFailure`), las denegaciones de permisos (`PermissionDenied`; falta comprobar en la prueba real si salen también las de `autorizar.py`), las notificaciones y el cierre (`Stop` y `StopFailure`).
- Tokens por sesión, leídos de las transcripciones (montadas en el contenedor de solo lectura). El coste en dólares puede salir vacío, porque el parche quita la descarga de precios.
- Repetición de la sesión en la línea de tiempo.

La tarea en curso se lee en la rama del clon, en el `cwd` de los eventos y en lo que el supervisor escribe en `estado.md`. El visor no la sabe por sí mismo.

## Prueba con el autónomo

```bash
scripts/visor.sh arrancar
scripts/autonomo.sh --seco      # con http://localhost:4981 abierto
```

Debe salir una sesión nueva con el supervisor, su `SessionStart`, las llamadas a herramientas, el subagente jefe-proyecto si lo lanza y el `Stop` final, y `autonomo.sh` debe terminar con código 0, igual que sin visor. Después, con el visor parado, `scripts/autonomo.sh --seco` debe terminar igual: el visor nunca bloquea una sesión.

## Revisión de seguridad del código (commit b3a7238)

| Pregunta | Respuesta |
| --- | --- |
| ¿Qué ejecutan los hooks? | `hook.sh` lee el JSON del hook, lanza `node observe_cli.mjs hook` en segundo plano con la salida a `/dev/null` y sale con 0. No escribe nada en stdout, así que no aprueba ni deniega permisos: `autorizar.py` y `guarda_git.py` siguen decidiendo solos. Sin parche, `SessionStart` ejecutaba `hook-autostart`, que es síncrono, podía esperar 30 s y arrancaba Docker con `docker pull`. El parche lo cambia por `hook.sh`. |
| ¿A qué se conectan? | El hook, solo a `AGENTS_OBSERVE_API_BASE_URL`, que el parche fija a `http://127.0.0.1:4981/api`. Con la URL fijada, el código nunca autoarranca el servidor. Fuera de la máquina había dos conexiones: el servidor descargaba precios de `models.dev` y el panel consultaba `api.github.com` para ver la última versión. El parche quita las dos. Una tercera: el panel pintaba como markdown las salidas y los prompts, y una imagen `![](https://…)` en una salida se cargaba sola desde fuera, lo que abre una vía de fuga. El parche quita las imágenes del markdown, y la CSP del servidor (`img-src 'self' data:` y `connect-src 'self'`) bloquea cualquier otra. Además, el servidor MCP del plugin (`.mcp.json`) arrancaba Docker al abrir cada sesión interactiva, así que el parche lo quita. |
| ¿Dónde escucha el servidor? | Dentro del contenedor, en `0.0.0.0:4981`. En el anfitrión solo se publica en `127.0.0.1:4981` (`-p 127.0.0.1:4981:4981` en `scripts/visor.sh`). El parche añade una guarda antes de todas las rutas. Devuelve 403 si la cabecera `Host` no es `localhost`, `127.0.0.1` o `[::1]`, lo que corta el DNS rebinding. También devuelve 403 si llega un `Origin` que no es de loopback, de modo que otra web no puede escribir eventos con un POST «simple». Además pone una CSP estricta, `nosniff` y `no-referrer`. El WebSocket ya comprobaba el `Origin`. La etiqueta emergente del tema «constelación» escapa el `slug` y el nombre del proyecto. Antes los metía en `innerHTML` sin escapar, y eso permitía XSS almacenado. |
| ¿Qué guarda y dónde? | Cada evento entero: entrada y salida de la herramienta, `cwd` y transcript path, en SQLite en `$PHARMASIGNAL_PRIVADO/visor/data/observe.db`. El hook escribe sus errores en `$PHARMASIGNAL_PRIVADO/visor/logs/cli.log`, con un máximo de 1 MB, y solo guarda el contenido de los eventos con `AGENTS_OBSERVE_LOG_LEVEL=trace`. |
| ¿Puede leer otros ficheros? | Con la configuración de origen, el servidor podía pedir al hook que leyera una transcripción (`getSessionInfo`). El parche lo desactiva con `AGENTS_OBSERVE_ALLOW_LOCAL_CALLBACKS=none`. El contenedor monta `~/.claude/projects` de solo lectura para contar tokens, y nada más de la carpeta personal. |
| ¿Puede borrar datos? | El borrado de la base por la API queda en `deny`. |
| ¿Con qué permisos corre? | Con el usuario de Santos (no root), `--cap-drop ALL`, `no-new-privileges` y el sistema de ficheros de solo lectura (`/tmp` en memoria). Va sin DNS (`--dns 127.0.0.1`), así que cualquier salida por nombre falla aunque el contenedor tenga red. `docker logs` queda limitado a 1 MB. |
| ¿Y si no hay `PHARMASIGNAL_PRIVADO`? | El hook descarta el evento y sale con 0: no envía ni registra nada. |
| ¿Y si el servidor no responde? | El hook sale con 0 en unos 13 ms, porque el envío va en segundo plano. Se probó sin servidor, con JSON mal formado y sin `node` en el PATH: siempre sale con 0 y sin salida. |

Lo que queda sin cubrir está en el ADR 0086. El contenedor tiene red: un acceso por IP directa no lo para el DNS, solo el parche. La imagen base `node:22-slim` no va fijada por digest: `preparar` imprime el id de la imagen construida para anotarlo.

## Actualizar el visor

No se actualiza solo. Para pasar a otro commit hay que hacer otra vez la revisión de seguridad, regenerar el parche y cambiar `COMMIT` en `scripts/visor.sh`. Todo eso es una tarea nueva, con su ADR.

## Desinstalar

```bash
scripts/visor.sh parar
claude plugin uninstall agents-observe@agents-observe
claude plugin marketplace remove agents-observe
docker rm agents-observe && docker image rm agents-observe:b3a7238-ps
```

Los datos de `$PHARMASIGNAL_PRIVADO/visor/` se quedan. Bórralos a mano si ya no los quieres.
