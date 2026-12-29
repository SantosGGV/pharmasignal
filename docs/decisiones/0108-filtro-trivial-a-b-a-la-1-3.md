# 0108 · El filtro a + b ≥ 200 sobre valores corregidos se corrige en la 1.3

- Fecha: 2026-12-29 · Tarea: 1.4 · Estado: aceptada (decidida por el equipo), tomada por el arquitecto

## Contexto
El filtro de señales triviales exige `a + b ≥ 200` sobre valores corregidos. Equivale a 199 reportes reales del fármaco. Con el efecto medido en `docs/criterio.md`: 227 combinaciones tienen 199 reportes; 186 son señal y 183 de ellas pasan también `c ≥ 100`.

El filtro solo afecta a la casilla «Ocultar señales triviales» y al listado de consola. No afecta ni a `es_senal` ni al IC BCPNN.

Fuente: [dictamen previo de la 1.4](../ciencia/2026-12-26_1.4-dictamen-previo.md), §5, D8.

## Opciones
- A) Corregir el filtro en la 1.4, junto al IC. Descartada en el dictamen: el IC no lo necesita y la 1.4 se limita a añadir columnas.
- B) Diferir la corrección a la 1.3, con su ADR. Es la opción elegida.

## Decisión
La corrección de `a + b ≥ 200` pasa a la 1.3. La 1.4 no lo cambia. Condiciones:
- Este ADR.
- Destino 1.3 en la fila de `docs/criterio.md`, «Fallos conocidos» (ya recogido).

## Consecuencias
- Hasta la 1.3, la casilla y el listado de consola siguen con 199 reportes reales.
- Ningún cambio en `es_senal` ni en el IC.
- Entrada de origen: [bitácora 2026-12-29, tarea 1.4](../bitacora/2026-12-29_1.4-bcpnn.md).
