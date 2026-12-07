# 0070 · La medida de impacto de la sala es ABBA sobre una base aparte

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
Hay que medir si la sala altera el pipeline. Presupuesto: 2 % de CPU, entendido como 2 % de un núcleo.

## Opciones
- A. Una sola pasada sobre la base real. Descartada: el ruido es mayor y pisa la 0.6, que está en paralelo.
- B. Orden ABBA sobre una base aparte, con `--solo ingesta`, y consumo medido directamente. **Elegida.**

## Decisión
Opción B. El lanzador espera al candado antes de medir.

## Consecuencias
- Resultado: ver bitácora. Las cifras se anotan en la entrada de la 0.17 al cerrarla.
