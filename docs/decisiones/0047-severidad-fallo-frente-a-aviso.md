# 0047 · Severidad: fallo para lo que para el pipeline, aviso para lo que solo informa

- Fecha: 2026-12-06 · Tarea: 0.6 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto (plan) y cientifico (dictamen previo, §7: el factor 3 prima la especificidad)
- Entrada: [2026-12-06_0.6-controles.md](../bitacora/2026-12-06_0.6-controles.md)

## Contexto
Un control que para el pipeline todos los trimestres acaba aceptado sin mirar. Pero un control que no para nada no protege nada.

## Opciones
- **A. Todo fallo.** Descartada: la variación normal de FAERS pararía el pipeline (dictamen previo, F2).
- **B. Todo aviso.** Descartada: no paría ni un cambio de codificación.
- **C. Dos niveles.** **Elegida.** Fallo para la integridad y los cambios de codificación con factor 3. Aviso para la variación de filas y de nulos, y para el factor entre 2 y 3.

## Decisión
- **Fallo:** `cabecera`, `tabla_falta`, `tabla_repetida`, `carpeta_mal_formada`, `trimestre_falta`, `suma_distinta`, `suma_sin_fichero`, `linea_excedida`, `filas_raw_bronce`, `primaryid_demo`, `huerfanos`, `codigo_cambio` (factor 3 y suelo 100), `trimestre_sin_clasificar` y `age_cod_sin_normalizar`.
- **Aviso:** `carpeta_desconocida`, `filas_cambio`, `nulos_cambio`, `codigo_cambio` cuando la razón sale de [1/2; 2] y no de [1/3; 3], y `aceptacion_sin_uso`.

## Consecuencias
- Los avisos no paran nada. Hay 22 avisos abiertos al cierre de la 0.6 (17 de `codigo_cambio`, 4 de `nulos_cambio` y 1 de `filas_cambio`), sin diagnóstico a fondo. Si nadie los revisa, son ruido. Quién los revisa y cuándo va a la 3.2.
- El umbral de fallo de país (3,0) queda sin validar hasta la 3.1.
