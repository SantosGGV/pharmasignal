# 0040 · Sin Java o sin memoria, la prueba de extremo a extremo falla en vez de saltarse

- Fecha: 2026-11-27 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-11-27_0.5-referencia.md](../bitacora/2026-11-27_0.5-referencia.md) y [2026-12-05_0.5-referencia.md](../bitacora/2026-12-05_0.5-referencia.md)

## Contexto
La prueba de extremo a extremo necesita Java y al menos 18 GB de memoria disponible. Si el entorno no los tiene, hay que decidir si se salta o falla.

## Opciones
- A. Fallar. **Elegida.**
- B. Saltarse la prueba. Descartada: dejaría la comprobación sin hacer y en verde.

## Decisión
La fixture falla si no hay Java, si hay menos de 18 GB en `MemAvailable` o si el candado del lanzador está ocupado. No se salta.

## Consecuencias
- La comprobación de memoria es previa a la ejecución. Durante `prr_min_mas` el mínimo de MemAvailable bajó a 17,0 GB, sin fallo. La prueba no vigila la memoria durante el lanzamiento.
- Un entorno sin Java o con poca memoria da un fallo claro y no un falso verde.
