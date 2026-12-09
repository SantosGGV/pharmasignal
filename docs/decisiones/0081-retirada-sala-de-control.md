# 0081 · Se retira la sala de control de la 0.17

- Fecha: 2026-12-09 · Tarea: 0.16 · Estado: aceptada (decidida por Santos)

## Contexto
La sala de control de la 0.17 era una web privada para ver agentes, tareas, recursos y puertas. Se construyó con un servidor, una clave, una lista privada de huellas y un hook en cada herramienta. En la 0.16 quedó claro que no aportaba lo suficiente para su coste.

## Opciones
1. Mantener la sala. Sigue dando una vista, pero exige mantenimiento y superficie de seguridad.
2. **Retirarla.** Las órdenes siguen por Claude Code y Remote Control.

## Decisión
Santos decidió retirar la sala entera (opción 2). Motivo: no aporta lo suficiente para su coste. Ese coste es:
- mantenimiento;
- superficie de seguridad: servidor web, clave y huellas de la lista privada;
- un hook en cada herramienta.

Se quitan `herramientas/sala/`, `.claude/hooks/sala_evento.py`, la cola de órdenes, la pausa y la sección `[sala]`.

La bitácora de la 0.17 y los ADR 0060 a 0073 se quedan como historia. Santos borra o conserva a mano los datos privados de la sala.

## Consecuencias
- Menos superficie: no hay servidor, ni clave, ni cola.
- Las órdenes siguen por Claude Code y Remote Control.
- El incidente de la retirada (el hook que bloqueó todas las herramientas) está en la bitácora de la 0.16.
