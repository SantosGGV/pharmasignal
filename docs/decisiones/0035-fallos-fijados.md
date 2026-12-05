# 0035 · Fallos conocidos deterministas fijados en el esperado, con fila y destino

- Fecha: 2026-11-29 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto (decisión 7 del plan del 27/11; D6 y D7 del 29/11)
- Entrada: [2026-11-27_0.5-referencia.md](../bitacora/2026-11-27_0.5-referencia.md) y [2026-11-29_0.5-referencia.md](../bitacora/2026-11-29_0.5-referencia.md)

## Contexto
La curación tiene comportamientos no deseados que ya existen en el código. Si la prueba no los fija, cualquier cambio en ellos se vería como una discrepancia sin explicar. Pero fijar un fallo que no es determinista daría una prueba inestable.

## Opciones
- A. Fijar los fallos deterministas en `fallos_fijados` del esperado, enlazados por el inicio literal de su fila en «Fallos conocidos» de `criterio.md`. **Elegida.**
- B. No fijar un fallo no determinista. Es el caso del empate de `caseversion`: la fila que queda puede cambiar entre ejecuciones. Se descarta fijarlo.

## Decisión
- Se fijan cinco fallos: `d_menos_1` (destino 1.4), `drugname_espacio_final` y `puntuacion_final` (1.1), `pais_solo_espacios` (1.12) y `age_cod_sin_normalizar` (0.6).
- Cada fallo tiene su fila en «Fallos conocidos». Un fallo nuevo tiene un destino en una tarea de la hoja, o «sin destino» propuesto en el Cierre (D7).

## Consecuencias
- `test_cada_fallo_fijado_tiene_su_fila_en_criterio` comprueba el enlace.
- Cuando una tarea corrige un fallo, cambia el esperado en el mismo commit. Por ejemplo, la 1.4 pone `d_corregida` a verdadero.
