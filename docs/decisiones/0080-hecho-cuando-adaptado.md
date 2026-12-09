# 0080 · El «Hecho cuando» de la 0.16 se verifica tras integrarla

- Fecha: 2026-12-09 · Tarea: 0.16 · Estado: aceptada (decidida por el equipo) · Agente: arquitecto (plan) y sesión principal

## Contexto
El «Hecho cuando» original suponía que la 0.15 existía y que la 0.6 estaba pendiente. La 0.15 no existe, y la 0.6 ya está integrada en main.

## Opciones
1. Mantener el «Hecho cuando» original. No se puede cumplir tal como está escrito.
2. **Adaptarlo.** Verificar `autonomo.sh` tras integrar la 0.16, con las dos primeras tareas desbloqueadas. La siguiente tarea es la 1.0.

## Decisión
Se elige la opción 2. El criterio es: `autonomo.sh` integra dos tareas seguidas, con las dos primeras tareas desbloqueadas.

## Consecuencias
- El «Hecho cuando» sigue sin medir hasta que se integre la 0.16 y corra la primera tanda.
- La prueba real la hace la primera tanda de Santos.
