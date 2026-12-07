# 0049 · Preregistro de umbrales y orden fijo de la primera ejecución real

- Fecha: 2026-12-06 · Tarea: 0.6 · Estado: aceptada (decidida por el equipo)
- Decidida por: cientifico (dictamen previo, §5 y §8) y arquitecto (plan: preregistro antes de mirar métricas)
- Entrada: [2026-12-06_0.6-controles.md](../bitacora/2026-12-06_0.6-controles.md) · Dictamen previo: [2026-12-06_0.6-dictamen-previo.md](../ciencia/2026-12-06_0.6-dictamen-previo.md)

## Contexto
Los umbrales y las definiciones tenían que quedar fijados antes de ver ninguna métrica por trimestre. Si cambian después de mirar, la regla se ajusta con los datos con los que se valida (F3).

## Opciones
- **A. Ajustar umbrales tras ver los datos.** Descartada: es F3 del dictamen previo.
- **B. Preregistrar umbrales y definiciones en `config.toml` y en el dictamen, con commit antes de cualquier ejecución real.** **Elegida.**
- **C. Piloto sobre datos reales para calibrar.** Descartada: rompe el preregistro y no hay otro conjunto de calibración (dictamen previo, §8).

## Decisión
Orden de la primera ejecución real:
1. Dictamen previo y `[controles]` commiteados (pasos 1 y 2).
2. Pruebas sintéticas (C8).
3. Primera ejecución con `--sin-aceptados`, y JSON congelado con su sha256 en la bitácora.
4. Aceptaciones, con clase y evidencia.
5. Segunda ejecución sin `--sin-aceptados`, que tiene que salir con 0.

El protocolo de hallazgos inesperados (congelar, describir, diagnosticar y clasificar en A, B, C o D) está en la sección 5 del dictamen previo. Un umbral no se cambia para que desaparezca un hallazgo.

## Consecuencias
- Commits de la primera ejecución: `5d2d6a8` (sin cambios sin confirmar) y, para la segunda, `cb04e8b`. La ejecución final sobre el commit de cierre es la CF2 (pendiente, ver la bitácora).
- Las clases A2 y B se fijaron después de ver los datos y quedan anotadas como tales. El dictamen final las marca como no validadas.
- Los valores preregistrados no cambian en la 0.6. Un valor nuevo iría en un ADR, con la etiqueta «ajustado con 2020–2025, sin validar».
