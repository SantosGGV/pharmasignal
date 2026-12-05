# 0026 · La prueba de referencia usa una muestra sintética con cabeceras reales

- Fecha: 2026-11-27 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-11-27_0.5-referencia.md](../bitacora/2026-11-27_0.5-referencia.md)

## Contexto
La prueba de referencia necesita datos de entrada en formato FAERS ASCII. El plan del 27/11 versiona esos datos en un repositorio público. Un extracto de datos reales acercaría casos reales y términos de MedDRA a ese repositorio.

## Opciones
- A. Muestra sintética con las cabeceras reales de FAERS y contenido inventado. **Elegida.**
- B. Extracto de datos reales. Tendría casos reales y términos de MedDRA, y acercaría el repositorio al principio P3.
- C. Muestra mixta.

## Decisión
Muestra sintética con cabeceras reales. Las cabeceras se copian una vez, en solo lectura, de `data/raw` (2025q2 y 2025q3). Quedan como constantes en el generador `tests/referencia/generar_muestra.py`. El contenido es inventado y solo ASCII.

## Consecuencias
- La prueba no ve datos reales: no cubre caracteres no ASCII, comillas ni empates reales. Están en «Lo que no cubre» del LEEME.
- La muestra no detecta un cambio de formato en los trimestres reales. Si el formato de AEMS (tarea 3.1) difiere, un trimestre con ese formato entra en la muestra.
- `tests/test_referencia.py` comprueba que la muestra es solo ASCII y que sus nombres son inventados.
