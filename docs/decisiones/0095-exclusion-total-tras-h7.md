# 0095 · Se mantiene la exclusión total de los reaparecidos (semántica A) aunque H7 se falsa

- Fecha: 2026-12-13 · Tarea: 1.0 · Estado: aceptada (decidida por el equipo) · Agente: cientifico (dictamen final, sección 6, decisión D1 revisada); redacción: documentador

## Contexto

El ADR [0088](0088-exclusion-caseid-todas-versiones.md) excluye un `caseid` eliminado en todas sus versiones y trimestres (semántica A). Ese ADR decía que, si la hipótesis H7 se falsaba, D1 se revisaba con un ADR nuevo.

H7 predecía que, con la semántica B (volver a meter los reaparecidos en los trimestres anteriores o iguales a su lista), ninguna señal con `a` ≥ 20 cambiaría. Los reaparecidos son 33 `caseid` con un DEMO posterior a su primera lista. Se midió con datos reales el 13/12/2026 (ejecución `20261213-c3571cdb`):

- Con la semántica B cambian 13 combinaciones de 859.315 (0,0015 %). Aparecen 4 combinaciones nuevas, y ninguna es señal.
- 3 de esas 13 tienen `a` ≥ 20: padcev – diabetes mellitus, trulicity – urine odour abnormal y veltassa – abdominal distension. La `a` máxima es 21.
- En esas 3, los reaparecidos no aportan casos a `a`. El PRR cruza 2,0 con un cambio menor de un 0,05 %, y el χ² (en torno a 10) no cambia de lado.
- Los 33 reaparecidos vienen de las listas de 2020Q2 a 2021Q3 (10, 7, 3, 3, 8 y 2 por trimestre). No hay ninguno en las 17 listas de 2021Q4 a 2025Q4.
- Según la FAQ 44 de la FDA, la FDA o los titulares eliminan casos por varios motivos, entre ellos la fusión de casos. Según las fechas del extracto y de la eliminación, pueden aparecer en el extracto. La FAQ no describe ninguna reapertura.

H7 queda falsada. Su criterio tenía un fallo de diseño: contaba volteos de una variable binaria sin banda de tolerancia. Ese criterio no se reescribe a posteriori.

## Opciones

- **A.** Mantener la exclusión total del ADR 0088: el `caseid` sale en todas sus versiones y trimestres, también los reaparecidos.
- **B.** Volver a meter los reaparecidos en los trimestres anteriores o iguales a su lista.
- **C.** Excluir hasta la fecha de la lista y dejar las filas posteriores como «reaparecidas».

## Decisión

Se elige **A**.

Motivos:

1. El efecto de B no es material. Cambia 13 de 859.315 combinaciones, sin una dirección clara. Las 3 con `a` ≥ 20 cambian por la fragilidad del umbral duro, no porque los reaparecidos aporten casos.
2. La FAQ 44 de la FDA no describe reaperturas. Un caso que reaparece tras su lista no tiene una explicación documentada en la FDA.
3. Que los 33 vengan de listas anteriores a 2021Q4 apunta a un artefacto del sistema antiguo o de la migración.
4. Equivocarse con A cuesta como mucho 33 casos de unos 8,73 millones. Equivocarse con B supone contar casos que la FDA retiró.

Los 33 reaparecidos siguen contados (control `eliminado_reaparecido`). La tabla con la semántica B queda publicada como análisis de sensibilidad.

Criterios futuros: los criterios preregistrados sobre volteos de señales llevan banda de tolerancia alrededor del umbral (tarea 1.4, 1.5 y 1.6).

## Consecuencias

- La regla no cambia. Se mantiene el ADR 0088 con esta revisión.
- Se revisa esta decisión si ocurre alguna de estas tres cosas:
  - La FDA documenta reaperturas de casos eliminados.
  - Aparece un reaparecido en listas posteriores a 2021Q4 (predicción F4 del dictamen final, tarea 3.1).
  - Las tareas 1.7 y 1.8 muestran `caseid` reutilizados (F1 del dictamen final).
- La amenaza está acotada a 33 `caseid` sobre 53.072 casos eliminados con DEMO.

Dictamen final: [2026-12-13_1.0-dictamen-final.md](../ciencia/2026-12-13_1.0-dictamen-final.md), secciones 6 y 8 (C1). Decisión previa: [0088](0088-exclusion-caseid-todas-versiones.md). Entrada: [2026-12-12_1.0-casos-eliminados.md](../bitacora/2026-12-12_1.0-casos-eliminados.md).
