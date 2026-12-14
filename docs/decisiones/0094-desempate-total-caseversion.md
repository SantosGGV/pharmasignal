# 0094 · El desempate de la deduplicación es total: versión, trimestre, `primaryid` y hash de la fila

- Fecha: 2026-12-11 · Tarea: 1.0 · Estado: aceptada (decidida por el equipo) · Agente: cientifico (dictamen previo, decisión D7)

## Contexto

La deduplicación de DEMO se queda con la versión más alta de cada caso. Hasta la 1.0, el orden era `caseversion` descendente y luego `primaryid` descendente. Medido en raw: 144 casos con empate en la `caseversion` máxima. En los 144, el `primaryid` es el mismo y los dos registros están en trimestres distintos. Por eso el segundo criterio no desempata y el resultado podía depender del orden de lectura.

## Opciones

- **Trimestre más reciente.** Es el criterio ya escrito en el comentario de `curar_demo.py` («la fila de la carga más reciente») y el que sigue la FDA, donde el envío posterior sustituye al anterior.
- **Trimestre más antiguo.** No tiene justificación y deja fuera las correcciones.

## Decisión

Orden total, todo descendente: `caseversion` (entero), `trimestre`, `primaryid` (entero) y, como último recurso, `sha2` de todas las columnas de la fila.

- El `trimestre` resuelve los 144 empates medidos.
- El hash garantiza que ninguna ejecución depende del orden de las particiones, aunque aparezca un empate dentro de un mismo trimestre.

## Consecuencias

- Riesgo abierto: como el `primaryid` coincide en los dos trimestres, las tablas hijas (DRUG, REAC, OUTC, INDI, THER y RPSR) tienen filas de los dos. Medido en raw: unas 1.101 filas de DRUG, 477 de REAC, 137 de OUTC, 560 de INDI, 176 de THER y 58 de RPSR (cifras aproximadas del fallo conocido en `docs/criterio.md`). Los análisis cuentan reportes distintos, así que `a`, `b`, `c` y N no cambian por esto. Se trata en las tareas 1.7 y 1.8. No se decide aquí.
- Las cifras del empate en datos reales están sin medir.
