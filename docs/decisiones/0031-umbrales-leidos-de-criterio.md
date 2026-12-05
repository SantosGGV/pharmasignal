# 0031 · Umbrales del esperado leídos de la tabla `criterio:valores`

- Fecha: 2026-11-29 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-11-29_0.5-referencia.md](../bitacora/2026-11-29_0.5-referencia.md)

## Contexto
El esperado usa umbrales (PRR, χ², casos mínimos, IC). Si se escriben a mano, pueden separarse de `config.toml` sin que nadie lo note.

## Opciones
- A. Leerlos de la tabla `criterio:valores` de `docs/criterio.md`. **Elegida.**
- B. Escribirlos en el código del esperado. Alternativa no registrada en las bitácoras.

## Decisión
`calcular_esperado.py` lee la tabla `criterio:valores`. `tests/test_criterio.py` falla si esa tabla y `config.toml` dejan de coincidir. `esperado.json` registra los umbrales de `[senal]` y `trimestres_recodificados`.

## Consecuencias
- Cambiar un umbral exige cambiar la tabla de `criterio.md`, que es la fuente, y pide su propia tarea.
- Si el umbral cambia en `config.toml` sin cambiar la tabla, `test_criterio.py` falla.
