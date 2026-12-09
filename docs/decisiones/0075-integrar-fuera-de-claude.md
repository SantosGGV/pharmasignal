# 0075 · Claude nunca integra ni hace push

- Fecha: 2026-12-09 · Tarea: 0.16 · Estado: aceptada (decidida por el equipo) · Agente: seguridad (veto) y sesión principal

## Contexto
El bucle autónomo puede trabajar en una rama, pero integrar en main o hacer push cambia lo que otros leen. Esa decisión no debe quedar en manos del agente que hizo el trabajo.

## Opciones
1. Que el supervisor integre cuando las pruebas pasen. Es automático, pero el mismo sistema que escribe el código decide integrarlo.
2. **Integración fuera de Claude.** `integrar.sh --auto` corre solo desde una copia instalada de solo lectura, fuera del repo y fuera de Claude. Claude no puede lanzarlo.

## Decisión
Se elige la opción 2. Claude no integra ni hace push. La guarda de Bash (`guarda_git.py`) bloquea `integrar.sh` y `autonomo.sh`. Santos integra a mano o con la copia instalada.

## Consecuencias
- La integración sigue exigiendo una persona. El bucle avanza hasta la rama, no más allá.
- La 0.16 se integra a mano, porque toca ficheros protegidos.
- El coste es esperar a Santos para cada integración.
