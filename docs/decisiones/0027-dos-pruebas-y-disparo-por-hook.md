# 0027 · Dos pruebas de referencia y disparo por hook de pre-commit

- Fecha: 2026-11-27 · Tarea: 0.5 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto
- Entrada: [2026-11-27_0.5-referencia.md](../bitacora/2026-11-27_0.5-referencia.md)

## Contexto
La comprobación con Spark tarda unos 5 minutos y necesita al menos 18 GB de memoria disponible. Hay que decidir cuándo corre.

## Opciones
Para el disparo:
- A. En CI. Ivy bajaría jars de Maven en cada ejecución.
- B. A mano. Dependería de acordarse.
- C. En `integrar.sh`. Llega tarde, cuando la rama ya casi está lista.
- D. Hook de pre-commit con las rutas del pipeline. **Elegida.**

Para las pruebas, no hay alternativa registrada en la bitácora.

## Decisión
- Dos pruebas. Una rápida, que corre siempre, en `tests/test_referencia.py`. Otra de extremo a extremo, `tests/test_referencia_pipeline.py`, que corre con `--referencia`.
- El hook `referencia` lanza la prueba de extremo a extremo cuando cambian la ingesta, la curación, el análisis, `config`, `lanzador`, `sello`, `config.toml`, `requirements.txt` o `tests/referencia/`.

## Consecuencias
- Un commit que toca esas rutas espera la prueba de extremo a extremo. Sus pruebas de hook están en `tests/test_hooks_commit.py`.
- El hook saltó por primera vez en el commit `0d12f7b`, con «Passed».
- Pendiente (devops, opcional O1): que el disparador excluya los `.md` de `tests/referencia/` e incluya `tests/conftest.py`.
