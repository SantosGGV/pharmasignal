# 0039 · Tolerancia propia de la prueba de referencia (`rtol` en `[referencia]`)

- Fecha: 2026-11-27 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-11-27_0.5-referencia.md](../bitacora/2026-11-27_0.5-referencia.md)

## Contexto
Los valores float de la salida y del esperado no coinciden bit a bit. Hay que fijar cuánta diferencia relativa se acepta.

## Opciones
Alternativa no registrada en la bitácora: usar una tolerancia de otra sección de `config.toml`.

## Decisión
`rtol = 1e-9` en la sección `[referencia]` de `config.toml`, leída desde `src/config.py` como `REFERENCIA_RTOL`. Enteros y booleanos se comparan exactos. Los textos también. El valor no tiene respaldo bibliográfico: es una decisión de ingeniería.

## Consecuencias
- La tolerancia no depende de la de otras secciones; cambiarla no afecta al resto del pipeline.
- Las resoluciones de los umbrales (0,5 %) son mucho mayores que `rtol`, así que `rtol` no enmascara un cambio de umbral.
