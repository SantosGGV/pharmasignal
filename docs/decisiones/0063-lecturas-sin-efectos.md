# 0063 · Las lecturas de la sala no tienen efectos

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
La sala muestra si el lanzador del pipeline está en marcha y el estado de git. Leer no debe cambiar nada: ni el candado del lanzador ni el índice de git.

## Opciones
Candado del lanzador:
- A. `flock` sobre el candado. Descartada: el lanzador saldría con código 75.
- B. Leer `/proc/locks` y mostrar su texto. **Elegida.**

Git:
- A. `git status`. Descartada: puede escribir el índice.
- B. Solo lectura con `GIT_OPTIONAL_LOCKS=0`, y solo al cambiar las referencias. **Elegida.**

## Decisión
La sala lee el candado por `/proc/locks` y no lo coge. Usa git solo de lectura, con `GIT_OPTIONAL_LOCKS=0`, y solo cuando cambian las referencias. Nunca ejecuta `git status`.

## Consecuencias
- Una lectura de la sala no bloquea ni hace salir al lanzador.
- La sala no escribe en el índice ni en el repositorio.
