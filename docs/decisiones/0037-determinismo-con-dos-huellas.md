# 0037 · Determinismo comprobado con dos huellas del mismo commit

- Fecha: 2026-11-29 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-11-29_0.5-referencia.md](../bitacora/2026-11-29_0.5-referencia.md) y [2026-12-04_0.5-referencia.md](../bitacora/2026-12-04_0.5-referencia.md)

## Contexto
La huella tiene que ser la misma si el código no cambia. Si no lo es, la prueba de cifras no sirve como oráculo.

## Opciones
Alternativas no registradas en las bitácoras.

## Decisión
Se lanzan dos ejecuciones del mismo commit. Las dos huellas deben ser iguales. La primera se escribe fuera del repositorio con `--huella-nueva`, y la huella aceptada pasa a `tests/referencia/huella.json`.

## Consecuencias
- Resultado del 04/12: las dos huellas son idénticas byte a byte (sha256 `4ff0a0a3…`, 30.126 bytes). La segunda ejecución tardó 302,9 s y bajó la memoria 5,2 GB.
- La comprobación cubre el mismo entorno. Un cambio de JDK, de Spark o de sistema no lo dispara el hook, aunque la huella cambiaría en la siguiente ejecución.
