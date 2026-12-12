# 0088 · Quitar los casos eliminados antes de deduplicar DEMO

- Fecha: 2026-12-11 · Tarea: 1.0 · Estado: aceptada (decidida por el equipo) · Agente: cientifico (dictamen previo, decisión D2)

## Contexto

`curar_demo.py` deja una fila por caso quedándose con la última versión (`caseversion`). La 1.0 quita además los casos eliminados por la FDA. Falta decidir en qué orden se hacen las dos cosas.

## Opciones

- **Antes de deduplicar.** Anti-join por `caseid` sobre el DEMO de bronce, y después la deduplicación.
- **Después de deduplicar.** Deduplicar primero y quitar los eliminados sobre el resultado.

Con la semántica de la ADR 0087 los dos órdenes dan el mismo conjunto de casos.

## Decisión

Se filtra **antes**. La exclusión también se aplica a las tablas hijas curadas (DRUG, REAC, OUTC, INDI, THER y RPSR), por `primaryid` de los casos que quedan en `demo_curado`.

Motivos:
- Quedan recuentos limpios de filas y de casos que salen (`n_filas_eliminadas` y `n_casos_eliminados`). Después de deduplicar no se sabría cuántas filas se quitaron.
- El desempate de la ADR 0093 no se gasta en casos que no van a salir.
- Si algún día se cambiara a una semántica B, la deduplicación posterior respetaría la última versión permitida.

## Consecuencias

- `curar_demo.py` lee la tabla `deleted` de bronce (ADR 0089).
- Las tablas hijas deben filtrarse por los `primaryid` que quedan. Esto es una condición de aceptación (A3 del dictamen), y la comprobación de su cumplimiento en datos reales está pendiente.
