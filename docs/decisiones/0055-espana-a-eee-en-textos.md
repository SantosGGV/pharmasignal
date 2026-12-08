# 0055 · Los textos que hablaban de España dicen EEE cuando el hecho es el EEE, y se conservan las grafías

- Fecha: 2026-12-07 · Tarea: 0.6 · Estado: aceptada (decidida por el equipo)
- Decidida por: sesión principal, con la indicación del cientifico (dictamen final, §7.1)
- Entrada: [2026-12-06_0.6-controles.md](../bitacora/2026-12-06_0.6-controles.md) · Hallazgos, §1 y §5: [2026-12-07_0.6-hallazgos.md](../ciencia/2026-12-07_0.6-hallazgos.md)

## Contexto
La primera ejecución mostró que el cambio de codificación de 2025q3 no es solo de España: la FDA pasa a `EU` todo el EEE (los 27 de la UE, NO e IS). Varios comentarios y textos decían otra cosa: `config.toml` (`[controles]`), `curar_geografia.py` (habla de «los estados miembros de la UE»), `analisis_geografico.py` y `CLAUDE.md`, línea 169, que dice «FAERS mete a España en el agregado europeo». Son hechos falsos.

## Opciones
- **A. Dejar los textos y añadir una nota.** Descartada: el comentario falso sigue ahí.
- **B. Corregir el hecho en comentarios y textos, y conservar las grafías.** **Elegida.** Regla 7 de CLAUDE.md: se conservan los comentarios tal cual, con sus grafías informales.
- **C. Renombrar identificadores.** Descartada: cambia nombres de columnas y de la interfaz, y la regla 8 pide que no se renombre sin que lo pida la tarea.

## Decisión
- Se corrige solo el dato falso: donde el texto decía «España» o «estados miembros de la UE», dice EEE. Las grafías y los nombres se mantienen.
- `CLAUDE.md`, línea 169, no se toca: está protegido por la puerta P7. El texto propuesto está en el dictamen final, §7.2, y lo decide Santos.

## Consecuencias
- Ninguna cifra cambia: el corte geográfico ya era por trimestre para todos los países.
- El rastro del 07/12 incluye `src/app/streamlit_app.py`. Qué texto cambió allí no se ha revisado en esta entrada.
- El ADR no decide sobre las cifras de España en 1.12 (A2) ni sobre los casos que salen del análisis nacional. Eso va en `criterio.md`, «Fallos conocidos».
