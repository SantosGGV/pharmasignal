# 0088 · Un caso eliminado por la FDA sale en todas sus versiones y trimestres

- Fecha: 2026-12-11 · Tarea: 1.0 · Estado: aceptada (decidida por el equipo) · Agente: cientifico (dictamen previo, decisión D1)

## Contexto

La FDA publica cada trimestre una lista de casos que retira (duplicados, o retirados por el notificador o el titular). En los 24 trimestres de raw hay 125.781 líneas con id, 122.360 ids únicos y 3.419 ids que aparecen en más de una lista (medido en raw el 11/12, sin Spark). De los ids eliminados, 53.072 tienen al menos una fila en DEMO. Hay 33 `caseid` con un DEMO posterior al trimestre de su lista («reaparecidos»).

La pregunta es qué hacer con un `caseid` que aparece en la lista y también en filas de DEMO de otro trimestre.

## Opciones

- **A.** Excluir el `caseid` en todas sus versiones y trimestres, estén en la lista del trimestre que sea.
- **B.** Excluir solo las filas con trimestre menor o igual al de la lista.
- **C.** Excluir hasta la fecha de la lista y dejar las posteriores como «reaparecidas».

## Decisión

Se elige **A**. Un `caseid` identifica un caso y no se reasigna. Si una fila posterior lo lleva, lo más probable es un arrastre del titular que no actualizó el estado. Las opciones B y C suponen que la FDA pudo reabrir el caso, y no hay prueba de eso. Las listas son acumulativas: 3.419 ids repetidos en varias listas no indican reapertura.

Los 33 reaparecidos se excluyen igual. Se cuentan y se publican (control `eliminado_reaparecido`, solo vigilado). Se estudian con la semántica B solo como sensibilidad (hipótesis H7 del dictamen).

## Consecuencias

- Si la FDA reabriera un caso, la regla lo quitaría. La amenaza está acotada a 33 `caseid` sobre 53.072.
- Si H7 se falsa (la semántica B cambia alguna señal con al menos 20 casos), esta decisión se revisa con un ADR nuevo.
- H7 se falsó en el dictamen final del 13/12 (13 combinaciones cambian con la semántica B, 3 con `a` ≥ 20). La revisión está hecha y **se mantiene la semántica A**: [ADR 0095](0095-exclusion-total-tras-h7.md).
- La regla no cambia sin ADR. Impacto medido el 13/12: ver la bitácora.

Entrada: [2026-12-12_1.0-casos-eliminados.md](../bitacora/2026-12-12_1.0-casos-eliminados.md). Dictamen: [2026-12-11_1.0-dictamen-previo.md](../ciencia/2026-12-11_1.0-dictamen-previo.md).
