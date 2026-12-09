# 0076 · El bucle autónomo corre sin cabeza en un clon aparte

- Fecha: 2026-12-09 · Tarea: 0.16 · Estado: aceptada (decidida por el equipo) · Agente: arquitecto (plan) y sesión principal

## Contexto
Hace falta que el equipo avance tareas sin una sesión interactiva abierta. El bucle debe poder pararse por el límite de uso y retomarse, y no debe tocar el trabajo de la sesión principal.

## Opciones
1. cron o systemd como disparador. Lanzan el proceso, pero no gestionan los reintentos ni el tope de sesiones.
2. **Bucle propio en `scripts/autonomo.py`.** Corre en un clon aparte, `../pharmasignal-autonomo`, con entorno mínimo. Comprueba huellas sha256 de la instalación, tiene tope de sesiones y retrocede cuando hay límite de uso.

## Decisión
Se elige la opción 2. `scripts/autonomo.sh` lanza el bucle. `--instalar` lo prepara. El clon es independiente de la copia de trabajo.

## Consecuencias
- Las huellas sha256 de la instalación permiten comprobar que no ha cambiado.
- Queda pendiente `scripts/autonomo.sh --instalar` y la primera tanda, que hace Santos.
