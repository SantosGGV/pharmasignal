---
name: avanza
description: "Lleva una tarea de la hoja de ruta de PharmaSignal de principio a fin con el equipo de agentes, sin pedir validaciones a Santos salvo en las puertas duras. Sin argumento elige la siguiente tarea; con un id, lleva esa."
argument-hint: "[id de la tarea, opcional]"
disable-model-invocation: true
---
# Avanza $ARGUMENTS

Trabajas en autonomía: decides, documentas y sigues. Solo paras ante una puerta dura (Parte A de CLAUDE.md).

1. **Tarea.** Si no hay id, delega en jefe-proyecto para elegir la siguiente. Lee su fila en la hoja privada y lo pendiente de la última bitácora.
2. **Rama.** Crea o retoma `faseN/<id>-<nombre>`. Nunca trabajes en main. Una rama nueva sale siempre de origin/main recién traído, nunca del main local: `git fetch origin main && git switch -c faseN/<id>-<nombre> origin/main`.
3. **Plan.** Niveles A y B: delega en arquitecto. Nivel A: después, dictamen previo del cientifico (dos páginas como mucho, sin repetir el plan); arquitecto y cientifico van en esfuerzo high y solo con `effort: xhigh` si la tarea cambia el método (0.20); si pone condiciones, el arquitecto ajusta el plan. Nivel C: plan corto tuyo, con el mismo formato. Publica el plan en la entrada de bitácora de hoy antes de tocar código. **No esperes al «sí» de Santos.**
4. **Construcción.** Cada paso, al constructor que diga el plan, siempre con `subagent_type` (un agente del equipo, o Explore para buscar). Una fórmula o un estimador nuevo del estadistico (sonnet) lo fija antes el dictamen del cientifico o lo revisa metodo. Los pasos que tocan carpetas distintas pueden ir en paralelo; los que lanzan Spark, de uno en uno. Tras cada paso: pruebas en verde con todo preparado y commit en la rama con el prefijo de la tarea (pre-commit sin saltar). Lo largo (Spark, pytest completo, commit) va en segundo plano y se retoma con su aviso de fin: nada de `sleep` a ciegas ni sondeos encadenados.
5. **Revisión.** Los revisores del nivel, en paralelo; nunca dos de opus a la vez. Lo que marquen como «hay que arreglar» se corrige; como mucho dos vueltas por revisor. Si sigue el desacuerdo, arbitra el arquitecto y queda en un ADR. Nivel A: dictamen final del cientifico, que enlaza el previo sin copiarlo.
6. **Puertas.** Si llegas a una, deja hecho todo lo que no dependa de ella, escribe la decisión pendiente con opciones y recomendación en la bitácora y sigue con lo demás. Si ya no queda nada, para.
7. **Documentación.** Delega en documentador: bitácora, ADR (con el agente que decidió), CHANGELOG y «Para contar».
8. **Estado.** Delega en jefe-proyecto para marcar la tarea y actualizar estado.md.
9. **Cierre.** Mensaje que empiece por «## Cierre de la tarea <id>»: qué cambió, cifras de antes y después, pruebas, decisiones del equipo (con enlace a cada ADR), puertas que quedan para Santos y la orden exacta para integrar: `scripts/git/integrar.sh faseN/<id>-<nombre>`.
   Debajo del título, siempre estas tres marcas, una por línea y tal cual (las lee `integrar.sh --auto`, ADR 0096; sin «- Nivel:» la tarea cuenta como de nivel A y no se integra sola):
   - `- Nivel: A`, `- Nivel: B` o `- Nivel: C`: solo la letra que dio el arquitecto (o la sesión principal en el nivel C).
   - `- Medición sobre datos reales: ejecución AAAAMMDD-xxxxxxxx`: el id del lanzador de la ejecución sobre datos reales. Obligatoria en el nivel A; en B y C, «no aplica».
   - `- Dictamen final del científico: docs/ciencia/AAAA-MM-DD_<id>-dictamen-final.md`: añadido o cambiado en esta rama, con título «# Dictamen final … <id>» y una línea «Veredicto: favorable» o «Veredicto: favorable con condiciones». Obligatorio en el nivel A; en B y C, «no aplica».

Límite de uso: si salta el aviso, termina el paso en curso, haz commit, pide al documentador el «Estado para retomar» y para.

Modo autónomo (`PHARMASIGNAL_AUTONOMO=1`, dentro de `scripts/autonomo.sh`, 0.16): lo lleva el supervisor y no edita código: los pasos de «la sesión principal» los delega en el constructor del área. Al cerrar, copia el «## Cierre de la tarea <id>» al final de la entrada de bitácora de hoy de la rama, marca la tarea «Hecha (pendiente de integrar)» y termina con `motivo=lista rama=<rama>`. Si la sesión se llena o salta el límite de uso a mitad de tarea, hace lo de «Límite de uso» y termina con `motivo=sigue rama=<rama>`, no con `motivo=atasco`. No integra: lo hace autonomo.sh con `integrar.sh --auto` fuera de Claude.
