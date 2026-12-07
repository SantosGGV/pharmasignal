# 0043 · Las aceptaciones de los controles se escriben como tupla exacta, con clase y evidencia

- Fecha: 2026-12-07 · Tarea: 0.6 · Estado: aceptada (decidida por el equipo)
- Decidida por: cientifico (clasificación de los hallazgos) y arquitecto (entradas en `config.toml`)
- Entrada: [2026-12-06_0.6-controles.md](../bitacora/2026-12-06_0.6-controles.md) · Hallazgos: [2026-12-07_0.6-hallazgos.md](../ciencia/2026-12-07_0.6-hallazgos.md) (§3 a §6)

## Contexto
La primera ejecución de los controles, con `--sin-aceptados`, dio código 65 y 76 fallos. Hacía falta aceptarlos sin que una aceptación tapara otro cambio: otro trimestre, otro sentido, otro código o una columna distinta.

## Opciones
- **A. Comodines** (todos los países del EEE en 2025q3). Descartada: taparía cualquier otro cambio de ese trimestre (T6 del dictamen previo).
- **B. Aceptar un código sin trimestres.** Descartada: un cambio nuevo del mismo código en 2026 quedaría aceptado sin verse.
- **C. Tupla exacta** (control, tabla, columna, código, trimestres, sentido), con clase, motivo, evidencia y referencia. **Elegida.**

## Decisión
- Hay 28 entradas `[[controles.aceptados]]` en `config.toml`. Cubren 76 fallos:
  - **A1**: el EEE pasa a `EU`. 23 entradas (22 países y `EU`), 46 fallos.
  - **A2**: fin de un episodio de codificación de un remitente. 1 entrada, 3 fallos.
  - **B1 a B3**: volumen real sin cambio de codificación (PR, RS e IS). 3 entradas, 3 fallos.
  - **K1**: `HR` en `age_cod`, fallo conocido. 1 entrada con 24 trimestres, 24 fallos.
- Clases del dictamen previo: **A**, cambio de codificación o de estructura; **B**, cambio de volumen sin cambio de codificación; **C**, error del control; **D**, sin explicación. Ningún hallazgo es de clase C ni D.
- **Regla de evidencia.** Cada entrada lleva en `evidencia` los valores n y m de cada trimestre, tal cual en el JSON, el sha256 del JSON de la ejecución y la consulta que lo respalda. En `referencia` van el fichero de hallazgos, el apartado de la clase y `criterio.md`.
- **Trimestres explícitos.** No hay comodines. Un trimestre nuevo no se acepta antes de la ejecución sin `--sin-aceptados`. 2026q1 se añade en la 3.1.

## Consecuencias
- Medido el 07/12: sin aceptaciones, código 65 con 76 fallos abiertos. Con ellas, código 0, 76 aceptados, 0 abiertos, 22 avisos y 0 `aceptacion_sin_uso`.
- La clasificación de A2 y de B se hizo después de ver los datos, con una prueba agregada. Por eso el umbral de país queda sin validar hasta la 3.1 (ver `criterio.md`, «Controles por trimestre»).
- La 1.0 corrige `HR`. Entonces la entrada de K1 dará `aceptacion_sin_uso` y se quita en el mismo commit.
