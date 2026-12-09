# 0082 · autorizar.py tras la segunda revisión de seguridad

- Fecha: 2026-12-09 · Tarea: 0.16 · Estado: aceptada (decidida por el equipo) · Agente: seguridad (veto) y sesión principal

## Contexto
La segunda revisión de seguridad de la 0.16 encontró que el hook aprobaba demasiado en interactivo y que algunas rutas daban acceso a credenciales o a salidas del sandbox.

Hallazgos:
- credenciales legibles con `Read`;
- salida del sandbox;
- `gh` dentro de `bash -c`;
- el hook aprobaba en interactivo la edición de las reglas;
- `CLAUDE.md` era editable en autónomo;
- los términos de la lista privada solo se miraban en el diff neto.

## Opciones
1. Dejar el hook como estaba. No cumple la revisión.
2. **Lista blanca en autónomo y denegaciones explícitas.** En interactivo, el hook no decide las reglas, la maquinaria ni lo que esté fuera del repo. Eso lo pregunta Claude Code a Santos.

## Decisión
Se elige la opción 2:
- En autónomo, lista blanca.
- En interactivo, el hook no decide las reglas, la maquinaria ni lo que esté fuera del repo. Lo pregunta Claude Code a Santos.
- Denegación de credenciales, de `/proc` y de `dangerouslyDisableSandbox`.
- Escritura hacia `data/` denegada. Incluye `cp`, redirección, `tee`, `dd` y `sed -i`, que calidad encontró.

## Consecuencias
- En autónomo, las reglas, `CLAUDE.md` y `data/` quedan fuera del alcance del agente.
- En interactivo, Claude Code pregunta a Santos por lo que el hook no decide.
- Pruebas: `tests/test_autorizar.py`.
