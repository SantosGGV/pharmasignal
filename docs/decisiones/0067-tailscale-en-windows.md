# 0067 · Acceso desde el móvil con Tailscale en Windows, nunca con `funnel`

- Fecha: 2026-12-07 · Tarea: 0.17 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-12-07_0.17-sala-de-control.md](../bitacora/2026-12-07_0.17-sala-de-control.md)

## Contexto
La sala debe verse desde el móvil sin abrirla a internet. Desde Windows, `127.0.0.1:8765` de WSL responde (comprobado el 07/12/2026).

## Opciones
- A. Tailscale en Windows, con `tailscale serve --bg 127.0.0.1:8765`. **Recomendada y viable.**
- B. Tailscale dentro de WSL. Viable, pero necesita `sudo`.
- C. Cloudflare Tunnel. Descartada.
- D. `tailscale funnel`. Prohibida: la abre a internet.

## Decisión
Opción A. Instalar la app y aceptar la cuenta son las puertas P1 y P3: las hace Santos.

## Consecuencias
- `tailscale serve status` debe decir que es solo para la tailnet.
- No se abren puertos en el router.
- La máquina lleva un nombre neutro, sin nombre de persona, porque el nombre queda en los registros públicos de certificados si se activa HTTPS.
