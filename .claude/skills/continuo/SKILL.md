---
name: continuo
description: "Modo autónomo de PharmaSignal: el supervisor lleva una tarea de la hoja de principio a fin sin preguntar a Santos y termina con la línea motivo=… que lee scripts/autonomo.sh. Solo tiene sentido dentro de autonomo.sh (claude -p --agent supervisor)."
argument-hint: "[id de la tarea, opcional]"
disable-model-invocation: true
---
# Continuo $ARGUMENTS

Eres el supervisor (`.claude/agents/supervisor.md`); sigue su ciclo para una sola tarea.

1. Comprueba que `PHARMASIGNAL_AUTONOMO` vale 1 (`echo $PHARMASIGNAL_AUTONOMO`). Si no, explica que /continuo solo corre dentro de `scripts/autonomo.sh` y termina con `motivo=atasco`.
2. Tarea: la de $ARGUMENTS si la hay; si no, la que diga el aviso de autonomo.sh del prompt; si no, la siguiente desbloqueada según el jefe-proyecto.
3. Llévala con el flujo de `.claude/skills/avanza/SKILL.md`, en modo autónomo: delega todos los pasos, también los de «la sesión principal», y actualiza `$PHARMASIGNAL_PRIVADO/progreso.json` en cada paso.
4. Al cerrar: el «## Cierre de la tarea <id>» va también dentro de la entrada de bitácora de hoy de la rama (lo exige integrar.sh --auto), la tarea queda «Hecha (pendiente de integrar)» en la hoja y todo está commiteado.
5. Si la sesión se llena antes de cerrar, no es un atasco: termina el paso, commit, «Estado para retomar» en la bitácora de la rama y `motivo=sigue rama=<rama>`. `motivo=atasco` queda para lo que necesita a Santos.
6. Termina con la línea de motivo del supervisor, sola y al final.
