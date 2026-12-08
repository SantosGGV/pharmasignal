# 0066 · La sección `[sala]` vive en `config.toml`, y el hook guarda constantes espejo

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
Los límites de la sala deben estar en `config.toml`, como el resto del proyecto (regla 9 de `CLAUDE.md`). El hook de captura corre con `-I -S` en menos de 10 ms y no puede importar `src/`.

## Opciones
- A. `[sala]` en `config.toml`, leída por `src/config.py`. **Elegida.** El commit lanza la prueba de referencia.
- B. Un `sala.toml` aparte. Descartada: añade otra fuente de configuración.
- C. Constantes escritas en el código. Descartada: cambiar un límite obliga a tocar código.

## Decisión
Opción A. El hook guarda sus propias constantes, espejo de las de `[sala]`. Una prueba compara las constantes del hook con `config.toml`.

## Consecuencias
- Cambiar un límite obliga a cambiar `config.toml` y el espejo del hook. Si no coinciden, la prueba falla.
- El commit lanza la prueba de referencia, que espera al candado del lanzador.
