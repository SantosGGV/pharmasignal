# 0109 · Candidatos a duplicado en una fase propia, con la base leída y fichas locales

- Fecha: 2026-12-31 · Tarea: 1.7 · Estado: aceptada (decidida por el equipo) · Agente que la tomó: arquitecto

## Contexto
La tarea 1.7 mide qué parte de los casos evaluables es una segunda copia, enviada por otro remitente, de un caso anterior. El dictamen previo del científico (2026-12-29, [enlace](../ciencia/2026-12-29_1.7-dictamen-previo.md)) fija las reglas, los topes y los estratos antes de ver ningún recuento. Esta decisión fija la forma de la tarea: de dónde se leen los datos, dónde va en el lanzador, cómo se cruzan los casos, cómo se eligen las fichas y cómo se publica. La medida no borra casos ni cambia tablas de señales (P4). Lo que mide son candidatos, no duplicados, hasta que haya etiquetas.

## Opciones
a) **Base de partida.** Elegida: leer la plata principal (`demo_curado` v10, `drug_curado` v7 y `reac_curado` v6, si nadie las ha regenerado) y escribir solo en `data/_base_1.7`. Descartadas: copiar o enlazar las tablas (el hook prohíbe escribir a mano tablas Delta, y los enlaces rompen `sello.relativa`) y reconstruirlas (caro y con otras versiones).

b) **Lugar en el lanzador.** Elegida: una fase propia, «duplicados», la última del lanzador. Descartada: meterla dentro de curación o de análisis, porque un código 4 cortaría el pipeline. En contra de la elegida: `todo` y `--desde` la ejecutan.

c) **Cruce.** Elegida: dos pasadas. La primera exige la misma fecha; la segunda admite de 1 a 7 días, con el sexo en la clave. El tope de bloque (1.000 casos) se cuenta sobre la clave literal del dictamen. El azar usa la misma función con desfases de 0, 182 y 357 días. Alternativa del dictamen previo, descartada: un representante por grupo. Cada sobrante casa directamente con su precedente.

d) **Fecha de inicio nula y casi-candidatos.** Elegida: una `init_fda_dt` nula va al final del orden y se cuenta. Los casi-candidatos de otro remitente siguen la misma regla de precedente. Alternativas: sin registrar en el encargo.

e) **Orden de las fichas.** Elegida: otra sal, `sha256(semilla|ficha|caseid)`, para que el orden no delate el estrato. Alternativa: sin registrar en el encargo. El dictamen previo usa `sha256("20261229|" + caseid)`.

f) **Herramienta de revisión.** Elegida: fichas en HTML local, con exportación a TSV. Alternativas: solo TSV, o una aplicación Streamlit.

g) **Etiquetas.** Elegida: etiquetas versionadas en `docs/ciencia/`, con solo la ficha, la etiqueta, el motivo y el sha256 de la muestra. Estimar exige que estén en HEAD. Alternativas: sin registrar en el encargo.

h) **Publicación antes de etiquetar.** Elegida: λ y los resultados por estrato no se publican antes de etiquetar. Solo se publican |E|, los bloques afectados y N1 + N2, como «candidatos». Alternativas: sin registrar en el encargo.

## Decisión
Se adoptan las opciones a) a h) tal como están en Opciones. Las reglas, topes, palabras del remitente, lista del EEE, desplazamientos y semilla van en `config.toml`, con commit antes de la primera ejecución con datos (condición 1 del dictamen previo).

## Consecuencias
- La tarea no escribe en las tablas de señales ni en el criterio.
- Hasta que haya etiquetas, la palabra es «candidatos». No se escribe «duplicados» ni se publica una tasa T.
- λ y los resultados por estrato quedan sin publicar hasta etiquetar. Las 200 etiquetas son de Santos; ningún agente etiqueta.
- Las fichas se revisan en local. Las etiquetas se versionan en `docs/ciencia/` y su muestra se identifica por sha256.
- Si el orden de las fichas o la sal cambian después de ver datos, se registra en el dictamen final.
