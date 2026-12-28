#!/usr/bin/env python3
"""Hook PreToolUse de rendimiento del equipo (0.20, ADR 0106).

Dos reglas que antes solo estaban escritas:
1. Bash: nada de esperas a ciegas. Un `sleep` de más de SLEEP_MAX_S segundos fuera
   de un bucle con condición se deniega («sleep 600; echo hecho»). Lo largo se lanza
   en segundo plano y se retoma con su aviso de fin; si hay que esperar en primer
   plano, una sola orden que acabe cuando acabe el proceso, con tope: un bucle
   `until`/`while` dentro de `timeout N`, o un `for` acotado.
2. Agent: todo encargo lleva subagent_type. En modo autónomo
   (PHARMASIGNAL_AUTONOMO=1) tiene que ser un agente del equipo (.claude/agents).

No es una guarda de seguridad: si la entrada no se entiende, deja pasar (sale con 0
sin decidir). Solo usa la biblioteca estándar.
"""
import json
import os
import re
import shlex
import sys

# Segundos de sleep que se toleran fuera de un bucle (dar tiempo a que un proceso arranque).
SLEEP_MAX_S = 5
SEPARADORES = {";", "&&", "||", "|", "&", "\n", "(", ")", "{", "}", "then", "do", "else", "elif", "!", "|&"}
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
UNIDADES = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
AYUDA_SLEEP = ("Espera a ciegas (0.20): lanza lo largo con run_in_background y retómalo con su aviso de fin; "
               "a un subagente no se le espera, avisa él. Si hay que esperar en primer plano, una sola orden que "
               "termine en cuanto acabe el proceso o aparezca su «rc=», con tope, por ejemplo "
               "timeout 900 bash -c 'until grep -q rc= LOG; do sleep 10; done'.")


def separa(ficha):
    """Operador o palabra que cierra una orden simple («);» sale junto con shlex)."""
    return ficha in SEPARADORES or ficha in ("done", "fi", "esac") or set(ficha) <= set(";&|()")


def decidir_deny(motivo):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": motivo}}, ensure_ascii=False))
    return 0


def quitar_heredocs(orden):
    """Quita el cuerpo de los heredocs: es texto, no órdenes."""
    lineas, fuera, fin = orden.split("\n"), [], None
    for linea in lineas:
        if fin is not None:
            if linea.strip() == fin:
                fin = None
            continue
        encontrado = HEREDOC.search(linea)
        if encontrado:
            fin = encontrado.group(2)
        fuera.append(linea)
    return "\n".join(fuera)


def fichas(orden):
    lexer = shlex.shlex(quitar_heredocs(orden).replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
    lexer.whitespace_split = True
    lexer.commenters = "#"
    return list(lexer)


def segundos(argumentos):
    """Duración total de sleep (GNU suma sus argumentos); None si no es un número literal."""
    total = 0.0
    for argumento in argumentos:
        encontrado = re.fullmatch(r"(\d+(?:\.\d+)?)([smhd]?)", argumento)
        if not encontrado:
            return None
        total += float(encontrado.group(1)) * UNIDADES[encontrado.group(2)]
    return total


def espera_a_ciegas(orden, tope_fuera=False):
    """Devuelve el sleep a ciegas que encuentre, o None. Entra en los `bash -c` y `sh -c`."""
    try:
        lista = fichas(orden)
    except ValueError:
        return None  # comillas sin cerrar: que lo diga bash
    con_tope = tope_fuera or "timeout" in lista
    bucles = []  # pila: «for», «while» o «until» de cada bucle abierto
    pendiente = None
    posicion_orden = True
    i = 0
    while i < len(lista):
        ficha = lista[i]
        if posicion_orden and ficha in ("for", "while", "until", "select"):
            pendiente = ficha
        elif posicion_orden and ficha == "do" and pendiente:
            bucles.append(pendiente)
            pendiente = None
        elif posicion_orden and ficha == "done" and bucles:
            bucles.pop()
        elif posicion_orden and ficha == "sleep":
            argumentos = []
            j = i + 1
            while j < len(lista) and not separa(lista[j]):
                argumentos.append(lista[j])
                j += 1
            duracion = segundos(argumentos)
            acotado = bool(bucles) and (all(b == "for" for b in bucles) or con_tope)
            if not acotado and (duracion is None or duracion > SLEEP_MAX_S):
                return " ".join(["sleep"] + argumentos)
        if i >= 2 and lista[i - 1] == "-c" and lista[i - 2] in ("bash", "sh"):
            dentro = espera_a_ciegas(ficha, con_tope)
            if dentro:
                return dentro
        if separa(ficha):
            posicion_orden = True
        elif posicion_orden and (ficha in ("timeout", "nohup", "time", "exec", "command", "env")
                                 or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", ficha)
                                 or (ficha.startswith("-") and i > 0 and lista[i - 1] in ("timeout", "env"))
                                 or (i > 0 and lista[i - 1] == "timeout" and re.fullmatch(r"[\d.]+[smhd]?", ficha))):
            posicion_orden = True  # envoltorios: la orden de verdad viene después
        else:
            posicion_orden = False
        i += 1
    return None


def agentes_del_equipo(entrada):
    proyecto = os.environ.get("CLAUDE_PROJECT_DIR") or entrada.get("cwd") or os.getcwd()
    carpeta = os.path.join(proyecto, ".claude", "agents")
    try:
        return {nombre[:-3] for nombre in os.listdir(carpeta) if nombre.endswith(".md")}
    except OSError:
        return set()


def main():
    try:
        entrada = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if not isinstance(entrada, dict):
        return 0
    herramienta = entrada.get("tool_name", "")
    datos = entrada.get("tool_input") or {}
    if not isinstance(datos, dict):
        return 0
    if herramienta == "Bash":
        orden = datos.get("command")
        if isinstance(orden, str):
            encontrada = espera_a_ciegas(orden)
            if encontrada:
                return decidir_deny(f"«{encontrada}». {AYUDA_SLEEP}")
    elif herramienta in ("Agent", "Task"):
        tipo = datos.get("subagent_type")
        if not isinstance(tipo, str) or not tipo.strip():
            return decidir_deny("Encargo sin especialidad (0.20): di siempre subagent_type, un agente del equipo "
                                "(.claude/agents) o Explore para buscar en el código.")
        if os.environ.get("PHARMASIGNAL_AUTONOMO") == "1":
            equipo = agentes_del_equipo(entrada)
            if tipo.strip() not in equipo:
                return decidir_deny(f"En modo autónomo el supervisor solo encarga a agentes del equipo "
                                    f"(.claude/agents): «{tipo}» no lo es.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
