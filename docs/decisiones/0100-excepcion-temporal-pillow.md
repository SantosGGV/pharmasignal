# 0100 · pillow 13.0.0 queda como excepción temporal en pip-audit

- Fecha: 2026-12-26 · Tarea: 1.1 · Estado: aceptada (decidida por Santos)

## Contexto
`pip-audit` falla en `requirements.txt` y `requirements-interfaz.txt` por CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9). La corrige pillow 13.1.0, que el 26/12/2026 no está publicada en PyPI. Todas las versiones anteriores están afectadas.

El fallo está en `ImageMath`: dividir o calcular el resto entre -1 sobre una imagen de enteros manipulada cierra el proceso. Solo afecta a la disponibilidad.

## Opciones
- A) Ignorar solo ese identificador, en los dos bloqueos que llevan pillow, hasta que se publique la 13.1.0. Es la opción elegida.
- B) Bajar de versión. No sirve: también están afectadas.
- C) Parar las integraciones hasta que se publique.

## Decisión
`pip-audit` ignora CVE-2026-137940 en esos dos bloqueos, en pre-commit y en el CI. Cualquier otro aviso sigue bloqueando.

## Consecuencias
- Riesgo bajo: el código del proyecto no usa pillow ni `ImageMath`; pillow llega como dependencia de streamlit y la interfaz no admite imágenes del usuario.
- Revisión: en cuanto pillow 13.1.0 esté en PyPI, se sube en los dos bloqueos y se quita la excepción.
