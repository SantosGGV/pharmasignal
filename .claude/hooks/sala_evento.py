#!/usr/bin/env python3
"""Hook de la sala de control (0.17): apunta cada evento en una línea JSON y sale.

Se declara en .claude/settings.json para todos los eventos, asíncrono y lanzado
con «python3 -I -S»: solo biblioteca estándar, nada de src/, sin red y sin
procesos aparte. Objetivo: menos de 10 ms por evento.

Escribe en $PHARMASIGNAL_PRIVADO/sala/eventos-AAAA-MM-DD.jsonl (0600, carpeta
0700) una línea con ts, sesion, evento, agente, agente_id, herramienta,
resumen, rama, tarea, resultado y uso_id. Nunca guarda la respuesta de una
herramienta ni el contenido de un fichero.

Saneado antes de escribir: tokens con forma de secreto, NOMBRE=valor, correos,
rutas de la carpeta personal y de la privada, caracteres de control y recorte.
La lista privada de términos no se lee nunca: se comparan huellas con sal
(sala/terminos.sha256, que escribe herramientas/sala/preparar_terminos.py). Si
una línea contiene un término, solo queda una línea mínima «descartado»; si
faltan las huellas o son más viejas que la lista, la línea va sin texto libre.

Siempre sale con 0 y sin escribir nada en pantalla: la sala nunca bloquea al
equipo. La retención de 30 días la aplica el servidor, no el hook.
"""
import datetime
import hashlib
import json
import os
import re
import sys
import unicodedata

# Espejo de [sala] en config.toml (tests/test_sala_evento.py comprueba que coinciden):
# el hook no importa src/config.py para no pagar tomllib en cada evento.
CARPETA = "sala"
RESUMEN_MAX = 160
LINEA_MAX = 1024
ENTRADA_MAX = 1_000_000

FICHERO_HUELLAS = "terminos.sha256"
LISTA_PRIVADA = "terminos_prohibidos.txt"

SECRETOS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)", re.S),
    re.compile(r"\b(sk|rk|pk)-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bxox[abposr]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{12,}"),
    re.compile(r"(?i)[\"']?\b(password|passwd|pwd|token|secret|secreto|api[_-]?key|clave|contraseña)\b[\"']?\s*[:=]\s*"
               r"(?!<valor>)(\"[^\"]*\"|'[^']*'|\S+)"),
    # Opciones de línea de órdenes y cabeceras con credenciales (saneado heurístico, ver LEEME).
    re.compile(r"(?i)--?(password|passwd|pass|token|secret(-key)?|api-?key|clave|auth)[ =]\S+"),
    re.compile(r"(?i)(?<!\S)(-u|--user)\s+[^\s:]+:\S+"),
    re.compile(r"(?i)\bsshpass\s+-p\s*\S+"),
    re.compile(r"(?i)\b(mysql|mysqldump|mysqladmin)\b[^|;&]*?\s-p\S+"),
    re.compile(r"(?i)\b(authorization|cookie|set-cookie|x-[a-z0-9-]*(auth|token|key|secret)[a-z0-9-]*)\s*:\s*[^'\"\n]+"),
    re.compile(r"(?i)\b[a-z][a-z0-9+.\-]*://[^/\s:@]+:[^/\s@]+@"),
    re.compile(r"(?i)\b(docker|podman)\s+login\b[^|;&]*?\s(-p|--password)[\s=]*\S+"),
    re.compile(r"\b[A-Fa-f0-9]{32,}\b"),
    # Base64 largo con dígitos, minúsculas y mayúsculas (así no se come rutas largas).
    re.compile(r"(?=[A-Za-z0-9+/_\-]*\d)(?=[A-Za-z0-9+/_\-]*[a-z])(?=[A-Za-z0-9+/_\-]*[A-Z])"
               r"\b[A-Za-z0-9+/_\-]{40,}={0,2}"),
]
ASIGNACION = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)=(\"[^\"]*\"|'[^']*'|\S+)")
CORREO = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
WINDOWS = re.compile(r"(?i)(/mnt/[a-z]/Users/|[A-Z]:\\Users\\)[^/\\\s]+")
HOME = re.compile(r"/home/[^/\s]+")
CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
TAREA = re.compile(r"^fase\d+/(\d+\.\d+)-")


def privada():
    valor = os.environ.get("PHARMASIGNAL_PRIVADO", "")
    if not valor or not os.path.isabs(valor) or not os.path.isdir(valor):
        return None
    return os.path.realpath(valor)


