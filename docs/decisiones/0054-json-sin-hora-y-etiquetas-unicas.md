# 0054 · El JSON no lleva la hora del día, y cada valor tiene una etiqueta única

- Fecha: 2026-12-07 · Tarea: 0.6 · Estado: aceptada (decidida por el equipo)
- Decidida por: seguridad y metodo (revisiones del 07/12)
- Entrada: [2026-12-06_0.6-controles.md](../bitacora/2026-12-06_0.6-controles.md), sección «Sesión del 07/12»

## Contexto
La primera ejecución escribió el JSON con la hora en el nombre. La bitácora es pública y la regla de horas no deja escribir horas del día. Además, un valor se muestra en los hallazgos con una etiqueta: si la etiqueta se corta o se escapa, dos valores distintos pueden salir con el mismo texto.

## Opciones
- **A. Dejar la hora en el nombre.** Descartada: va contra la regla de horas de la bitácora pública.
- **B. Nombre con fecha, id de ejecución y contador de dos cifras, sin hora.** **Elegida.**
- **C. Etiqueta tal cual, sin corte.** Descartada: un valor largo rompería la consola y el texto.

## Decisión
- **Nombre del JSON:** `controles_<id>.json` si hay id del lanzador; si no, `controles_manual-AAAAMMDD-NN.json`, con `NN` un contador de dos cifras. Con `_sin-aceptados` cuando se usa esa opción.
- **Etiquetas:** cada código se escapa, se corta a 60 caracteres (`MAX_ETIQUETA`) y es único por valor.

## Consecuencias
- Los dos JSON de la primera ejecución real tienen la hora en el nombre. Están referenciados por su sha256 en la bitácora, y no se renombran.
- La ejecución de CF2 sale con el nombre nuevo.
