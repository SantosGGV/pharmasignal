# 0034 · Mutación de `prr_min` en la resolución del umbral (2,01)

- Fecha: 2026-12-05 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: metodo (revisión de método), aplicada por la sesión principal
- Entrada: [2026-12-05_0.5-referencia.md](../bitacora/2026-12-05_0.5-referencia.md)

## Contexto
La condición 9 del dictamen previo pedía probar `prr_min` con la resolución del umbral, 2,01, por el lado de LAMBDA. La primera ronda solo probó 1,99.

## Opciones
- A. Añadir la mutación `prr_min_mas` (2,01) y ejecutarla. **Elegida.**
- B. Dar el paso por válido con 1,99. Descartada: no cumplía la condición.

## Decisión
Se añadió `prr_min_mas`. Resultado: 3 cifras del esperado cambian (`farmaco lambda | reaccion lambda.es_senal`, `senal_y_ror` y `senales`), 1 tabla de la huella cambia, código de salida 0, 485,3 s de duración.

## Consecuencias
- La cola de esta mutación no se guardó en la bitácora. Sus cifras son las de la tabla.
- La comprobación de 18 GB es previa a la ejecución. El mínimo de MemAvailable bajó a 17,0 GB durante ella, sin fallo (ver la decisión 0040).
- El modelo en pandas predijo las mismas 3 cifras.
