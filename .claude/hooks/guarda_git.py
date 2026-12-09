#!/usr/bin/env python3
"""Hook PreToolUse (Bash) para todas las sesiones y agentes: guarda de git (0.14).

Con la autonomía del equipo, Claude Code hace los commits en la rama de la
tarea; integrar en main y publicar lo hace Santos con scripts/git/integrar.sh.
Esta guarda lo impone por encima de los permisos de settings.json:

- Deja pasar las órdenes de lectura, `git add`, `git commit` en una rama que no
  sea main ni master, y el cambio o la creación de ramas faseN/<id>-<nombre>.
- Bloquea (código 2): commit en main o master, push en cualquier forma, merge
  estando en main, rebase, reset --hard, clean, filter-repo, filter-branch, tag
  (salvo listar), branch -D, cualquier --no-verify (y commit -n), git -c y la
  variable SKIP, que se saltan pre-commit.
- Pide confirmación ante cualquier otra orden de git que cambie el repositorio.

Igual que solo_lectura.py, evita errores; no es una jaula. Las órdenes que no
son de git no las mira.
"""
import json
import os
import re
import shlex
import subprocess
import sys

RAMA_TAREA = re.compile(r"^fase\d+/\d+\.\d+-[a-z0-9][a-z0-9.-]*$")
RAMAS_PRINCIPALES = {"main", "master"}
LECTURA = {
    "status", "diff", "log", "show", "ls-files", "ls-tree", "grep", "rev-parse", "blame",
    "describe", "shortlog", "cat-file", "rev-list", "merge-base", "show-ref",
    "for-each-ref", "check-ignore", "name-rev", "ls-remote", "help", "version",
    "fetch", "whatchanged", "count-objects", "var",
}
PROHIBIDAS = {"push", "rebase", "clean", "filter-repo", "filter-branch"}
# Integran en main o lanzan sesiones autónomas: fuera de Claude siempre (0.16, ADR 0075).
INTEGRADORES = {"integrar.sh", "autonomo.sh"}
PUNTUACION = set("();<>|&")
ASIGNACION = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
# Opciones de commit que llevan valor aparte: su valor no se revisa como opción.
# git acepta abreviaturas de las opciones largas: --no-ver, --no-verif… también son --no-verify.
NO_VERIFY = re.compile(r"^--no-ve(r(i(fy?)?)?)?(=.*)?$")
# Letras de un grupo corto (-am, -nm…) que llevan valor: lo que va detrás ya es el valor.
CORTAS_CON_VALOR = set("mFCct")
COMMIT_CON_VALOR = {"-m", "-F", "-C", "-c", "-t", "--message", "--file", "--author", "--date",
                    "--template", "--reuse-message", "--reedit-message", "--fixup", "--squash",
                    "--trailer", "--cleanup", "--pathspec-from-file"}
OK = ("ok", "")


def bloquear(motivo):
    return ("bloquear", motivo)


def preguntar(motivo):
    return ("preguntar", motivo)


