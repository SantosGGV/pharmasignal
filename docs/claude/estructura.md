# Estructura y datos

Sacado de `CLAUDE.md` en la tarea 0.20 (ADR 0106) para que no se cargue en cada sesión. Es descriptivo: las reglas, las puertas y la seguridad siguen en `CLAUDE.md`. Se lee cuando hace falta.

## Estructura
- `src/ingesta` (2): `ingesta_faers.py` lee `data/raw/faers_ascii_*/ASCII/{DEMO,DRUG,REAC,OUTC,INDI,THER,RPSR}*.txt` con separador `$` y escribe Delta; `explorar_faers.py`.
- `src/curacion` (12): un `curar_*.py` por tabla, `curar_geografia.py`, `traducir_terminos.py`, `validar_curacion.py` y dos diagnósticos de geografía.
- `src/analisis` (8): `prr_ror.py`, `analisis_geografico.py`, `analisis_temporal.py`, `analisis_explorador.py`, `analisis_explorador_cruces.py`, `familias.py`, `validar_senales.py` y `medir_escalabilidad.py`.
- `src/app` (2): `streamlit_app.py` y `consultas_explorador.py`.
- `src/config.py` y `config.toml` (0.2); `src/lanzador.py` (0.3); `src/sello.py` y `scripts/comparar_tablas.py` (0.4); `scripts/deps/comprobar_bloqueo.py` y `scripts/comprobar_interfaz.py` (0.7); `scripts/git/integrar.sh` y `scripts/ciencia/consulta.py` (0.14); `LICENSE`, `THIRD_PARTY_NOTICES.md` y `scripts/deps/generar_avisos.py`, que regenera los avisos si cambia un bloqueo (0.10); `tests/` con `test_prr_ror.py`, `test_lanzador.py`, `test_capas.py`, `test_dependencias.py`, `test_repo_limpio.py` (0.9), `test_licencia.py` (0.10), `test_criterio.py` (0.8), `test_sello.py` y `test_comparar_tablas.py` (0.4) y las pruebas de los hooks (`test_hooks_commit.py`, `test_hooks_agentes.py`, `test_hooks_sesion.py` y, desde la 0.14, `test_hooks_autonomia.py`), `test_integrar.py` y `test_consulta.py`; `test_referencia.py` (rápida, sin Spark) y `test_referencia_pipeline.py` (de extremo a extremo), con `tests/referencia/` (muestra sintética, `generar_muestra.py`, `calcular_esperado.py`, `calculo_independiente.py`, `esperado.json`, `huella.json` y `LEEME.md`; 0.5).
- `docs/criterio.md` (0.8), `docs/bitacora`, `docs/decisiones`, `docs/ciencia` (dictámenes del cientifico, 0.14) y `docs/img`; `CHANGELOG.md`.
- Autonomía total (0.16): `.claude/hooks/autorizar.py` y `saneado.py`, `.claude/agents/supervisor.md`, `.claude/skills/continuo/`, `scripts/autonomo.sh` y `autonomo.py`, e `integrar.sh --auto`. Pruebas: `test_autorizar.py`, `test_autonomo.py` y `test_integrar.py`. La sala de control de la 0.17 se retiró en la 0.16 (ADR 0081).
- `.claude/agents` (14, 0.14 y 0.16), `.claude/skills/avanza`, `estado`, `tarea` (alias), `cerrar` y `continuo` (0.16), `.claude/hooks` (con `guarda_git.py`, 0.14) y `.claude/settings.json`; `scripts/git` (hooks de pre-commit); `.pre-commit-config.yaml`.

## Datos
- `data/raw/`: 24 carpetas, de `faers_ascii_2020q1` a `faers_ascii_2025q4`. Cada una tiene `ASCII/` con las 7 tablas y una carpeta `Deleted` o `DELETED` con los casos eliminados por la FDA, en cuatro formatos de nombre (se aplican en la 1.0). `integridad_faers.sha256` usa rutas relativas a `data/raw`.
- Desde el 11/03/2026 la FDA publica FAERS como AEMS. Los extractos trimestrales siguen en el mismo ASCII; 2026Q1 y 2026Q2 ya están publicados y se cargan en la 3.1.
- `data/diccionarios/`: `paises.txt` y `terminos_es.txt`.
- Tablas Delta por capas (0.11), 40 en total; cada fase lee la capa anterior y escribe la suya:
  - `data/bronce/` (7, ingesta): `demo`, `drug`, `indi`, `outc`, `reac`, `rpsr`, `ther`.
  - `data/plata/` (9, curación): los 7 `*_curado`, `demo_geo` y `trad_terminos`.
  - `data/oro/` (24, análisis; la temporal `_tmp_expl_cruce` también va aquí): `senales_prr_ror`; `serie_temporal_familias` y `serie_temporal_glp1_farmacos`; 7 tablas `geo_*` (`geo_senales_espana` está retirada del catálogo «Conjuntos listos»); y las 14 `expl_*` del constructor.
- `data/ejecuciones/` (0.4): tabla Delta del lanzador, fuera de las capas, con una fila por tabla escrita en cada ejecución (id, fecha, commit, orden, código de salida, tabla, versión y sello). Segundo anclaje del sello; va en el paquete de la demo.
- Sello (0.4, ADR 0024): cada tabla lleva en el `userMetadata` del commit que escribió sus datos el id de ejecución, el commit, si había cambios sin commitear, la fase, el script, los trimestres y la versión Delta de cada entrada. Se lee sin Spark con `sello.leer()`; la interfaz lo enseña en el pie y en «Procedencia de los datos». `trad_terminos` sigue sin sello hasta que se regenere.
- `outputs/`: logs (`outputs/logs/`, del lanzador), fotos del comparador (`outputs/comparaciones/`) y mediciones. En Git solo están `escalabilidad.json` y `validacion_senales.csv`.

## Rastro de sesiones
- Rastro sin IA (`rastro_sesion.py`): al salir, cada sesión deja en `$PHARMASIGNAL_PRIVADO/sesiones/` su rama, sus commits y sus ficheros tocados; si tocó algo fuera de `docs/` sin entrada de bitácora, el inicio siguiente avisa para que el documentador la escriba desde el rastro. Las sesiones de más de 24 h sin salida se cierran como «sesión sin cierre». Las horas de inicio y fin solo van en `horas_sesiones.csv`, que Claude no lee.
