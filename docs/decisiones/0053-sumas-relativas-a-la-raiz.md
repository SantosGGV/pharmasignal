# 0053 · Las rutas del fichero de sumas se resuelven desde la raíz del repositorio

- Fecha: 2026-12-06 · Tarea: 0.6 · Estado: aceptada (decidida por el equipo)
- Decidida por: arquitecto (plan)
- Entrada: [2026-12-06_0.6-controles.md](../bitacora/2026-12-06_0.6-controles.md), sección «Plan»

## Contexto
El fichero `data/integridad_faers.sha256` lista rutas relativas a `data/raw`. El control de sumas tiene que encontrar cada fichero, y la clave `sumas_raw` de `config.toml` tiene que apuntar a él sin depender de desde dónde se lance.

## Opciones
- **A. Ruta absoluta en `config.toml`.** Descartada: pondría una ruta de una máquina en lo versionado. `tests/test_repo_limpio.py` lo prohíbe.
- **B. Ruta relativa a la raíz del repositorio, resuelta desde `src/config.py`.** **Elegida.**

## Decisión
`[controles].sumas_raw` = `data/integridad_faers.sha256`, relativa a la raíz del repositorio. Las rutas de las sumas, y las de los ficheros que enumeran, se resuelven desde esa raíz.

## Consecuencias
- Lo versionado no lleva rutas personales.
- Se espera que el resultado no dependa de la carpeta desde la que se lance el script. No se ha medido desde otra carpeta: queda como comprobación pendiente.