def sanear(texto, privado, maximo=RESUMEN_MAX):
    """Quita secretos, valores de variables, correos y rutas personales; recorta a «maximo».

    Sanea la línea entera antes de recortar, para que ningún secreto quede partido."""
    if not texto:
        return ""
    texto = str(texto)[: max(maximo * 4, 4000)]
    texto = CONTROL.sub(" ", texto)
    texto = ASIGNACION.sub(lambda m: f"{m.group(1)}=<valor>", texto)
    for patron in SECRETOS:
        texto = patron.sub("<secreto>", texto)
    texto = CORREO.sub("<correo>", texto)
    if privado:
        texto = texto.replace(privado, "<privado>")
    casa = os.path.expanduser("~")
    if casa and casa != "/":
        texto = texto.replace(casa + "/pharmasignal_privado", "<privado>")
        texto = texto.replace(casa, "~")
    texto = texto.replace("~/pharmasignal_privado", "<privado>")
    texto = WINDOWS.sub(lambda m: m.group(1) + "<usuario>", texto)
    texto = HOME.sub("~", texto)
    texto = " ".join(texto.split())
    if len(texto) > maximo:
        texto = texto[: maximo - 1] + "…"
    return texto


def normalizar(texto):
    return unicodedata.normalize("NFC", texto).lower()


def cargar_huellas(privado):
    """(sal, {longitud: {huellas}}) o None si faltan o son más viejas que la lista."""
    ruta = os.path.join(privado, CARPETA, FICHERO_HUELLAS)
    try:
        st = os.stat(ruta)
        try:
            if os.stat(os.path.join(privado, LISTA_PRIVADA)).st_mtime_ns > st.st_mtime_ns:
                return None
        except OSError:
            pass
        with open(ruta, encoding="ascii") as f:
            cabecera = f.readline().split()
            if len(cabecera) != 2 or cabecera[0] != "sal":
                return None
            sal = bytes.fromhex(cabecera[1])
            por_longitud = {}
            for linea in f:
                partes = linea.split()
                if len(partes) == 2:
                    por_longitud.setdefault(int(partes[0]), set()).add(partes[1])
        return sal, por_longitud
    except (OSError, ValueError):
        return None


def contiene_termino(texto, huellas):
    """Misma semántica que grep -iF: alguna subcadena coincide con un término."""
    sal, por_longitud = huellas
    texto = normalizar(texto)
    base = hashlib.sha256(sal)
    for longitud, conjunto in por_longitud.items():
        for i in range(len(texto) - longitud + 1):
            h = base.copy()
            h.update(texto[i:i + longitud].encode("utf-8"))
            if h.hexdigest() in conjunto:
                return True
    return False


def rama_de(carpeta):
    """La rama leyendo .git/HEAD (también en un worktree), sin lanzar git."""
    actual = os.path.abspath(carpeta or ".")
    for _ in range(20):
        punto_git = os.path.join(actual, ".git")
        try:
            if os.path.isfile(punto_git):
                with open(punto_git, encoding="utf-8") as f:
                    destino = f.read().strip()
                if not destino.startswith("gitdir:"):
                    return ""
                destino = destino[len("gitdir:"):].strip()
                punto_git = destino if os.path.isabs(destino) else os.path.join(actual, destino)
            if os.path.isdir(punto_git):
                with open(os.path.join(punto_git, "HEAD"), encoding="utf-8") as f:
                    cabeza = f.read().strip()
                return cabeza[len("ref: refs/heads/"):] if cabeza.startswith("ref: refs/heads/") else "(detached)"
        except OSError:
            return ""
        padre = os.path.dirname(actual)
        if padre == actual:
            return ""
        actual = padre
    return ""


def relativa(ruta, raiz):
    ruta = str(ruta or "")
    if raiz and ruta.startswith(raiz.rstrip("/") + "/"):
        return ruta[len(raiz.rstrip("/")) + 1:]
    return ruta


def resumen_herramienta(nombre, entrada, raiz):
    entrada = entrada if isinstance(entrada, dict) else {}
    if nombre == "Bash":
        return entrada.get("command", "")
    if nombre in ("Read", "Edit", "Write", "NotebookEdit", "MultiEdit"):
        return relativa(entrada.get("file_path") or entrada.get("notebook_path"), raiz)
    if nombre in ("Grep", "Glob"):
        return entrada.get("pattern", "")
    if nombre in ("Agent", "Task"):
        return f"{entrada.get('subagent_type') or 'general'}: {entrada.get('description', '')}"
    if nombre == "WebFetch":
        url = str(entrada.get("url", ""))
        m = re.match(r"^[a-z]+://([^/?#]+)", url)
        return m.group(1).rsplit("@", 1)[-1] if m else ""
    if nombre == "WebSearch":
        return entrada.get("query", "")
    if nombre == "Skill":
        return entrada.get("skill", "")
    return ""


