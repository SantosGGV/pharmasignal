# 0052 · `controles_trimestre.py` queda en `[[referencia.fuera]]` con su motivo

- Fecha: 2026-12-06 · Tarea: 0.6 · Estado: aceptada (decidida por el equipo)
- Decidida por: cientifico (dictamen previo, §9) y arquitecto
- Entrada: [2026-12-06_0.6-controles.md](../bitacora/2026-12-06_0.6-controles.md) · Dictamen previo, §9

## Contexto
La regla general de la 0.5 pide que cada script que produce cifras entre en la prueba de referencia, para que un cambio no pase sin verse. El script de controles no escribe tablas ni produce cifras publicadas. Su única salida es una decisión (código 0 o 65) y un JSON en `outputs/`.

## Opciones
- **A. Meterlo en la referencia.** Descartada: la muestra tiene 2 trimestres y no tiene sumas registradas, así que los controles relativos quedarían «sin historial» y la prueba no vería nada.
- **B. Dejarlo fuera con motivo y con pruebas sintéticas.** **Elegida.** Es el mismo caso que `validar_curacion.py`.

## Decisión
- Motivo en `config.toml`: «no escribe tablas: lee raw, bronce y plata y solo decide si el pipeline sigue (código 65); sus reglas las fijan sus pruebas con datos sintéticos».
- La protección la dan las pruebas de C8 (un caso que salta y otro que no, por control, y los límites).
- Si una tarea futura hace que los controles escriban una tabla o cambien una cifra, la regla general de la 0.5 se aplica entera.

## Consecuencias
- La prueba de referencia no ejecuta el script de controles. Lo que sí cubre es que el script esté en `[[referencia.fuera]]` con un motivo.
