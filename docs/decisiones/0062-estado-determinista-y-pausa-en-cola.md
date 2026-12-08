# 0062 · «Estado» sale de un informe determinista y «Pausar» solo va a la cola

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
La web debe dar órdenes: mostrar el estado y pausar el trabajo. Generar el estado con `claude -p` gasta límite de uso. Pausar dentro de la sesión interactiva exige tocar piezas sensibles.

## Opciones
Estado:
- A. `claude -p`. Gasta límite de uso.
- B. Informe generado por el servidor, sin IA. **Elegida.**

Pausar:
- A. Cola de órdenes y fichero `sala/pausa`. **Elegida** para la v1, con `anular_pausa`.
- B. Hook síncrono que bloquee las delegaciones. No se hace ahora.
- C. Tocar `/avanza`. Es la puerta P7; queda para Santos.

## Decisión
- `estado` es un informe de 15 líneas, como `/estado`, sin IA.
- `pausar` y `anular_pausa` van a `cola_ordenes.jsonl` y crean o borran `sala/pausa`.
- `responder_puerta`, `reanudar`, `siguiente_tarea` y `orden_libre` responden 501 hasta la 0.16.

## Consecuencias
- Hasta la 0.16, la pausa solo queda escrita en la cola y en `sala/pausa`. No detiene nada.
- Con la 0.16, el supervisor termina el paso, hace commit y para. Las guardas y puertas son las mismas.
