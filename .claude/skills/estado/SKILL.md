---
name: estado
description: "Informe corto del estado de PharmaSignal: fase, tareas hechas y pendientes, puertas abiertas para Santos, ramas sin integrar y si la fase va en fecha."
disable-model-invocation: true
---
Delega en jefe-proyecto y devuelve como mucho 15 líneas:
- Fase en curso y fecha de fin.
- Tareas hechas, en curso y pendientes de la fase.
- Puertas duras abiertas: qué decisión le toca a Santos y la recomendación del equipo.
- Ramas commiteadas sin integrar en main (`git branch --no-merged main`), con la orden de integrar.
- Si la fase va en fecha y, si no, cuánto se retrasa.
