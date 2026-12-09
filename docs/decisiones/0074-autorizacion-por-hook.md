# 0074 · La autorización de Claude Code se decide en hooks, no en reglas estáticas

- Fecha: 2026-12-09 · Tarea: 0.16 · Estado: aceptada (decidida por el equipo) · Agente: arquitecto (plan) y sesión principal

## Contexto
En autónomo, Claude debe poder ejecutar lo que no pide permiso, pero no lo que no esté previsto. Las reglas `allow` estáticas no cubren bien las órdenes con argumentos variables. Además, `permissions.defaultMode: "auto"` se ignora en los ajustes del proyecto. La prueba con `claude -p` real lo confirmó.

## Opciones
1. Reglas `allow` estáticas en `.claude/settings.json`. Son fáciles de leer, pero no cubren las órdenes con argumentos variables.
2. Clasificador del modo auto. Depende de un modelo y no da una lista fija que se pueda revisar.
3. **Hooks.** `PreToolUse` solo deniega. `PermissionRequest` aprueba. El modo se pasa en la línea de órdenes con `--permission-mode auto`.

## Decisión
Se elige la opción 3:
- `PreToolUse` (`.claude/hooks/autorizar.py`) solo deniega.
- `PermissionRequest` aprueba lo que está en la lista blanca.
- `onFailure: "block"`: si el hook falla, se bloquea. Se demostró en el incidente de la 0.16.
- `--permission-mode auto` va en la línea de órdenes, porque `defaultMode` se ignora en el proyecto.

## Consecuencias
- Cada orden autorizada pasa por código revisable y con pruebas (`tests/test_autorizar.py`).
- Un fallo del hook corta todas las herramientas, como se vio en el incidente de la 0.16.
- Las reglas `deny` no llegan al hook (prueba con `claude -p`).
