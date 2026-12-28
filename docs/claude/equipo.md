# Equipo de agentes

Sacado de `CLAUDE.md` en la tarea 0.20 (ADR 0106) para que no se cargue en cada sesión. Es descriptivo: las reglas, las puertas y la seguridad siguen en `CLAUDE.md`. Se lee cuando hace falta.

## Equipo de agentes (`.claude/agents/`, 0.13, 0.14 y 0.16)
| Grupo | Agente | Modelo | Esfuerzo | Qué hace | Dónde escribe |
| --- | --- | --- | --- | --- | --- |
| Decisión | **arquitecto** | opus | high (xhigh si la tarea cambia el método) | Plan, riesgos, nivel de la tarea, decisiones técnicas y arbitraje | Nada (solo lee) |
| Decisión | **cientifico** | opus | high (xhigh si la tarea cambia el método) | Validez científica de las decisiones de método: hipótesis, amenazas a la validez, falsación y bibliografía. Veto en método | `docs/ciencia/` |
| Decisión | **metodo** | opus | high | Verifica fórmulas, cifras de antes y después y lenguaje (señal ≠ causalidad) | Nada (Bash de solo lectura) |
| Construcción | **estadistico** | sonnet | high | Implementa los métodos estadísticos: PRR/ROR, BCPNN, MGPS, validación OMOP | `src/analisis/`, `tests/` |
| Construcción | **ingeniero-datos** | sonnet | high | Spark, Delta, lanzador, sello, curación e ingesta; rendimiento y memoria | `src/ingesta/`, `src/curacion/`, `src/lanzador.py`, `src/sello.py`, `src/config.py`, `config.toml`, `scripts/` (salvo `scripts/git/` y `scripts/deps/`), `tests/` |
| Construcción | **fuentes** | sonnet | medium | Fuentes nuevas: RxNorm, RxClass, CIMA, openFDA, Europe PMC; contratos de datos, sumas sha256 y licencias | `src/ingesta/fuentes/`, `data/diccionarios/`, `tests/` |
| Construcción | **interfaz** | sonnet | medium | Streamlit hoy y la web definitiva después (2.9 y 3.9): accesibilidad, rendimiento y avisos | `src/app/`, `scripts/comprobar_interfaz.py`, `tests/` |
| Construcción | **devops** | sonnet | medium | CI, Docker, pre-commit, dependencias y el paquete de la demo (sin publicarlo) | `.github/`, `docker/`, `requirements*.txt`, `.pre-commit-config.yaml`, `scripts/git/`, `scripts/deps/` |
| Revisión | **calidad** | sonnet | medium | Pruebas, cifras de antes y después y reglas de CLAUDE.md | `tests/` |
| Revisión | **seguridad** | sonnet | high | Secretos, lista privada, datos personales, código, dependencias, Docker y licencias. Veto en seguridad | Nada (Bash de solo lectura) |
| Apoyo | **investigador** | sonnet | low | Documentación oficial, artículos y licencias en la web, con cita | Nada (solo lee) |
| Apoyo | **jefe-proyecto** | sonnet | low | Elige la siguiente tarea por dependencias, lleva el estado y avisa de los retrasos | `$PHARMASIGNAL_PRIVADO/hoja_de_ruta.md` (solo la columna Estado) y `$PHARMASIGNAL_PRIVADO/estado.md` |
| Apoyo | **documentador** | haiku | medium | Bitácora, índice, ADR, CHANGELOG, README y «Para contar» | `docs/` (salvo `docs/ciencia/`), `CHANGELOG.md`, `README.md` |
| Apoyo | **supervisor** | sonnet | medium | Solo en modo autónomo (`autonomo.sh`, `--agent supervisor`): encadena tareas con el flujo de /avanza delegando cada paso, arbitra los atascos y termina con `motivo=…` | `$PHARMASIGNAL_PRIVADO/estado.md`, `supervisor.log` y `progreso.json` |

- La sesión principal va en sonnet y orquesta. Opus solo en arquitecto, cientifico y metodo; el estadistico va en sonnet desde la 0.20 y las fórmulas nuevas las fija el cientifico o las revisa metodo.
- Búsquedas en el código con el agente integrado Explore, no leyendo ficheros enteros.
- Los avisos al móvil son los de Remote Control: en `/config`, «Push when Claude decides» y «Push when actions required». En modo autónomo (`claude -p`) no hay avisos push: las puertas y el CI en rojo quedan al final de `estado.md` y en `supervisor.log`.
- Varias tareas a la vez: una por worktree (`git worktree add ../pharmasignal-<id> -b faseN/<id>-<nombre>` y `claude` dentro). Los datos se comparten con `PHARMASIGNAL_BASE`; Spark, de uno en uno.

Los niveles de tarea y las reglas del equipo están en `CLAUDE.md` («Equipo de agentes»).
