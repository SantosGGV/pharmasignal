# 0093 · Una edad informada sin unidad queda sin convertir, y se cuenta

- Fecha: 2026-12-11 · Tarea: 1.0 · Estado: aceptada (decidida por el equipo) · Agente: cientifico (dictamen previo, decisión D6)

## Contexto

Hay filas de DEMO con `age` informada y `age_cod` nulo o sin unidad reconocible. En raw son 33 filas (medido el 11/12). Aparte, hay 4.454.667 filas con `age_cod` vacío y `age` vacía, que son nulos de verdad y no entran en este caso.

## Opciones

- **Dejar `age_years` nula** y contar las filas.
- **Imputar `YR`**, la unidad más frecuente (el 56 % de las filas crudas).

## Decisión

Se deja **nula** y se cuenta. Imputar `YR` asigna una edad en años a quien puede tener la edad en días o meses, y la mete en los estratos de edad. Una edad inventada es peor que una edad ausente. Es el mismo criterio que ya aplicaba el `otherwise(None)` de la curación.

Se añade el control `age_sin_unidad`, solo vigilado, con el recuento.

## Consecuencias

- Las 33 filas no recuperan edad. Esta decisión deja pendiente la cifra de recuperación con otra regla, si alguna vez se decide otra.
- Sin corrección en la 1.0. La edad sin unidad queda en `docs/criterio.md` como caso vigilado.
