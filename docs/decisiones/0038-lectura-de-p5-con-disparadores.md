# 0038 · La lectura de la puerta P5 de la 0.5 se hace con disparadores objetivos

- Fecha: 2026-11-29 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-11-29_0.5-referencia.md](../bitacora/2026-11-29_0.5-referencia.md)

## Contexto
Si aparece una discrepancia o una mutación sin detectar, hay que decidir si el equipo para o sigue. Sin reglas escritas, la decisión dependería del momento.

## Opciones
Alternativas no registradas en las bitácoras. El plan del 27/11 no preveía puertas duras.

## Decisión
Ninguna puerta dura. Tres disparadores de P5:
- **T1.** Más de 5 discrepancias en la primera ejecución, o una discrepancia en oro sin explicar.
- **T2.** Una mutación real sin detectar, o huellas distintas en dos ejecuciones.
- **T3.** Tener que tocar código del pipeline o del lanzador, o un fichero de más de 1024 KB.

## Consecuencias
- Según las bitácoras del 04/12 y del 05/12, ningún disparador se dio. La primera ejecución tuvo cero discrepancias, las cuatro mutaciones se detectaron y las huellas fueron iguales.
