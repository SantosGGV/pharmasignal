# 0102 · `pais_solo_espacios` pasa de la 1.12 a la 3.1, sin reescribir el ADR 0035

- Fecha: 2026-12-26 · Tarea: 1.12 · Estado: aceptada (decidida por el equipo)
- Decidida por: cientifico. Es la decisión D7 del dictamen previo ([docs/ciencia/2026-12-25_1.12-dictamen-previo.md](../ciencia/2026-12-25_1.12-dictamen-previo.md), 25/12/2026), confirmada en el dictamen final ([docs/ciencia/2026-12-26_1.12-dictamen-final.md](../ciencia/2026-12-26_1.12-dictamen-final.md), 26/12/2026).
- Actualiza el [ADR 0035](0035-fallos-fijados.md), que fijó el destino en la 1.12. El 0035 no se reescribe.

## Contexto
Un `reporter_country` de solo espacios queda como `""` y acaba en el nivel `NACIONAL`, no en `NO_ESPECIFICADO` (`curar_demo.py`, línea 108; `curar_geografia.py`, líneas 78 a 86). El ADR 0035 lo fijó en el esperado de la prueba de referencia, con destino 1.12. La 1.12 lo midió: 0 casos en la población de `plata/demo_geo` v5. Hoy no afecta a ninguna cifra. Solo puede aparecer con trimestres nuevos, que llegan con la 3.1.

## Opciones
- A. Corregirlo en la 1.12. Descartada: obligaría a tocar la curación, la huella y Spark, en una tarea de medición.
- B. Dejar el destino en la 1.12 y cerrarla sin corregirlo. Descartada: el destino sería falso.
- C. Pasarlo a la 3.1, con dos condiciones antes de cargar el primer trimestre nuevo. **Elegida.**

## Decisión
- **Destino: 3.1**, antes de cargar el primer trimestre nuevo.
- **Condiciones:**
  1. La 1.12 cuenta los `reporter_country` = `""` de la población y los informa aparte. Si hay alguno, no entra en el rango fuera de EE. UU. Resultado: 0.
  2. La 3.1 corrige la regla o añade un control que falle, antes de cargar el primer trimestre nuevo (2026q1, según `docs/criterio.md`).
  3. La fila de `docs/criterio.md` cambia su destino. Su inicio no cambia, porque es el texto que enlaza la prueba de `fallos_fijados` con la fila.

## Consecuencias
- La fila «Un `reporter_country` de solo espacios…» de «Fallos conocidos» cambia el efecto medido y el destino.
- Sin comprobar: si alguna prueba fija el destino escrito en la fila. La prueba del ADR 0035 mira solo el inicio de la fila.
- La 3.1 hereda la tarea F3 del dictamen final.
