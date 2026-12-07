# 0044 · Los controles van como primer script de `validacion`, y no en una fase nueva

- Fecha: 2026-12-06 · Tarea: 0.6 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto (plan, nivel A)
- Entrada: [2026-12-06_0.6-controles.md](../bitacora/2026-12-06_0.6-controles.md), sección «Plan»

## Contexto
Los controles tienen que parar el pipeline antes de que se calcule ninguna cifra de oro. El lanzador ya tiene fases declaradas en `config.toml` (ADR 0008).

## Opciones
- **A. Fase nueva `controles`** antes de `validacion`. Descartada: añade una fase y un orden más que mantener, y `validacion` ya es el lugar de las comprobaciones previas.
- **B. Primer script de `validacion`.** **Elegida.** `controles_trimestre.py` va antes de `validar_curacion.py`.
- **C. Fuera del lanzador, a mano.** Descartada: un control que nadie lanza no para nada.

## Decisión
`controles_trimestre.py` es el primer script de la fase `validacion`. Si un control falla, sale con código 65 y el lanzador no ejecuta `validar_curacion.py` ni las fases siguientes (ver [ADR 0048](0048-json-y-codigo-65.md)).

## Consecuencias
- `--desde analisis` y `--solo analisis` siguen saltándose la fase `validacion`. Es el T7 de `criterio.md`, con destino 3.2 (R7).
- El script va en `[[referencia.fuera]]` con su motivo ([ADR 0052](0052-controles-fuera-de-la-referencia.md)).
