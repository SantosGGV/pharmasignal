# 0090 · Los ids de las listas se comparan como cadena recortada, y los no válidos son fallo

- Fecha: 2026-12-11 · Tarea: 1.0 · Estado: aceptada (decidida por el equipo) · Agente: cientifico (dictamen previo, decisión D4)

## Contexto

Las listas de eliminados tienen espacios, tabuladores, terminadores `\r\n` y líneas vacías. Medido en raw: 37 líneas vacías y 17 de solo espacios; 40.123 líneas con `\r\n`; 1 id con tabulador al final; ningún id no numérico tras recortar. Los ids tienen 8 cifras (125.309 líneas) o 7 (472 líneas, 457 únicos). No hay ninguno de 15 cifras. El encargo hablaba de 468 ids de 7 cifras y 4 de 15, cifras que no se han podido reproducir con los ficheros actuales.

## Opciones

- Convertir a entero, o rellenar con ceros hasta 8 cifras.
- Comparar la cadena recortada, sin ceros.
- Descartar en silencio las líneas no numéricas, o guardarlas marcadas.

## Decisión

- Recortar espacios, tabuladores y `\r`. Descartar las líneas que quedan vacías, y contarlas.
- Comparar por cadena, sin ceros a la izquierda. El `caseid` de DEMO se recorta igual antes del anti-join.
- Un id no numérico o de más de 9 cifras (`[ingesta] eliminados_max_cifras`) se guarda con `valido = false` y `caseid` nulo. El control `deleted_id_invalido` es fallo y su predicción es 0.
- Los ids de 7 cifras son válidos. Hay 10.530 filas de DEMO con `caseid` de 7 cifras.

## Consecuencias

- Un id mal formado no se adivina ni se pierde en silencio: el control lo muestra.
- La discrepancia con el encargo (468 y 4 frente a 457 y 0 medidos) queda anotada y sin resolver. No se basa la regla en esas cifras.
