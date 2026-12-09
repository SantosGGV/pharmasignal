# 0079 · Consulta del CI sin credenciales, revert si sale en rojo y revisión antes del push

- Fecha: 2026-12-09 · Tarea: 0.16 · Estado: aceptada (decidida por el equipo) · Agente: seguridad (veto) y sesión principal

## Contexto
El bucle autónomo debe saber si el CI pasa, sin tener credenciales de GitHub en el entorno. Además, antes de hacer push hay que revisar lo que sale del equipo.

## Opciones
1. Consultar con `gh` y credenciales. Da más datos, pero el bucle tendría acceso a credenciales.
2. **API pública de GitHub, sin `gh` ni credenciales.** Sondeo de 60 s. Un 403 o un 429 cuentan como «sin dato».

## Decisión
Se elige la opción 2, con estas reglas:
- Lista de `ficheros_protegidos` y `ficheros_maquinaria`, en la configuración del bucle.
- CI consultado por la API pública de GitHub, sin `gh` ni credenciales. Sondeo de 60 s. 403 y 429 cuentan como «sin dato».
- Si el CI sale en rojo: `revert -m 1` del commit de integración y rama `-rN`.
- Antes del push, cada commit de la rama pasa por la lista privada de términos, por la regex de rutas y por el correo del autor.

## Consecuencias
- Sin credenciales, el bucle no ve el CI cuando GitHub limita las consultas. Eso se anota como «sin dato», no como fallo.
- El revert deja la rama con historia visible, no la borra.
- Antes de cada push, cada commit pasa la revisión. Nada sale sin pasar por ella.
