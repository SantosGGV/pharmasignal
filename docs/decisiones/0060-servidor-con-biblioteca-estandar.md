# 0060 · El servidor de la sala usa solo la biblioteca estándar de Python

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
La sala necesita un servidor HTTP con SSE, cookies y órdenes. Debe ser barato en memoria y sin coste. Cada paquete nuevo añade bloqueo, revisión de seguridad y memoria.

## Opciones
- A. Starlette y uvicorn en un venv propio. Obliga a bloquear paquetes nuevos, pasar pip-audit, confirmar la instalación y asume más RAM.
- B. `ThreadingHTTPServer` con SSE escrito a mano. Cero dependencias. **Elegida.**
- C. FastAPI. Descartada: necesita los mismos paquetes que la opción A.

## Decisión
Servidor con la biblioteca estándar, arrancado con `/usr/bin/python3 -I`. Límites: cuerpos de 4 KB, clientes SSE acotados, 32 conexiones a la vez y 10 s para completar una petición.

## Consecuencias
- No hay paquetes nuevos que bloquear ni que auditar.
- Medida con un cliente SSE en reposo, después de las cachés de la [0073](0073-cache-de-la-foto.md): VmHWM de 24 MB y 0,167 % de un núcleo.
- Hay más código propio que mantener (SSE y cabeceras).
