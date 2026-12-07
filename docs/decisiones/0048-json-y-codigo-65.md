# 0048 · Salida en JSON completo y código 65 cuando un control falla

- Fecha: 2026-12-06 · Tarea: 0.6 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto (plan), con las condiciones C7 y C10 del cientifico
- Entrada: [2026-12-06_0.6-controles.md](../bitacora/2026-12-06_0.6-controles.md) · Dictamen previo, C7

## Contexto
El dictamen final no puede medir el margen entre ES, EU y el siguiente código, ni contar los de clase B, sin todas las evaluaciones. Y el lanzador tiene que distinguir un control fallido de un error de uso.

## Opciones
- **A. Solo hallazgos en consola.** Descartada: no deja traza de lo que se evaluó (C7).
- **B. JSON completo con todas las evaluaciones**, además de los hallazgos. **Elegida.**

## Decisión
- **Códigos de salida:** 0, sin fallos abiertos; 2, uso incorrecto o falta una entrada; 3, se pasa el tope de memoria; 65, falla un control y el pipeline no sigue; 75, el candado está ocupado.
- **JSON** en `outputs/controles/`, con: el commit, si había cambios sin confirmar, la fecha, el id de ejecución, la sección `[controles]` usada, el sha256 del fichero de sumas, las versiones Delta antes y después, todas las evaluaciones de `codigo_cambio`, `filas_cambio` y `nulos_cambio` (n, m, valores anteriores con su trimestre, y razón o diferencia), y los contadores por control (evaluados, pasan, sin historial, bajo el suelo, hallazgos y aceptados).

## Consecuencias
- La primera ejecución y la segunda tienen 5.615 evaluaciones idénticas, las mismas versiones Delta y el mismo sha256 de sumas. Solo cambian las aceptaciones.
- Un control fallido deja código 65 y el mensaje dirige al JSON y a la bitácora.
- La salida de los dos JSON reales se conserva con su sha256 en la bitácora.
