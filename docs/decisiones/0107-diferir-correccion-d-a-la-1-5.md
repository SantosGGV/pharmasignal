# 0107 · La corrección de d (D7) se difiere a la 1.5

- Fecha: 2026-12-29 · Tarea: 1.4 · Estado: aceptada (decidida por el equipo), tomada por el arquitecto

## Contexto
La tabla 2x2 guarda `d` en d real − 1 (`prr_ror.py`, `analisis_geografico.py` y `medir_escalabilidad.py`), no en d real + 0,5. Es un fallo conocido de `docs/criterio.md`, con efecto medido: con `d` corregida, y también con N + 2 en χ², no cambia ninguna señal global ni de España.

El IC BCPNN usa conteos reales y no `d`, así que la 1.4 no lo necesita. La condición 7.2 del dictamen final de la 0.5 pedía que la 1.4 cambiara `d_corregida` y corrigiera la copia de `medir_escalabilidad.py`. El dictamen previo de la 1.4 (D7) traslada esa condición a la 1.5.

Fuente: [dictamen previo de la 1.4](../ciencia/2026-12-26_1.4-dictamen-previo.md), §5, D7.

## Opciones
- A) Corregir `d` en la 1.4, junto al IC. Descartada: la 1.4 dejaría de ser puramente aditiva, y H1 (no regresión a 1e-9) ya no daría la garantía de que no toca nada.
- B) Diferir la corrección a la 1.5, como escalón propio, medido aparte y antes de MGPS. Es la opción elegida.

## Decisión
La corrección de `d` pasa a la 1.5. La 1.4 no cambia `d` ni ninguna columna existente. Condiciones:
- Este ADR.
- `docs/criterio.md`, «Fallos conocidos»: destino 1.5 en la fila de `d`.
- `d_corregida` sigue en falso en el esperado.
- La 1.5 la hace como escalón propio, medido aparte, antes de MGPS y junto con la copia de `medir_escalabilidad.py`.

## Consecuencias
- Hasta la 1.5, el PRR y el χ² usan `d` real − 1, y `docs/criterio.md` lo dice.
- La 1.4 puede probar H1 sin excepciones por `d`.
- Si la 1.5 no llega, el fallo sigue documentado con su destino.
- Entrada de origen: [bitácora 2026-12-29, tarea 1.4](../bitacora/2026-12-29_1.4-bcpnn.md).
