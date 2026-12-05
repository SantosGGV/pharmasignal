# 0041 · La precondición de código del pipeline se exige solo en las ramas de la 0.5

- Fecha: 2026-12-05 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: calidad (revisión de calidad), aplicada por la sesión principal
- Entrada: [2026-12-05_0.5-referencia.md](../bitacora/2026-12-05_0.5-referencia.md)

## Contexto
Las mutaciones reales exigen que el código del pipeline sea el de `main` (`77dd4bd`). Esa comprobación bloqueaba las ramas de la 0.5 sin motivo en el resto de ramas.

## Opciones
- A. Exigir la precondición solo en las ramas `fase0/0.5-*`. **Elegida.**
- B. Exigirla en todas las ramas. Descartada: en otras ramas el código cambia de forma legítima y la prueba fallaría sin motivo.

## Decisión
La precondición se comprueba solo cuando la rama es `fase0/0.5-*`.

## Consecuencias
- Las demás ramas no tienen esta comprobación. Una tarea nueva que necesite la misma garantía tendrá que decidirlo.
- La bitácora del 05/12 anota con qué código corrió cada ejecución de Spark.
