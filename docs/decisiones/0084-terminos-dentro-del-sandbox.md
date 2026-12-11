# 0084 · Dentro del sandbox el hook de términos se salta avisando y la revisión la hace integrar.sh

- Fecha: 2026-12-11 · Tarea: 0.16 · Estado: aceptada (decidida por Santos)

## Contexto
El sandbox de Bash filtra por orden y no por script: si `scripts/git/terminos_prohibidos.sh` pudiera
leer `terminos_prohibidos.txt` dentro del sandbox, cualquier orden de Claude también. Con la lista
vetada, el hook de pre-commit fallaba dentro del sandbox y los commits los tenía que hacer Santos
(pendiente de la bitácora del 10/12).

## Opciones
1. Saltar el hook dentro del sandbox, avisando en la salida, y dejar la revisión a
   `integrar.sh --auto`, que corre fuera del sandbox y ya revisa cada commit de la rama.
2. Abrir la lista al sandbox con `allowRead`: cualquier orden de Claude podría leerla. Descartada.
3. Seguir sin commits de Claude dentro del sandbox. Descartada: bloquea el modo autónomo.

## Decisión
Opción 1, elegida por Santos. El script se salta solo si se cumplen las cuatro condiciones:
`SANDBOX_RUNTIME=1` (la variable que pone el sandbox), `PHARMASIGNAL_PRIVADO` definida, la lista
no es legible o está vacía y se llama sin argumentos (modo pre-commit). Con la lista legible revisa siempre; `--stdin` y
`--trabajo` nunca se saltan. El aviso va a la salida de error y el hook lleva `verbose: true` en
`.pre-commit-config.yaml` para que se vea aunque pase. `integrar.sh` llama al script con
`env -u SANDBOX_RUNTIME`, así que allí nunca se salta.

## Consecuencias
- Claude puede hacer commit dentro del sandbox; los términos de esos commits se revisan en la
  integración automática, commit a commit (mensaje, autor y líneas añadidas), antes de llegar a main.
- Un commit con un término puede quedar en una rama local hasta la integración; nunca sale de la
  máquina, porque Claude no hace push.
- Si Santos integra a mano con `integrar.sh` (sin `--auto`), pre-commit corre fuera del sandbox con
  la lista: revisa lo preparado, no el historial de la rama.
- El revisor de seguridad sigue sin poder usar `--trabajo` dentro del sandbox: falla, no se salta.
