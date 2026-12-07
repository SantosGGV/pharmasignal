# 0068 · Las puertas abiertas se leen de la bitácora de cada worktree

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
La sala debe enseñar las puertas duras abiertas de cada tarea.

## Opciones
- A. Un fichero `puertas.json` que escriba `/avanza`. Exige cambiar `/avanza`, que es la puerta P7.
- B. Leer la sección «Puertas duras» de la bitácora de cada worktree, más los avisos `permission_prompt`. **Elegida.**

## Decisión
Opción B. La sección ya existe en la bitácora de cada tarea.

## Consecuencias
- La sala depende del formato de esa sección: lo que se escriba ahí es lo que se ve.
- `/avanza` no cambia.