def resultado_de(evento, datos):
    if evento == "PreToolUse":
        return "inicio"
    if evento == "PostToolUseFailure":
        return "error"
    if evento == "PostToolUse":
        respuesta = datos.get("tool_response")
        if isinstance(respuesta, str):
            return "error"
        if isinstance(respuesta, dict) and (respuesta.get("is_error") or respuesta.get("error")
                                            or respuesta.get("interrupted")):
            return "error"
        return "ok"
    if evento == "Notification":
        return "permiso" if datos.get("notification_type") == "permission_prompt" else "aviso"
    if evento in ("Stop", "SubagentStop"):
        mensaje = str(datos.get("last_assistant_message") or "").lstrip()
        return "cierre" if mensaje.startswith("## Cierre de la tarea") else "fin"
    if evento == "SessionStart":
        return str(datos.get("source") or "inicio")
    if evento == "SessionEnd":
        return str(datos.get("reason") or "fin")
    if evento in ("PreCompact", "PostCompact"):
        return str(datos.get("trigger") or "")
    return ""


def texto_libre(evento, datos, raiz):
    if evento in ("PreToolUse", "PostToolUse", "PostToolUseFailure"):
        return resumen_herramienta(datos.get("tool_name", ""), datos.get("tool_input"), raiz)
    if evento == "UserPromptSubmit":
        return datos.get("prompt", "")
    if evento == "Notification":
        return f"{datos.get('notification_type') or ''}: {datos.get('title') or datos.get('message') or ''}"
    if evento in ("Stop", "SubagentStop"):
        return str(datos.get("last_assistant_message") or "")[:RESUMEN_MAX * 2]
    return ""


def construir(datos, privado, huellas, ahora):
    evento = str(datos.get("hook_event_name") or "")
    raiz = os.environ.get("CLAUDE_PROJECT_DIR") or str(datos.get("cwd") or "")
    rama = rama_de(raiz)
    m = TAREA.match(rama)
    linea = {
        "ts": ahora.isoformat(timespec="seconds"),
        "sesion": str(datos.get("session_id") or "")[:8],
        "evento": evento,
        "agente": str(datos.get("agent_type") or "principal")[:40],
        "agente_id": str(datos.get("agent_id") or "")[:24],
        "herramienta": str(datos.get("tool_name") or "")[:60],
        "resumen": "",
        "rama": rama[:80],
        "tarea": m.group(1) if m else "",
        "resultado": resultado_de(evento, datos),
        "uso_id": str(datos.get("tool_use_id") or "")[-24:],
    }
    if evento == "SubagentStart" and not linea["herramienta"]:
        linea["herramienta"] = "Agent"
    if huellas is None:
        # Falla cerrado: sin huellas al día no hay texto libre.
        linea["rama"] = ""
        linea["tarea"] = ""
        return linea
    # Se compara con la lista antes de recortar: un término partido en el corte no deja su comienzo.
    margen = max(huellas[1], default=0)
    largo = sanear(texto_libre(evento, datos, raiz), privado, RESUMEN_MAX + margen)
    libre = "\n".join([largo, linea["rama"], linea["agente"], linea["herramienta"]])
    if contiene_termino(libre, huellas):
        return {"ts": linea["ts"], "evento": evento, "resultado": "descartado"}
    linea["resumen"] = largo if len(largo) <= RESUMEN_MAX else largo[: RESUMEN_MAX - 1] + "…"
    return linea


def escribir(privado, linea, ahora):
    carpeta = os.path.join(privado, CARPETA)
    os.makedirs(carpeta, mode=0o700, exist_ok=True)
    if os.stat(carpeta).st_mode & 0o077:
        os.chmod(carpeta, 0o700)
    ruta = os.path.join(carpeta, f"eventos-{ahora.date().isoformat()}.jsonl")
    datos = json.dumps(linea, ensure_ascii=False, separators=(",", ":"))
    if len(datos.encode("utf-8")) > LINEA_MAX:
        linea["resumen"] = linea.get("resumen", "")[:40]
        datos = json.dumps(linea, ensure_ascii=False, separators=(",", ":"))
    fd = os.open(ruta, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, (datos + "\n").encode("utf-8"))
    finally:
        os.close(fd)


def main():
    try:
        privado = privada()
        if privado is None:
            return
        datos = json.loads(sys.stdin.read(ENTRADA_MAX) or "{}")
        if not isinstance(datos, dict):
            return
        ahora = datetime.datetime.now().astimezone()
        linea = construir(datos, privado, cargar_huellas(privado), ahora)
        escribir(privado, linea, ahora)
    except Exception:  # nosec B110 - la sala nunca bloquea al equipo
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
