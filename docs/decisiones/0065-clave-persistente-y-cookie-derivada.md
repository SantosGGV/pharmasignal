# 0065 · Clave persistente en fichero 0600 y cookie derivada de ella

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
Desde el móvil se entra con una clave. Hay que decidir si la clave cambia en cada arranque y cómo se mantiene la sesión.

## Opciones
- A. Clave nueva en cada arranque. Descartada: obliga a copiarla de nuevo en cada arranque.
- B. Clave persistente en un fichero 0600, rotable con `--clave-nueva`, y cookie HMAC sin estado. **Elegida.**
- C. Sesiones en memoria. Descartada: se pierden al reiniciar el servidor.

## Decisión
Opción B. Solo cuentan los intentos de entrada fallidos: 5 por minuto.

## Consecuencias
- `arrancar.sh --clave-nueva` cambia la clave y cierra todas las sesiones.
- La clave solo la ve Santos, en su terminal. No se pega en Claude Code, que la tiene en `deny`.
