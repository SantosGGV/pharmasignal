# 0073 · Cachés de la foto por fecha de modificación y memo del saneado

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: sesión principal
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
La primera medida, de 60 s con un cliente SSE, dio 2,57 % de un núcleo. El presupuesto es 2 %. Cada sondeo rehacía la foto entera.

## Opciones
- A. Alargar el sondeo. Descartada: empeora el «en vivo».
- B. Cachés por fecha de modificación (mtime) y memo del saneado. **Elegida.**

## Decisión
Opción B.

## Consecuencias
- Con las cachés, 0,167 % de un núcleo y VmHWM de 24 MB.
- Cifra antes y después: 2,57 % → 0,167 % de un núcleo.
