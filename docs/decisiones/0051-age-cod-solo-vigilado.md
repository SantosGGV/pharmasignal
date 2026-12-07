# 0051 · `age_cod` se vigila, pero no se corrige en la 0.6

- Fecha: 2026-12-06 · Tarea: 0.6 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto (plan) y cientifico (R1 y §7 del dictamen previo)
- Entrada: [2026-12-06_0.6-controles.md](../bitacora/2026-12-06_0.6-controles.md) · Hallazgos, K1: [2026-12-07_0.6-hallazgos.md](../ciencia/2026-12-07_0.6-hallazgos.md)

## Contexto
`HR` (hora) es un código válido de FAERS según ASC_NTS, y `curar_demo.py` no lo convierte a años. Hay 208 casos en `plata/demo_curado` (versión 9), en los 24 trimestres. Corregirlo cambia la plata y las edades, y por tanto las cifras. La 0.6 no cambia ninguna cifra (C10).

## Opciones
- **A. Corregir en la 0.6.** Descartada: cambia la curación y las cifras.
- **B. Vigilar con un control y aceptar K1 hasta la 1.0.** **Elegida.**
- **C. Quitar el control.** Descartada: no se vigilaría nada nuevo.

## Decisión
- El control `age_cod_sin_normalizar` (fallo) avisa de cualquier `age_cod` no nulo fuera de `YR`, `DEC`, `MON`, `WK` y `DY`. La lista se llama «normalizados», no «desconocidos» (R1).
- `HR` tiene una entrada de aceptación de clase A (K1) con los 24 trimestres explícitos.
- En `criterio.md`, la fila de `age_cod` pasa a «control con la 0.6», con la corrección propuesta con la 1.0.

## Consecuencias
- En la 1.0, la entrada de K1 dará `aceptacion_sin_uso` cuando se corrija `HR`, y se quita en el mismo commit.
- R6 (las edades con `age_cod` nulo también se quedan sin edad) va a la 1.0.
