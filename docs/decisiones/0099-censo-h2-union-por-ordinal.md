# 0099 · Censo de H2: unión por (`primaryid`, `drug_seq`) y ordinal dentro de la clave repetida (variante b)

- Fecha: 2026-12-25 · Tarea: 1.1 · Estado: aceptada (decidida por el equipo) · Agente: supervisor (arbitraje); propuesta y código del estadístico (fae95b7); confirmación del cientifico en [docs/ciencia/2026-12-25_1.1-anexo-c5.md](../ciencia/2026-12-25_1.1-anexo-c5.md)

## Contexto
La clave (`primaryid`, `drug_seq`) no es única en las filas PS de `plata/drug_curado`:
- dentro de un trimestre, 67.471 claves repetidas: 204.217 filas, de las que 136.746 sobran;
- entre trimestres, 144 apariciones de más;
- en total, 136.890 filas de más, desde 2021q4. El recuento es el mismo en las versiones 3 y 4.

Las filas repetidas son idénticas en `rxcui_pa`, `pa_origen`, `prod_ai_norm` y `drugname_norm`.

El censo de H2 (condición C5 del dictamen final) compara la unidad de principio activo de cada fila entre dos versiones. Con la clave repetida, no basta con unir por (`primaryid`, `drug_seq`).

## Opciones
- (a) Investigar antes el origen de las repetidas (ASCII de la FDA o curación) y regenerar `drug_curado`. **Descartada para esta tarea.** Obliga a otra ejecución de Spark para una medida que no lo necesita. Queda como hallazgo abierto de datos.
- (b) Unir por (clave, ordinal) dentro de la clave repetida, con dos condiciones de exactitud que el código comprueba. **Elegida.**
- (c) Quitar las repetidas y unir 1 a 1. Da las mismas transiciones con la condición 1, pero cambia el denominador de H1 y de P4 (8.867.613 filas PS; 8.772.490 con principio activo) y no gana exactitud. **Descartada.**
- (d) Unión de muchos a muchos por (`primaryid`, `drug_seq`). Una clave con k filas daría k × k filas, así que infla su volumen. **Incorrecta.**

## Decisión
Se elige (b). El censo une las filas de las dos versiones por (clave, ordinal).

Condiciones de exactitud. El código las comprueba. Si una falla, sale con código 2 y no escribe ni la hoja ni el JSON:
1. Dentro de cada versión y trimestre, las filas de una clave repetida son idénticas en `rxcui_pa`, `pa_origen`, `prod_ai_norm` y `drugname_norm`, con nulo igual a nulo.
2. Cada clave tiene el mismo número de filas en las dos versiones. La unión completa no deja filas sueltas.

Regla del trimestre. Una clave que aparece en dos trimestres se empareja dentro de su trimestre. El trimestre es un atributo de la fila y no cambia entre versiones. Las 144 apariciones no tienen que ser idénticas entre trimestres, porque no se emparejan entre sí.

Las nueve decisiones de detalle del estadístico quedan confirmadas por el científico en el anexo C5, §2.

Cota de la ponderación. En el peor caso, las 136.890 filas de más son correctas y salen del denominador:
- la cota principal baja del 99,567 % al 99,560 %;
- H1 (cobertura de filas PS con principio activo) baja del 98,927 % al 98,911 %.

Ni la elección entre (b) y (c) ni el origen de las repetidas cambian ninguna conclusión de la 1.1.

No afecta a las señales. `desproporcion.py` cuenta tríos distintos (`countDistinct("primaryid")`), así que las filas repetidas no inflan el 2x2. Solo pesan en las medidas por filas (H1, H2 y H6).

## Consecuencias
- El censo de H2 usa la variante (b) desde el commit fae95b7. Las cifras de la ejecución de C5 son las previstas en el anexo (ver la entrada de la bitácora).
- Hallazgo abierto de datos (variante a). Lo lleva ingeniero-datos y no bloquea la 1.1. Quedan tres preguntas, sin medir:
  1. Origen: ¿las repetidas desde 2021q4 vienen del ASCII de la FDA o de un cruce en la curación?
  2. Doble recuento en el tiempo: ¿`analisis_temporal.py` cuenta dos veces las 144 claves que aparecen en dos trimestres? El 2x2 no, porque cuenta `primaryid` distintos.
  3. Origen de las 2 filas PS de más (136.892 frente a 136.890). Pasa a C7.
- Menor, sin implementar: en próximas ejecuciones, el censo debería arrastrar solo las filas `misma_pa_otra_via` de una clave `prod_ai` juzgada error.
