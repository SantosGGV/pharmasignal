# Sala de control (0.17)

Web privada para ver y dirigir el equipo de agentes desde el móvil: qué agente
trabaja y en qué, cómo va la tarea, los recursos (RAM, CPU, Spark) y las puertas
abiertas. Herramienta de desarrollo: el código va en el repo; **los datos que
enseña no**. Eventos, cola de órdenes, clave y medidas viven en
`$PHARMASIGNAL_PRIVADO/sala/`.

Una señal no es causalidad, y una tasa de notificación no es una incidencia: la
sala enseña el trabajo del equipo, no resultados.

## Piezas
| Fichero | Qué hace |
| --- | --- |
| `.claude/hooks/sala_evento.py` | Hook asíncrono de Claude Code: una línea JSON saneada por evento en `sala/eventos-AAAA-MM-DD.jsonl` |
| `preparar_terminos.py` | Huellas con sal de la lista privada (`sala/terminos.sha256`); la sala nunca ve la lista en claro |
| `lectores.py` | Lee sin efectos: eventos, agentes, recursos, candado (por `/proc/locks`), git de solo lectura, bitácora, progreso, `estado.md`, hoja y cierres |
| `servidor.py` | Servidor de la biblioteca estándar en `127.0.0.1:8765`, con SSE, cookie, CSP y órdenes |
| `ordenes.py` | Cola de órdenes v1 para el supervisor de la 0.16 |
| `arrancar.sh`, `parar.sh` | Arranque con límites y parada |
| `medir.py` | CPU media y pico de memoria de la sala |
| `web/` | La página (sin framework y sin CDN) |

## Puesta en marcha
```bash
herramientas/sala/arrancar.sh        # crea la clave si falta y arranca
herramientas/sala/parar.sh
herramientas/sala/arrancar.sh --clave-nueva   # rota la clave: cierra todas las sesiones
/usr/bin/python3 -I herramientas/sala/medir.py --segundos 60
```
- Con systemd de usuario arranca como unidad `pharmasignal-sala` con
  `MemoryMax` de `[sala] memoria_max_mb`, CPU e IO en «idle» y Nice 19.
- Sin systemd de usuario (WSL sin sesión de logind) arranca en modo de
  respaldo: `nice -n 19`, `ionice -c3`, `sala/servidor.pid` y el vigilante de
  memoria del propio servidor, que sale con 3 si pasa de `memoria_max_mb`.
- La clave solo la ve Santos, en su terminal: `cat "$PHARMASIGNAL_PRIVADO/sala/clave"`.
  Nunca se pega en Claude Code (está en `deny`).

## Acceso desde el móvil: Tailscale
Solo dentro de la tailnet de Santos. **Nunca `tailscale funnel`** (la abriría a
internet) ni puertos abiertos en el router.

Opción A, recomendada (WSL2 reenvía `127.0.0.1` a Windows: comprobado el 07/12/2026):
1. Instalar la app oficial de Tailscale en Windows y en el móvil, con la misma cuenta.
2. En PowerShell de Windows: `tailscale serve --bg 127.0.0.1:8765`
   (si pide activar HTTPS o Serve en la tailnet, se acepta en el enlace que da).
3. `tailscale serve status` debe decir que es solo para la tailnet.
4. Para quitarlo: `tailscale serve reset`.

Opción B, dentro de WSL (necesita sudo): instalar `tailscale` desde el
repositorio apt oficial de Tailscale (mejor que `curl … | sh` sin revisar),
`sudo tailscale up` y `sudo tailscale serve --bg 127.0.0.1:8765`.

El nombre `<máquina>.<tailnet>.ts.net` queda en los registros públicos de
certificados al activar HTTPS: pon a la máquina un nombre neutro, sin nombre de persona.

Desde el móvil: `https://<máquina>.<tailnet>.ts.net/entrar` y la clave.

## Órdenes: contrato v1 de la cola
La web nunca inyecta nada en la sesión interactiva. Las órdenes que cambian algo
se confirman en dos pasos (token de un solo uso, 60 s) y se escriben en:
- `sala/cola_ordenes.jsonl` (solo añadir; la escribe la sala y la lee el
  supervisor de la 0.16): `{"v": 1, "id", "ts", "origen": "web", "orden", "args"}`.
- `sala/autorizaciones.jsonl`: registro de todo lo pedido desde la web.
- `sala/ordenes_hechas.jsonl` (la escribirá el supervisor): `{"v": 1, "id", "ts", "resultado"}`.
- `sala/pausa`: existe mientras hay una pausa pedida.

| Orden | Hoy | Con la 0.16 |
| --- | --- | --- |
| `estado` | Informe de 15 líneas como `/estado`, generado por la sala sin IA | Igual |
| `pausar`, `anular_pausa` | A la cola y `sala/pausa` | El supervisor termina el paso, commitea y para |
| `responder_puerta`, `reanudar`, `siguiente_tarea`, `orden_libre` | 501 | Las procesa el supervisor, con las mismas guardas y puertas |

## Seguridad
- Solo `127.0.0.1`; `Host` en lista blanca (`127.0.0.1`, `localhost`, `*.ts.net`);
  `Origin` obligatorio en los POST; cuerpos de 4 KB como mucho.
- Cookie `HttpOnly; Secure; SameSite=Strict`, derivada de la clave con HMAC;
  5 intentos de entrada por minuto.
- CSP estricta sin recursos externos; la web pinta los datos con `textContent`.
- El hook sanea secretos, valores de variables, correos y rutas personales, y
  descarta las líneas con un término de la lista privada. Sin huellas, el hook
  no guarda texto libre y la sala oculta los textos privados.
- El hook guarda 160 caracteres de cada prompt y de cada orden Bash, ya saneados,
  durante 30 días en la carpeta privada. El saneado es heurístico: no pegues
  secretos en los prompts.
- Hasta 32 conexiones a la vez y 10 s para completar una petición; solo
  cuentan los intentos de entrada fallidos.
- La sala nunca coge el candado del lanzador ni lanza `git status`, y no abre
  la lista privada, las huellas, la clave ni los ficheros de horas.
