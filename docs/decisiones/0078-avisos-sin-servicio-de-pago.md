# 0078 · Avisos sin servicio de pago: estado en ficheros locales

- Fecha: 2026-12-09 · Tarea: 0.16 · Estado: aceptada (decidida por el equipo) · Agente: arquitecto (plan) y sesión principal

## Contexto
Hace falta avisar a Santos cuando una puerta queda abierta o el CI sale en rojo, sin depender de un servicio de pago ni de sacar datos fuera.

## Opciones
1. ntfy, correo o Telegram. Avisan al momento, pero tienen coste o sacan datos del equipo.
2. **Estado en ficheros locales.** La puerta abierta y el CI en rojo van al final de `estado.md`, a `supervisor.log` y a `estado.json`.

## Decisión
Se elige la opción 2. Coste cero y ningún dato sale del equipo.

## Consecuencias
- Santos lo ve al abrir `estado.md` o el log, no en el momento.
- No hay aviso activo. Es un trade-off aceptado.
