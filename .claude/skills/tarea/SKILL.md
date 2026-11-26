---
name: tarea
description: "Alias de /avanza (desde la 0.14): lleva una tarea de la hoja de ruta de PharmaSignal de principio a fin con el equipo de agentes. Se lanza con /tarea <id>."
argument-hint: "[id de la tarea, por ejemplo 0.5]"
disable-model-invocation: true
---
Ejecuta la skill /avanza con el argumento $ARGUMENTS. Como /avanza solo se lanza a mano (`disable-model-invocation`), lee `.claude/skills/avanza/SKILL.md` y sigue sus pasos tal cual, con $ARGUMENTS como id de la tarea.
