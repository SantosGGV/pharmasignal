# 0101 · España en FAERS es un subconjunto filtrado, coherente con la norma de la FDA (resultado de la 1.12)

- Fecha: 2026-12-26 · Tarea: 1.12 · Estado: aceptada (decidida por el equipo)
- Decidida por: cientifico, en el dictamen final de la 1.12 ([docs/ciencia/2026-12-26_1.12-dictamen-final.md](../ciencia/2026-12-26_1.12-dictamen-final.md)). La recoge el documentador.
- Complementa el [ADR 0004](0004-numerador-espanol.md). No lo sustituye.
- Cubre las decisiones D1 a D10 del plan. Plan en la [bitácora de la 1.12](../bitacora/2026-12-25_1.12-sesgo-espana.md), sección «Por qué». Dictamen previo: [docs/ciencia/2026-12-25_1.12-dictamen-previo.md](../ciencia/2026-12-25_1.12-dictamen-previo.md).

## Contexto
El ADR 0004 (18/10/2026) dice que España en FAERS es un subconjunto filtrado y que eso se mide en la 1.12. De fuera de EE. UU., la FDA solo exige a los fabricantes los casos graves e inesperados (21 CFR 314.80). Hasta la 1.12, esa frase no estaba medida. La 1.12 la midió sobre la base reconstruida con la 1.1 (ejecución `20261226-150b2408`). Hay que dejar escrito el resultado y las decisiones del plan.

## Opciones
- A. Dejar el ADR 0004 como está, sin el resultado. Descartada: la frase «se mide en la 1.12» quedaría sin cerrar.
- B. Sustituir el ADR 0004. Descartada: su decisión (sacar el numerador del EEE de EudraVigilance, tarea 2.10) sigue en pie, y el 0004 queda como registro de lo decidido el 18/10.
- C. Complementar el 0004 con un ADR nuevo que recoge el resultado y las decisiones D1 a D10. **Elegida.**

## Decisión
- **Resultado de la regla preregistrada: confirmado, coherente con la norma.** Se cumplen la precondición P0, las cinco reglas de «se confirma», M1 (país del suceso) y M2 (Puerto Rico como control negativo). No hay refutación: el límite superior de ES − US en graves es 53,58 pp, frente a un umbral de 10.
- **Cifras.** España, 74.803 casos. EE. UU., 5.446.043. Graves: 95,35 % frente a 41,93 %, diferencia 53,42 pp (IC95 de Newcombe, 53,26 a 53,58). `EXP`: 93,73 % frente a 34,97 %, diferencia 58,76 pp (58,58 a 58,93).
- **Texto que se usa:** «España en FAERS es un subconjunto filtrado, coherente con la norma de la FDA». Dice «coherente con», no «causado por». El patrón lo comparten los 40 países de fuera de EE. UU. con 5.000 casos o más, se mantiene con el país del suceso, y Puerto Rico se parece a EE. UU.
- **Decisiones del plan:**
  - D1: medición de solo lectura, sin Spark, con salida en `outputs/sesgo_pais.json`.
  - D2: el script va en `src/analisis/`. El dictamen previo no lo discute.
  - D3: definiciones confirmadas, con dos correcciones. El país del suceso (`occr_country`) decide el mecanismo, y PR, GU, VI, AS y MP son domésticos.
  - D4: el aviso no lleva cifras. Las cifras van en `docs/criterio.md`.
  - D5: sin claves nuevas. El JSON no contiene los umbrales de la regla. La aplica el dictamen final.
  - D6: A2 y R11 se miden y se avisan. La corrección de A2 va a la 1.6. Los casos que salen se miden sin tarea. Abrir una sería P5, y lo decide Santos.
  - D7: `pais_solo_espacios` pasa a la 3.1. Lo recoge el [ADR 0102](0102-pais-solo-espacios-a-3-1.md).
  - D8: el método es `docs/criterio.md`. Condición pendiente: el documento de la 1.11 (`docs/metodo_readus-pv.md`), cuando su rama esté en main.
  - D9: sin desglose por remitente. El agrupamiento por remitente no se mide.
  - D10: el JSON va versionado.
- **Lo que no dice el resultado.** No es causalidad: una señal no es una prueba de causalidad, y una tasa de notificación no es una incidencia. España en FAERS no es la farmacovigilancia española (FEDRA y EudraVigilance). Dentro del mismo fármaco (Mantel-Haenszel), la diferencia baja a 32,9 pp en graves. La mezcla de fármacos explica una parte. No se atribuye a la norma ninguna parte cuantificada.

## Consecuencias
- `docs/criterio.md`, «España y geografía», cambia la viñeta «Límite de la fuente» por el resultado, con cifras y versiones.
- Aviso sin cifras en la vista geográfica y en el pie del mapa, en español e inglés (CF2 de la 1.12).
- Si metodo encuentra un error que mueva una regla, el veredicto se reabre (dictamen final, sección 0).
- La línea «Método» de `CLAUDE.md` la cambia Santos, porque es un fichero protegido. El dictamen propone añadir «confirmado en la 1.12, coherente con la norma; ver `docs/criterio.md`».
- Para la 1.6, queda por decidir si la vista avisa de la diferencia de `occr_country` (R11).
- Cambiar la regla de la última versión, o la variable de país del Método, sería P4.
