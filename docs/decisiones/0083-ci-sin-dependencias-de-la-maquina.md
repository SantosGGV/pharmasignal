# 0083 · Las pruebas no dependen de la máquina de Santos, y Spark escribe dentro del sandbox

- Fecha: 2026-12-10 · Tarea: 0.16 (arreglo del CI) · Estado: aceptada (decidida por el equipo)

## Contexto
El CI del push de la 0.16 falló en «Ejecutar las pruebas» y en local pasaban. 28 pruebas del modo
`--auto` de `tests/test_integrar.py` copiaban el binario real de gitleaks a su escenario, y el
runner de GitHub no lo tiene. Además, dentro del sandbox de bubblewrap, `/tmp` y `~/.ivy2.5.2` son
de solo lectura: las sesiones de Spark de las pruebas y del pipeline no arrancaban, y pre-commit
(pruebas y prueba de referencia) no podía pasar. Sin eso el modo autónomo no puede hacer commit.

## Opciones
1. gitleaks: (a) instalarlo en el CI; (b) saltar las 28 pruebas si falta; (c) un sustituto que no
   detecta nada para las pruebas de la lógica de `integrar.sh`, y saltar con motivo solo la que
   comprueba la detección real de un secreto.
2. Temporal de Spark: (a) `.config("spark.local.dir")` en cada script; (b) variables de entorno
   (`SPARK_SUBMIT_OPTS` con `java.io.tmpdir` e `ivy.home`, `SPARK_LOCAL_DIRS` y `TMPDIR`) que pone
   el lanzador a cada script y `conftest.py` a las pruebas; (c) abrir `/tmp` en el sandbox.
3. Paquete de Delta dentro del sandbox: (a) pasar a la JVM el proxy del sandbox, con credenciales;
   (b) sembrar una vez la caché de Ivy nueva con la de `~/.ivy2.5.2`.

## Decisión
1c, con 1a aceptada por Santos como tarea aparte (instalar un binario fuera de los bloqueos es
puerta). 2b: un solo sitio (`config.entorno_spark()`), rutas en `[lanzador] temporal` e `ivy`;
la opción 2a no basta porque spark-submit crea su temporal antes de leer la configuración de la
sesión, y 2c ensancha el sandbox. 3b: las credenciales del proxy no van en la línea de órdenes de
la JVM ni en los logs.

## Consecuencias
- El CI corre las 28 pruebas; `test_auto_secreto` se salta en el CI hasta que se instale gitleaks.
- La temporal y la caché de Ivy viven en `~/.cache/pharmasignal/` (tmp e ivy). La primera
  ejecución fuera del sandbox en una máquina nueva descarga Delta de Maven en la caché nueva;
  dentro del sandbox, la caché tiene que estar sembrada.
- El control de espacio del lanzador mide el disco de la temporal configurada, no el de `/tmp`.
- Queda abierta la lectura de la lista de términos desde el sandbox (ver la bitácora).