def rama_actual(carpeta):
    try:
        return subprocess.run(
            ["git", "branch", "--show-current"], cwd=carpeta,
            capture_output=True, text=True, check=True, timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def quitar_heredocs(orden):
    """Quita el cuerpo de los here-docs: es texto (un mensaje de commit), no órdenes."""
    lineas, salida, fin = orden.split("\n"), [], None
    for linea in lineas:
        if fin is not None:
            if linea.strip() == fin:
                fin = None
            continue
        salida.append(linea)
        encontrado = HEREDOC.search(linea)
        if encontrado:
            fin = encontrado.group(2)
    return "\n".join(salida)


def ordenes_simples(orden):
    """Divide la orden en órdenes simples (por ;, &&, ||, |, paréntesis y saltos de línea)."""
    lector = shlex.shlex(quitar_heredocs(orden).replace("\n", " ; "), posix=True, punctuation_chars=True)
    lector.whitespace_split = True
    lector.commenters = ""
    simples, actual = [], []
    for token in lector:
        if token and all(c in PUNTUACION for c in token):
            if "<" in token or ">" in token:
                actual.append(token)  # redirección: se queda en la orden
                continue
            simples.append(actual)
            actual = []
        else:
            actual.append(token)
    simples.append(actual)
    return [s for s in simples if s]


def desenvolver(argumentos):
    """Quita asignaciones y envoltorios (env, timeout, time, nice, sudo, command)."""
    argumentos, asignaciones = list(argumentos), []
    while argumentos:
        primero = argumentos[0]
        if ASIGNACION.match(primero):
            asignaciones.append(argumentos.pop(0))
        elif os.path.basename(primero) in ("env", "time", "nice", "sudo", "command", "nohup"):
            argumentos.pop(0)
            while argumentos and argumentos[0].startswith("-"):
                argumentos.pop(0)
        elif os.path.basename(primero) == "timeout":
            argumentos.pop(0)
            while argumentos and argumentos[0].startswith("-"):
                argumentos.pop(0)
            if argumentos:
                argumentos.pop(0)  # la duración
        else:
            break
    return argumentos, asignaciones


def evaluar_commit(resto, rama):
    if rama in RAMAS_PRINCIPALES:
        return bloquear(f"commit en {rama}: los commits van en la rama de la tarea")
    if not rama:
        return bloquear("no se pudo saber la rama (¿HEAD separado o carpeta con variables?); "
                        "haz el commit desde la carpeta del repositorio, sin $VARIABLES en cd ni en -C")
    i = 0
    while i < len(resto):
        argumento = resto[i]
        if argumento in COMMIT_CON_VALOR:
            i += 2
            continue
        if argumento == "--amend":
            return preguntar("git commit --amend reescribe el último commit")
        if argumento.startswith("-") and not argumento.startswith("--"):
            for letra in argumento[1:]:
                if letra == "n":
                    return bloquear("git commit -n es --no-verify: pre-commit no se salta")
                if letra in CORTAS_CON_VALOR:
                    break  # el resto del grupo es el valor (-m"mensaje")
        i += 1
    return OK


def evaluar_cambio_de_rama(sub, resto):
    opciones = [a for a in resto if a.startswith("-")]
    nombres = [a for a in resto if not a.startswith("-")]
    crea = {"-b", "-c", "--create"} & set(opciones)
    if "--" in resto or "." in nombres or {"-f", "--force", "-B", "-C", "--discard-changes", "--orphan"} & set(opciones):
        return preguntar(f"git {sub} que descarta cambios o fuerza")
    if crea and nombres and RAMA_TAREA.match(nombres[0]) and len(nombres) <= 2:
        return OK  # crear la rama de la tarea, con punto de partida o sin él
    if len(nombres) == 1 and RAMA_TAREA.match(nombres[0]) and not opciones:
        return OK
    if crea:
        return bloquear("las ramas nuevas siguen el formato faseN/<id>-<nombre>")
    return preguntar(f"git {sub} a una rama que no es de tarea")


def evaluar_git(argumentos, carpeta):
    i = 0
    while i < len(argumentos) and argumentos[i].startswith("-"):
        opcion = argumentos[i]
        if opcion == "-C" and i + 1 < len(argumentos):
            carpeta = os.path.join(carpeta, os.path.expanduser(argumentos[i + 1]))
            i += 2
        elif opcion in ("--no-pager", "-P", "--no-optional-locks", "--paginate", "-p"):
            i += 1
        elif opcion == "-c" or opcion.startswith(("--config-env", "--exec-path")):
            return bloquear("git -c y --exec-path pueden saltarse pre-commit (core.hooksPath)")
        else:
            return preguntar(f"opción de git no reconocida ({opcion})")
    if i == len(argumentos):
        return OK
    sub, resto = argumentos[i], argumentos[i + 1:]
    if any(NO_VERIFY.match(a) for a in resto):
        return bloquear("--no-verify: pre-commit no se salta")
    if sub in PROHIBIDAS:
        return bloquear(f"git {sub} lo hace Santos (integrar.sh) o es irreversible")
    if sub in LECTURA:
        return OK
    if sub == "add":
        if {"-f", "--force"} & set(resto):
            return preguntar("git add -f mete ficheros ignorados (¿.env?)")
        return OK
    if sub == "commit":
        return evaluar_commit(resto, rama_actual(carpeta))
    if sub in ("switch", "checkout"):
        return evaluar_cambio_de_rama(sub, resto)
    if sub == "merge":
        rama = rama_actual(carpeta)
        if rama in RAMAS_PRINCIPALES or not rama:
            return bloquear("git merge en main: integra Santos con scripts/git/integrar.sh")
        return preguntar("git merge en una rama de tarea")
    if sub == "reset":
        if "--hard" in resto or "--merge" in resto or "--keep" in resto:
            return bloquear("git reset --hard es irreversible")
        return preguntar("git reset cambia el índice o la rama")
    if sub == "tag":
        return OK if not resto or resto[0] in ("-l", "--list") else bloquear("git tag, solo para listar")
    if sub == "branch":
        if {"-D", "--force"} & set(resto) or ("-d" in resto and "-f" in resto):
            return bloquear("git branch -D borra ramas sin fusionar")
        listar = {"--list", "-l", "--contains", "--no-contains", "--merged", "--no-merged",
                  "--points-at", "--show-current", "-a", "-r", "-v", "-vv", "--all", "--remotes"}
        nombres = [a for a in resto if not a.startswith("-")]
        if not nombres or listar & set(resto):
            if not ({"-d", "--delete", "-m", "-M", "-c", "-C", "--move", "--copy"} & set(resto)):
                return OK
        return preguntar("git branch que crea, borra o mueve ramas")
    if sub == "reflog":
        return preguntar("git reflog expire/delete cambia el repositorio") if resto[:1] in (["expire"], ["delete"]) else OK
    if sub == "stash":
        return OK if resto[:1] in (["list"], ["show"]) else preguntar("git stash cambia el árbol de trabajo")
    if sub == "worktree":
        return OK if resto[:1] == ["list"] else preguntar("git worktree cambia los árboles de trabajo")
    if sub == "config":
        if any("hookspath" in a.lower() for a in resto):
            return bloquear("core.hooksPath se salta pre-commit")
        leer = ("--get", "--get-all", "--get-regexp", "--list", "-l", "--show-origin")
        return OK if resto[:1] and resto[0] in leer else preguntar("git config que escribe")
    if sub == "remote":
        return OK if resto[:1] in ([], ["-v"], ["show"], ["get-url"]) else preguntar("git remote que cambia remotos")
    return preguntar(f"git {sub} puede cambiar el repositorio")


def variable_vetada(asignacion):
    """SKIP, PRE_COMMIT_ALLOW_NO_CONFIG y las GIT_* pueden saltarse pre-commit o cambiar el repo."""
    nombre = asignacion.split("=", 1)[0]
    return "=" in asignacion and (nombre in ("SKIP", "PRE_COMMIT_ALLOW_NO_CONFIG") or nombre.startswith("GIT_"))


def decidir(orden, cwd):
    """Devuelve ("ok" | "preguntar" | "bloquear", motivo) para una orden de Bash."""
    if not re.search(r"\bgit\b|integrar\.sh|autonomo\.sh", orden):
        return OK
    if "`" in quitar_heredocs(orden):  # en un here-doc es texto; fuera, puede ejecutar git
        return preguntar("git con comillas invertidas: no se puede revisar")
    try:
        simples = ordenes_simples(orden)
    except ValueError:
        return preguntar("no se pudo analizar una orden con git (comillas sin cerrar)")
    resultado, carpeta, contaminado = OK, cwd, False
    for simple in simples:
        argumentos, asignaciones = desenvolver(simple)
        contaminado = contaminado or any(map(variable_vetada, asignaciones))
        if not argumentos:
            continue
        programa = os.path.basename(argumentos[0])
        if programa in ("export", "declare", "typeset", "readonly", "local"):
            contaminado = contaminado or any(map(variable_vetada, argumentos[1:]))
            continue
        if programa == "cd":
            destino = next((a for a in argumentos[1:] if not a.startswith("-")), os.path.expanduser("~"))
            carpeta = os.path.join(carpeta, os.path.expandvars(os.path.expanduser(destino)))
            continue
        if programa in INTEGRADORES or (programa in ("bash", "sh", "zsh", "dash", "env", "nohup", "timeout", "setsid")
                                        and any(os.path.basename(a) in INTEGRADORES for a in argumentos[1:])):
            return bloquear("integrar.sh y autonomo.sh los lanza Santos o autonomo.sh, nunca Claude (0.16)")
        if programa in ("bash", "sh", "zsh", "dash", "eval", "xargs") and any(
                re.search(r"\bgit\b", a) for a in argumentos[1:]):
            decision = preguntar(f"git dentro de {programa}: no se puede revisar")
        elif programa != "git":
            continue
        elif contaminado:
            decision = bloquear("SKIP y las variables GIT_ pueden saltarse pre-commit")
        else:
            decision = evaluar_git(argumentos[1:], carpeta)
        if decision[0] == "bloquear":
            return decision
        if decision[0] == "preguntar" and resultado[0] == "ok":
            resultado = decision
    return resultado


def main():
    try:
        datos = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        print("No se pudo leer la entrada del hook; se bloquea por seguridad.", file=sys.stderr)
        return 2
    orden = (datos.get("tool_input") or {}).get("command")
    if not isinstance(orden, str):
        return 0
    decision, motivo = decidir(orden, datos.get("cwd") or os.getcwd())
    if decision == "bloquear":
        print(f"Bloqueado (guarda de git): {motivo}.", file=sys.stderr)
        return 2
    if decision == "preguntar":
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "ask",
                "permissionDecisionReason": f"Guarda de git: {motivo}.",
            }
        }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
