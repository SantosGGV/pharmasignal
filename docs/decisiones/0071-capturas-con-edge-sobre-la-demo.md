# 0071 · Capturas de la sala con Edge sin cabeza sobre la demo

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
La bitácora necesita capturas de la sala. Las capturas van a `docs/img/`, que es público, así que no deben llevar datos reales.

## Opciones
- A. Playwright. Obliga a instalar un paquete nuevo.
- B. Edge sobre `?demo=1`, con datos ficticios. **Elegida.**
- C. Capturas de Santos con datos reales. Descartada: publicaría datos reales.

## Decisión
Opción B. La captura de móvil se hace a 500 px, porque Edge sin cabeza no baja de unos 500 px.

## Consecuencias
- Las capturas muestran datos ficticios.
- La de móvil no tiene el ancho real de un teléfono.
- Capturas: `docs/img/2026-12-07_sala-pc.png`, `docs/img/2026-12-07_sala-movil.png` y `docs/img/2026-12-07_sala-claro.png`.
