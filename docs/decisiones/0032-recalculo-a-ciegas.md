# 0032 · Recálculo a ciegas con suposiciones declaradas

- Fecha: 2026-11-29 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-11-29_0.5-referencia.md](../bitacora/2026-11-29_0.5-referencia.md) y [2026-12-04_0.5-referencia.md](../bitacora/2026-12-04_0.5-referencia.md)

## Contexto
El oráculo y el modelo los escribe el mismo agente. El dictamen previo pidió que alguien distinto calculara sin ver el esperado.

## Opciones
Alternativas no registradas en las bitácoras. Se eligió un cálculo a ciegas de metodo, antes de ejecutar nada sobre la muestra.

## Decisión
metodo lee solo `docs/criterio.md` y `tests/referencia/muestra/**`. Calcula N, las combinaciones con a ≥ 3, las filas de S2, S4 y S6, el caso ES → EU y la fusión de variantes. Declara sus suposiciones y sus cifras van a la bitácora antes de comparar.

## Consecuencias
- Resultado del 04/12: N, las 14 combinaciones, los cuatro totales y 13 de 14 filas coinciden.
- ALFA no coincide con el esperado: el recálculo usa una de sus ocho variantes de normalización. Es un hueco de `criterio.md`, no un error del esperado. Se corrige con la sección «Prueba de referencia» de `criterio.md`.
- Ver la decisión 0030 sobre la ceguera ya gastada.
