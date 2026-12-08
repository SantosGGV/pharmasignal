# 0045 · Cada control se hace en la capa donde nace el cambio, y sin Spark

- Fecha: 2026-12-06 · Tarea: 0.6 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto (plan, nivel A)
- Entrada: [2026-12-06_0.6-controles.md](../bitacora/2026-12-06_0.6-controles.md), sección «Plan»

## Contexto
Cada cambio nace en una capa: la cabecera y las sumas, en raw; las filas y los nulos, en bronce; `age_cod`, en plata. Un control tiene que leer la capa donde nace. La prueba de referencia pide 18 GB de memoria para Spark (`memoria_min_gb`). Un control que solo lee no necesita un clúster.

## Opciones
- **A. Todo en Spark.** Descartada: pide la memoria de Spark para leer ficheros que se pueden recorrer por lotes.
- **B. Cada control en su capa.** **Elegida.** Raw con la biblioteca estándar. Bronce y plata con deltalake y pyarrow, por lotes y con tope de memoria.
- **C. Un solo lector para todo.** Descartada: no vería la capa donde nace cada cambio.

## Decisión
- **Raw:** solo biblioteca estándar. Línea como Hadoop, sumas sha256 y cabeceras (C2a y C3).
- **Bronce y plata:** deltalake y pyarrow por lotes. `filas_lote` = 1.000.000 y `memoria_gb` = 6 en `[controles]`.
- Ningún control escribe tablas. Lee versiones Delta fijadas y deja su JSON en `outputs/controles/`.

## Consecuencias
- Duraciones de las dos ejecuciones reales: 6:44 y 6:41. Picos de memoria: 2,74 GB y 2,44 GB (`time -v`).
- Ningún control cambia una cifra (H7 del dictamen previo: las versiones Delta no cambian).
