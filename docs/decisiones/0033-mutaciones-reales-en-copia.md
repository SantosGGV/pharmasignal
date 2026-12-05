# 0033 · Mutaciones reales sobre una copia temporal

- Fecha: 2026-11-29 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-11-29_0.5-referencia.md](../bitacora/2026-11-29_0.5-referencia.md) y [2026-12-05_0.5-referencia.md](../bitacora/2026-12-05_0.5-referencia.md)

## Contexto
La prueba tiene que demostrar que detecta un cambio real en el pipeline. Las mutaciones no pueden dejar cambios en el árbol de trabajo.

## Opciones
- A. Copiar `src/` y `config.toml` a una carpeta temporal, cambiar un texto exacto en la copia y lanzar el pipeline entero. **Elegida.**
- B. Cambiar el árbol de trabajo. Descartada: el plan exige que `git diff main -- src/ingesta src/curacion src/analisis` siga vacío.

## Decisión
`pytest tests/test_referencia_pipeline.py -q --referencia-mutaciones` aplica cada mutación en la copia. Falla si el texto no aparece exactamente una vez. Una mutación se considera detectada si el lanzador termina con 0 y cambian las cifras previstas del esperado. Una que no cambie nada es la puerta P5 (T2).

## Consecuencias
- Cuatro mutaciones reales: `prr_min` (1,99), `prr_min_mas` (2,01), `parentesis` y `d_corregida`. Detectadas 4 de 4.
- Cada una tardó entre 306 y 486 s (`prr_min_mas`, 485 s) y la memoria bajó entre 3,8 y 5,3 GB.
- Las mismas mutaciones en el modelo en pandas dan los mismos conteos (3, 3, 105 y 92) y las mismas rutas.
- Las ejecuciones mutadas comprueban que la base real no cambia (`real_antes == real_despues`).
