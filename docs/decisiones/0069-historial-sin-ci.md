# 0069 · El historial de la sala no consulta el CI

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
El historial de commits de la sala podría mostrar el estado del CI. En esta sesión no hay red y `gh` no tiene credenciales: sus credenciales están bloqueadas.

## Opciones
- A. Consultar el CI con `gh`. No es posible en esta sesión.
- B. No consultar el CI y dejarlo anotado. **Elegida.**

## Decisión
Opción B. El historial no muestra el estado del CI.

## Consecuencias
- El estado del CI queda fuera de la sala hasta que haya red y credenciales.
