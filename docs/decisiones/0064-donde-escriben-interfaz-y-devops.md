# 0064 · Interfaz y devops escriben en partes distintas de `herramientas/sala/`

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
La web de la sala la escribe el agente de interfaz. El resto de la sala lo escribe devops. Las guardas de escritura de los dos solo cubrían sus rutas originales.

Los subagentes cargan su definición al empezar la sesión. El subagente devops cargó la definición anterior al cambio, y su guarda le bloqueó la escritura en `herramientas/sala/`. Los pasos 4 a 6 los hizo la sesión principal, sin saltarse la guarda.

## Opciones
- A. Ampliar las guardas: interfaz escribe en `herramientas/sala/web/`; devops, en `herramientas/sala/` salvo `web/`. **Elegida.**
- B. Que lo haga todo la sesión principal. Descartada: concentra en la sesión principal el trabajo de los agentes.
- C. Meter la web en `src/app/`. Descartada: mezclaría la sala con la interfaz del pipeline.

## Decisión
Opción A.

## Consecuencias
- Un subagente que cargó su definición antes del cambio conserva la guarda antigua. Hace falta una sesión nueva para que tome la definición nueva.
- La guarda se mantuvo: la sesión principal hizo los pasos 4 a 6 sin esquivarla.
