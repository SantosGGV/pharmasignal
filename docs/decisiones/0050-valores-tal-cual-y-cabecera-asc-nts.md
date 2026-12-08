# 0050 · Valores tal cual, y cabecera esperada transcrita de ASC_NTS con la regla de caja de la adenda C3

- Fecha: 2026-12-06 · Tarea: 0.6 · Estado: aceptada (decidida por el equipo)
- Decidida por: cientifico (adenda C3 del dictamen previo) y arquitecto (aplicación en `config.toml`)
- Entrada: [2026-12-06_0.6-controles.md](../bitacora/2026-12-06_0.6-controles.md) · Adenda: [dictamen previo, adenda C3](../ciencia/2026-12-06_0.6-dictamen-previo.md)

## Contexto
La cabecera esperada de cada tabla tiene que salir de la especificación de la FDA (C3), no de los `.txt`, porque copiarla de ellos hace la prueba circular (T4). Pero `ASC_NTS` no basta: escribe los nombres en mayúsculas sin decir la caja de los ficheros, se contradice en dos nombres y tiene dos artefactos de extracción del PDF.

## Opciones
- **A. Copiar la cabecera de los `.txt`.** Descartada: es circular.
- **B. Transcribir del PDF en mayúsculas.** Descartada: no dice cómo van en los ficheros.
- **C. Regla de la adenda.** **Elegida.** Nombres y orden de la tabla de elementos de datos de ASC_NTS 2025q4, en minúsculas. Para los dos nombres con dos variantes, se toma la que coincide con la muestra de la 0.5 (`i_f_code` y `cum_dose_unit`). `role_cod` va en un solo campo y `e_sub` entre `sex` y `wt`.

## Decisión
- **Valores tal cual** (C2e): en `pais_cambio` y `age_cod` no se aplica `trim` ni `upper`. La comparación de `age_cod` es la misma igualdad exacta de `curar_demo.py`.
- **Cabecera:** la comparación es exacta, distingue mayúsculas y no incluye el terminador. Un BOM, una mayúscula, un espacio o un `$` final cuentan como diferencia.
- **Lista cerrada de puntos dudosos**, con sus dos variantes, en el comentario de `[controles.cabeceras]`: la caja, `i_f_cod` o `i_f_code`, `cum_dose_unit` o `cum_dos_unit`, `role_cod` partido y la posición de `e_sub`. Después del paso 6 no se añade nada a la lista.
- Una diferencia es **clase C** (error de transcripción, se corrige con una prueba y se anotan las dos ejecuciones) solo si está en uno de los cinco puntos y aparece igual en los 24 trimestres. Cualquier otra diferencia es un hallazgo real.

## Consecuencias
- Resultado de la primera ejecución: 168 de 168 cabeceras coinciden. No hubo ninguna corrección de clase C.
- Para DEMO, DRUG y REAC, H2 es un control positivo conocido, porque la muestra tiene dos de sus trimestres. Para OUTC, INDI, THER y RPSR, la predicción real son los 22 trimestres fuera de la muestra.
- La independencia es parcial (T4): la especificación determina los nombres y el orden, pero no la caja. Queda dicho en el dictamen final.
