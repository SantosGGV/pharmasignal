# 0091 · La edad en horas (`HR`) se divide entre 8760, en `config.toml`

- Fecha: 2026-12-11 · Tarea: 1.0 · Estado: aceptada (decidida por el equipo) · Agente: cientifico (dictamen previo, decisión D5)

## Contexto

Hasta la 1.0, `age_cod` = `HR` no se convertía y dejaba la edad nula. Medido el 05/12 en raw: 208 casos con `HR` y edad nula. La unidad de horas necesita un divisor para pasar a años.

## Opciones

- **8760** (365 días), como ya usa `DY / 365`.
- **8766** (365,25 días).

## Decisión

Se elige **8760**. La diferencia entre las dos opciones es del 0,07 %. Para una edad de horas (por ejemplo, un neonato de pocas horas), la diferencia es del orden de 1e-7 años y no cambia la comprobación 0–120 ni ninguna agrupación por edad. 8766 obligaría a justificar otro número y rompería la coherencia con `DY/365`, `WK/52` y `MON/12`.

El valor va a `config.toml`, sección `[curacion]`, clave `horas_por_anio = 8760`, y se expone como `config.CURACION_HORAS_POR_ANIO`. `HR` entra en los `age_cod` normalizados del control de la 0.6.

## Consecuencias

- Los 208 casos con `HR` pasan a tener edad en años. El número real en los datos de hoy está sin medir.
- Los divisores de `DY`, `WK` y `MON` siguen a mano en `curar_demo.py`. Se anota como deuda sin tarea asignada (`docs/criterio.md`, fallos conocidos).
- La prueba de referencia tiene una mutación con 8766 (`horas_8766`) que debe detectarse.
