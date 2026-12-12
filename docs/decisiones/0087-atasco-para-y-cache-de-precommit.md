# 0087 · Un atasco para el modo autónomo; la caché de pre-commit se puebla y se comprueba antes de cada sesión

- Fecha: 2026-12-12 · Tarea: 0.16 · Estado: aceptada (decidida por el equipo) · Agente: sesión principal; (c) a propuesta de seguridad

## Contexto
El supervisor del modo autónomo terminó 7 sesiones seguidas con `motivo=atasco`. La causa era que la caché de pre-commit del clon autónomo estaba vacía, así que cada sesión se atascaba igual. `autonomo.py` trataba el atasco como una puerta: relanzaba la sesión y paró solo al llegar al «Tope diario de sesiones». Cada relanzamiento gastaba una sesión y uso sin avanzar.

## Opciones
Para el atasco:
- (a) Parar a la primera. Elegida.
- Reintentar N veces o esperar con retroceso. Descartada: un atasco por caché vacía no se arregla con el tiempo, y cada reintento gasta sesiones y uso.

Para la caché de pre-commit:
- (b) Poblarla en `scripts/autonomo.sh --instalar`, fuera del sandbox y con red, y comprobarla antes de cada sesión. Elegida: el sandbox sigue sin dominios nuevos y el bucle no necesita red para pre-commit.
- Dar red a la sesión. Descartada: añade dominios al sandbox.
- Poblarla en cada vuelta del bucle. Descartada: el bucle necesitaría red.

Para la configuración de `install-hooks`:
- (c) Usar la de `origin/main`, pasada con `-c`. Elegida: no pisa el clon y cierra una vía de escalada. La sesión autónoma puede cambiar la configuración del clon con un commit en su rama, y eso ejecutaría código de hooks fuera del sandbox.
- Negarse si la del clon difiere. Descartada: bloquea el arranque por un cambio que la sesión puede hacer en cada vuelta.
- Usar la del clon. Descartada: es la vía de escalada que cierra la revisión de seguridad.

## Decisión
- Con `motivo=atasco`, `scripts/autonomo.py` para. Deja estado «parado» con el motivo, avisa en la terminal, en `supervisor.log` y en `estado.md`, sale con código 1 y libera `autonomo.lock`. No relanza. `motivo=puerta` no cambia.
- `scripts/autonomo.sh --instalar` puebla la caché en `~/.cache/pharmasignal/pre-commit-autonomo` y comprueba que tiene todos los repos de `.pre-commit-config.yaml` con su rev y su carpeta. Si falta algo, sale con código 2. Exige `pre-commit` en el `.venv`.
- Antes de cada sesión (bucle y `--seco`), `autonomo.py` comprueba esa caché. Si falta algo, no lanza, sale con código 2 y pide ejecutar `--instalar`.
- `--instalar` se niega (código 2) si `git status --porcelain` del clon no está vacío, antes de tocar nada.

## Consecuencias
- Un atasco ya no gasta sesiones ni tope diario. Queda escrito el motivo para revisarlo.
- La caché se comprueba por presencia, no por contenido. No es de confianza frente a un sandbox que puede escribirla. Queda anotado como riesgo abierto en la bitácora.
- El texto del atasco en `estado.md` lo escribe el modelo y el saneado es heurístico.
- `--instalar` hay que relanzarlo cuando cambie `.pre-commit-config.yaml`, con el autónomo parado y el clon limpio.
- Como toca `scripts/`, la integración la hace una persona con `scripts/git/integrar.sh`.
