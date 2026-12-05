# 0029 · Esperado calculado a mano con aritmética exacta, más huella de `foto_tabla`

- Fecha: 2026-11-27 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto (el uso de `Fraction` y `Decimal` lo fijó el arquitecto como D3, el 29/11)
- Entrada: [2026-11-27_0.5-referencia.md](../bitacora/2026-11-27_0.5-referencia.md) y [2026-11-29_0.5-referencia.md](../bitacora/2026-11-29_0.5-referencia.md)

## Contexto
La prueba necesita un oráculo que no salga del pipeline y cifras exactas para comparar. Además, hace falta una foto de todas las tablas para detectar cambios en bronce y plata.

## Opciones
- A. Esperado calculado a mano en `tests/referencia/calcular_esperado.py`, con `Fraction` en conteos, PRR, ROR y χ², y `Decimal` a 50 cifras en el IC. Más la huella de `foto_tabla`. **Elegida.**
- B. Solo la huella de `foto_tabla`. No está registrada como opción en las bitácoras. El dictamen final la describe como *golden master*: protege del cambio, no del error.

## Decisión
- `calcular_esperado.py` usa solo biblioteca estándar. Lee la muestra, aplica la especificación de plata del LEEME y la fórmula de `criterio.md`. Pasa a float solo al escribir `esperado.json`.
- `tests/referencia/huella.json` guarda `foto_tabla` sin `version` ni `sello`. Se compara con `comparar_fotos`. Nunca se sobrescribe sola: con `--huella-nueva <ruta>` se escribe fuera del repositorio.

## Consecuencias
- Las cifras del esperado se pueden comprobar a mano con `Fraction`. El recálculo a mano de la sección 6 del dictamen final coincide con `esperado.json` hasta la sexta decimal.
- Regenerar la huella para volver a verde no está permitido sin cambiar la especificación. El esperado no sale del pipeline.
- Un cambio de cifras pide su tarea, con la huella regenerada en el mismo commit.
