# 0042 · Las rutas previstas de una mutación se comparan como ruta exacta o campo suyo

- Fecha: 2026-12-05 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: metodo (revisión de método), aplicada por la sesión principal
- Entrada: [2026-12-05_0.5-referencia.md](../bitacora/2026-12-05_0.5-referencia.md)

## Contexto
Cada mutación real declara las rutas del esperado que debe cambiar. Si la comparación fuera por prefijo, una ruta podía dar por cumplida otra que solo empieza igual.

## Opciones
- A. Comparar la ruta exacta o un campo suyo. **Elegida.**
- B. Comparar por prefijo. Descartada.

## Decisión
La función `diferencias`, que usan las pruebas de cifras, compara las rutas previstas como ruta exacta o como campo suyo. No por prefijo suelto.

## Consecuencias
- Una mutación se detecta solo si cambian las rutas previstas, no cualquier ruta que empiece igual.
- Las pruebas de mutaciones pasan por la misma función que las de cifras, así que la comparación es la misma en los dos casos.
