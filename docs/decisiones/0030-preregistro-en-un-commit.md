# 0030 · Preregistro amplio en un solo commit

- Fecha: 2026-11-29 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto (plan ajustado tras el dictamen previo)
- Entrada: [2026-11-29_0.5-referencia.md](../bitacora/2026-11-29_0.5-referencia.md)

## Contexto
El dictamen previo pidió preregistrar antes de ver datos. Las discrepancias que aparezcan después tienen que quedar a la vista.

## Opciones
Alternativas no registradas en las bitácoras. Se eligió un solo commit, `48c0f4b`, anterior al arnés (`fc5e9ee`) y a la primera ejecución.

## Decisión
Muestra, especificación, esperado, cálculo independiente y falsación van en el commit de preregistro `48c0f4b`. La primera ejecución de la prueba es el primer lanzamiento. Desde ese commit, cada cambio en la muestra o en los oráculos va en su propio commit «[0.5] Discrepancia Dn: …».

## Consecuencias
- `git diff 48c0f4b a845ce2` está vacío en la muestra, `esperado.json`, `calcular_esperado.py`, `calculo_independiente.py`, `generar_muestra.py` y `tests/test_referencia.py` (dictamen, F5).
- La ceguera del recálculo de metodo consta por el relato y no por un commit: sus cifras y la comparación van en el mismo commit (`95a144a`). Ya no se puede repetir a ciegas con esta muestra. Es una lección para las tareas 1.4, 1.5 y 1.6.
