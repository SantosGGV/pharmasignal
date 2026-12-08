# 0072 · Modo de respaldo de la sala sin systemd de usuario

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: sesión principal
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
Tras reanudar la sesión, el directorio de sesión de systemd de usuario no existía y `systemd-run --user` falló. Sin ese servicio, la sala no podía arrancar con límites.

## Opciones
- A. Exigir systemd de usuario. La sala no arranca sin él.
- B. Activar linger o usar `sudo`. Es un cambio del sistema: no se hace sin Santos.
- C. Modo de respaldo: `nice -n 19`, `ionice -c3`, fichero pid y vigilante de memoria del propio servidor. **Elegida.**

## Decisión
Opción C. Con systemd de usuario, la sala se arranca como unidad con `MemoryMax` de `[sala] memoria_max_mb`.

## Consecuencias
- El vigilante de memoria del servidor sale con código 3 al pasar de 200 MB.
- El límite de memoria lo aplica el propio proceso en el modo de respaldo, y lo aplica systemd cuando está disponible.
