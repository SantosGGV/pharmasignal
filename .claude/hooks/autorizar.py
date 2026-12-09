#!/usr/bin/env python3
"""Hook de autorización (0.16, ADR 0074): resuelve los permisos sin preguntar a Santos.

Va en dos eventos, para todas las sesiones y agentes:

- PreToolUse (todas las herramientas): solo deniega. Si la llamada toca una
  puerta dura (P1–P6 del kit v5) o una de las guardas de la 0.16, la para con
  un motivo que nombra la puerta. Si no, no dice nada y sigue el flujo normal.
- PermissionRequest: cualquier petición de permiso que llegue de todos modos la
  aprueba si no es una puerta y la deniega si lo es. Las herramientas MCP
  (servicios externos) no las resuelve: en interactivo pregunta Claude Code y
  en autonomo.sh (--permission-prompts none) se deniegan solas.

Cada decisión de PermissionRequest y cada denegación se anotan en
$PHARMASIGNAL_PRIVADO/autorizaciones.log (0600), saneadas y recortadas a 200
caracteres. Las listas de dominios y de ficheros de la maquinaria se leen de
la sección [autonomia] del config.toml de la copia instalada de solo lectura
(~/.local/lib/pharmasignal, la instala Santos con autonomo.sh --instalar) y, si
no la hay, de origin/main:config.toml; nunca del árbol de trabajo, para que una
rama no pueda ampliarlas para sí misma. Sin ninguna de las dos, la red de Bash
solo sale a 127.0.0.1 y la maquinaria es la mínima de abajo. Los dominios se
comparan exactos, sin subdominios. Ante cualquier duda o error, deniega: se para
el agente, no Santos.

En modo autónomo (PHARMASIGNAL_AUTONOMO=1, lo pone autonomo.sh) es de lista
blanca: Edit y Write solo dentro del repositorio (salvo la maquinaria) y en
cuatro ficheros privados; Read de lo privado, solo esos y los rastros; nada de
gh ni de MCP; WebFetch solo a los dominios exactos de [autonomia].

Las reglas deny de settings.json y guarda_git.py siguen por encima de todo; este
hook reutiliza guarda_git.decidir para git. Igual que la guarda, evita errores
y no es una jaula: la jaula es el sandbox de Bash.
"""
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guarda_git  # noqa: E402
import saneado  # noqa: E402

# Los números de este hook (200 caracteres del registro, 168 h de VACUUM) no son umbrales de
# método sino reglas de CLAUDE.md, y el hook corre aislado (python3 -I) sin src/config.py: van fijos.
RESUMEN_MAX = 200
INSTALADA = os.path.expanduser("~/.local/lib/pharmasignal")
# Ficheros privados que el equipo puede escribir y leer en modo autónomo.
PRIVADOS_ESCRIBIBLES = {"estado.md", "hoja_de_ruta.md", "supervisor.log", "progreso.json"}
PRIVADOS_LEGIBLES = PRIVADOS_ESCRIBIBLES | {"PHARMASIGNAL_KIT_v5_AUTONOMIA_TOTAL.md"}
# Ficheros de la carpeta personal que ninguna sesión edita: ejecutan código o guardan credenciales.
CASA_VETADA = [".bashrc", ".profile", ".bash_profile", ".bash_login", ".zshrc", ".local/lib/pharmasignal",
               ".local/bin", ".config", ".ssh", ".gnupg", ".git-credentials", ".gitconfig", ".netrc",
               ".claude/settings.json", ".claude/settings.local.json", ".claude/.credentials.json", ".cache/pre-commit"]
# Programas que salen de la jaula, cambian el sistema o son servicios: nunca desde Claude.
VETADOS = {"sudo", "su", "doas", "docker", "docker-compose", "podman", "systemctl", "systemd-run", "crontab", "at",
           "tailscale", "ssh", "scp", "sftp", "nsenter", "chroot", "unshare", "bwrap", "pkexec", "mount", "umount",
           "chown", "setfacl"}
LOG = "autorizaciones.log"
# Si origin/main no trae [autonomia], esta es la maquinaria mínima (prefijos).
MAQUINARIA_MINIMA = [".claude/", "CLAUDE.md", "scripts/git/", "scripts/autonomo.sh", "scripts/autonomo.py",
                     ".pre-commit-config.yaml"]
PRIVADOS = re.compile(r"terminos_prohibidos\.txt|horas\.csv|horas_sesiones\.csv|autonomo/token\b")
EDICION = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
# Subórdenes de gh de solo lectura; el resto publica o cambia GitHub (P1).
GH_LECTURA = {("run", "list"), ("run", "view"), ("run", "watch"), ("pr", "view"), ("pr", "list"),
              ("pr", "checks"), ("auth", "status"), ("repo", "view"), ("issue", "view"), ("issue", "list")}
# De los «preguntar» de guarda_git, los únicos que el equipo decide solo: reversibles y en la rama
# de tarea. Todo lo demás que la guarda pregunta (reset, amend, branch -m, worktree, config, remote,
# opciones globales raras…) se deniega (revisión de seguridad de la 0.16, punto 5).
GIT_APROBABLES = {"cherry-pick", "revert", "restore", "rm", "mv"}
STASH_APROBABLES = {"push", "pop", "apply", "list", "show"}
INSTALADORES = re.compile(
    r"^\s*(?:(?:python3?\s+-m\s+)?pip3?\s+install\b|uv\s+(?:pip\s+install|add)\b|poetry\s+add\b"
    r"|conda\s+install\b|apt(?:-get)?\s+install\b|npm\s+(?:install|i)\b|pipx\s+install\b)")
BLOQUEO_PERMITIDO = re.compile(r"^(?:python3?\s+-m\s+)?pip3?\s+install\s+(?:-q\s+)?-r\s+requirements[\w.-]*\.txt\s*$")
URL = re.compile(r"\b(?:https?|ftp|git|ssh)://(?:[^@/\s'\"]+@)?([A-Za-z0-9.-]+)", re.I)
SCP = re.compile(r"\b[\w.-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,}):")
DESCARGAS = re.compile(r"(?:^|[\s;&|(/])(?:curl|wget|aria2c|nc|ncat|socat|rsync|ftp)\b")
BORRADO = re.compile(r"(?:^|[\s;&|(/])(?:rm|rmdir|mv|shred|truncate|unlink)\b|-delete\b|rmtree|os\.remove|\.unlink\(")
TABLAS = re.compile(r"data/(?:raw|bronce|plata|oro|ejecuciones)\b|_delta_log")
VACUUM = re.compile(r"vacuum", re.I)
RETAIN = re.compile(r"retain\s+(\d+(?:\.\d+)?)\s*hours?", re.I)
RETENCION = re.compile(r"retention_hours\s*=\s*(\d+(?:\.\d+)?)", re.I)
SIN_CONTROL = re.compile(r"enforce_retention_duration\s*=\s*False|retentionDurationCheck\.enabled\D{0,10}false", re.I)
LANZA_CLAUDE = re.compile(r"(?:^|[\s;&|(/])(?:claude|autonomo\.sh|integrar\.sh)(?:\s|$|;|&|\|)")
LOCALES = {"localhost", "127.0.0.1", "::1"}


class Denegar(Exception):
    pass


class Pasar(Exception):
    """No se resuelve aquí: en interactivo pregunta Claude Code a Santos; en autonomo.sh se deniega solo."""


# Credenciales y secretos que no se leen con ninguna herramienta, en ningún modo (revisión de
# seguridad de la 0.16, segunda vuelta, punto 1): Read, Grep y Glob van fuera del sandbox.
CREDENCIALES = [".claude/.credentials.json", ".ssh", ".gnupg", ".config/gh", ".git-credentials", ".netrc",
                ".local/lib/pharmasignal/gitconfig", ".docker/config.json", ".aws", ".kube"]
# En interactivo, editar esto no lo aprueba el hook: lo pregunta Claude Code a Santos (puntos 3 y 4).
REGLAS = [".claude/", "CLAUDE.md", "scripts/git/", "scripts/autonomo.sh", "scripts/autonomo.py",
          ".pre-commit-config.yaml", ".git/", ".github/"]


def privada():
    return saneado.privada()


def raiz_repo(cwd):
    try:
        salida = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True,
                                text=True, timeout=5)
        return salida.stdout.strip() if salida.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def leer_autonomia(cwd):
    """[autonomia] de la copia instalada o, si no la hay, de origin/main:config.toml; {} si no se puede leer."""
    instalada = os.path.join(INSTALADA, "config.toml")
    if os.path.isfile(instalada):
        try:
            with open(instalada, "rb") as fichero:
                return tomllib.load(fichero).get("autonomia", {}) or {}
        except (OSError, tomllib.TOMLDecodeError):
            return {}
    if os.environ.get("PHARMASIGNAL_AUTONOMO") == "1":
        return {}  # en modo autónomo solo vale la copia instalada
    try:
        salida = subprocess.run(["git", "show", "origin/main:config.toml"], cwd=cwd, capture_output=True,
                                text=True, timeout=5)
        if salida.returncode != 0:
            return {}
        return tomllib.loads(salida.stdout).get("autonomia", {}) or {}
    except (OSError, subprocess.SubprocessError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return {}


def dominio_admitido(host, dominios):
    host = host.lower().rstrip(".")
    return host in LOCALES or host in {d.lower() for d in dominios}


def relativa(ruta, raiz):
    if not ruta:
        return ""
    absoluta = os.path.realpath(os.path.expanduser(ruta))
    if raiz and (absoluta == raiz or absoluta.startswith(raiz.rstrip("/") + "/")):
        return os.path.relpath(absoluta, raiz)
    return absoluta


def en_lista(rel, prefijos):
    """Una entrada que acaba en «/» es una carpeta; las demás, prefijos de la ruta."""
    return any(rel == p.rstrip("/") or rel.startswith(p) for p in prefijos)


def evaluar_bash(orden, cwd, autonomo, conf):
    """Lanza Denegar con el motivo si la orden toca una puerta; si no, devuelve
    "aprobar" o "dudosa" (una orden git que guarda_git pregunta y no está en la lista)."""
    if PRIVADOS.search(guarda_git.quitar_heredocs(orden)):  # el texto de un here-doc no abre ficheros
        raise Denegar("P6: la lista privada, las horas y el token de autonomo.sh no se abren desde Claude")
    if lanza_claude(orden):
        raise Denegar("Claude no lanza otro claude, autonomo.sh ni integrar.sh (0.16, ADR 0075)")
    if usa_programa(orden, VETADOS):
        raise Denegar("sudo, docker, systemd, cron, ssh, tailscale y similares salen de la jaula: los lanza Santos")
    if usa_programa(orden, {"gh"}):
        if autonomo:
            raise Denegar("P1: en modo autónomo no hay gh; el CI lo vigila integrar.sh --auto")
        for simple in guarda_git.ordenes_simples(orden):
            argumentos, _ = guarda_git.desenvolver(simple)
            if not argumentos:
                continue
            if os.path.basename(argumentos[0]) == "gh":
                resto = [a for a in argumentos[1:] if not a.startswith("-")]
                if tuple(resto[:2]) not in GH_LECTURA:
                    raise Denegar("P1: gh que publica o cambia GitHub (releases, PR, repos); solo lectura del CI")
            elif os.path.basename(argumentos[0]) in ENVOLTORIOS:
                raise Denegar("P1: gh dentro de otra orden (bash -c, env…) no se puede revisar")
    if TABLAS.search(orden) and BORRADO.search(orden):
        raise Denegar("P2: borrar o mover data/raw o tablas Delta; las tablas solo se regeneran con su script")
    if any(TABLAS.search(destino) for destino in destinos_de_escritura(orden)):
        raise Denegar("P2 y regla 6: escribir en data/raw o en tablas Delta a mano; solo las escriben sus scripts")
    if VACUUM.search(orden):
        horas = [float(x) for x in RETAIN.findall(orden) + RETENCION.findall(orden)]
        if SIN_CONTROL.search(orden) or any(h < 168 for h in horas):
            raise Denegar("P2: VACUUM con retención por debajo de 168 h (7 días)")
    for simple in guarda_git.ordenes_simples(orden):
        texto = " ".join(simple).strip()
        if INSTALADORES.search(" " + texto) and not BLOQUEO_PERMITIDO.match(texto):
            raise Denegar("P3 y regla 10: instalar fuera de los bloqueos requirements*.txt (o sudo)")
    hosts = URL.findall(orden) + SCP.findall(orden)
    if hosts or DESCARGAS.search(orden):
        dominios = conf.get("dominios") or []
        fuera = [h for h in hosts if not dominio_admitido(h, dominios)]
        if fuera:
            raise Denegar(f"Red: {fuera[0]} no está en las fuentes de CLAUDE.md ([autonomia].dominios de main)")
    if autonomo:
        maquinaria = conf.get("ficheros_maquinaria") or MAQUINARIA_MINIMA
        for prefijo in maquinaria:
            if prefijo.rstrip("/") in orden and re.search(r"(?:>|\btee\b|\bsed\s+-i|\bcp\b|\bmv\b|\brm\b|\bchmod\b|\bln\b|\btruncate\b)", orden):
                raise Denegar(f"P4: en modo autónomo no se toca la maquinaria ({prefijo}); la cambia Santos")
    decision, motivo = guarda_git.decidir(orden, cwd)
    if decision == "bloquear":
        raise Denegar(f"Guarda de git: {motivo}")
    if decision == "preguntar":
        subs = subordenes_git(orden)
        if subs and all(s in GIT_APROBABLES or s in guarda_git.LECTURA or (s == "stash" and (not r or r[0] in STASH_APROBABLES))
                        for s, r in subs):
            return "aprobar"
        raise Denegar(f"Guarda de git: {motivo} (el equipo solo aprueba cherry-pick, revert, restore, rm, mv y stash)")
    return "aprobar"


LANZADORES = {"claude", "autonomo.sh", "integrar.sh", "autonomo.py"}
ENVOLTORIOS = {"bash", "sh", "zsh", "dash", "env", "nohup", "timeout", "setsid", "exec", "command", "nice",
               "stdbuf", "xargs", "eval", "python", "python3", "npx", "time"}


ESCRITORES_DESTINO_FINAL = {"cp", "install", "ln", "rsync", "mv"}  # el último argumento es el destino


def destinos_de_escritura(orden):
    """Rutas en las que una orden escribe: redirecciones (>, >>, &>), tee, dd of=, sed -i, truncate,
    touch y el destino de cp, install, ln y rsync. Si la orden no se puede analizar, el texto entero."""
    try:
        simples = guarda_git.ordenes_simples(orden)
    except ValueError:
        return [orden]
    destinos = []
    for simple in simples:
        for i, token in enumerate(simple):
            if token in (">", ">>", ">|", "&>", "&>>", "1>", "2>") and i + 1 < len(simple):
                destinos.append(simple[i + 1])
            elif re.match(r"^\d?>>?\S", token):
                destinos.append(re.sub(r"^\d?>>?", "", token))
        argumentos, _ = guarda_git.desenvolver(simple)
        if not argumentos:
            continue
        programa, resto = os.path.basename(argumentos[0]), [a for a in argumentos[1:] if a not in (">", ">>")]
        ficheros = [a for a in resto if not a.startswith("-")]
        if programa in ("tee", "truncate", "touch"):
            destinos += ficheros
        elif programa == "dd":
            destinos += [a[3:] for a in resto if a.startswith("of=")]
        elif programa == "sed" and any(a.startswith(("-i", "--in-place")) for a in resto):
            destinos += ficheros
        elif programa in ESCRITORES_DESTINO_FINAL and ficheros:
            destinos.append(ficheros[-1])
    return destinos


def usa_programa(orden, nombres):
    """¿Alguna orden simple ejecuta uno de esos programas, directo o dentro de un envoltorio
    (bash -c, env, nohup, timeout…)? Mira los programas, no el texto de los here-docs. Si la
    orden no se puede analizar, responde que sí."""
    try:
        simples = guarda_git.ordenes_simples(orden)
    except ValueError:
        return True
    for simple in simples:
        # Los envoltorios que quita desenvolver (sudo, env, nohup…) también cuentan como programa.
        cabeza = [a for a in simple[: len(simple) - len(guarda_git.desenvolver(simple)[0]) + 1]
                  if not guarda_git.ASIGNACION.match(a)]
        if any(os.path.basename(a) in nombres for a in cabeza):
            return True
        argumentos, _ = guarda_git.desenvolver(simple)
        if not argumentos:
            continue
        if os.path.basename(argumentos[0]) in ENVOLTORIOS:
            for argumento in argumentos[1:]:
                palabras = re.split(r"[\s;&|()`]+", argumento)
                if os.path.basename(argumento) in nombres or any(os.path.basename(p) in nombres for p in palabras):
                    return True
    return False


def lanza_claude(orden):
    """Mira los programas de cada orden simple (no el texto de los here-docs): claude, autonomo.sh o
    integrar.sh, directos o dentro de un envoltorio (bash -c, env, nohup, timeout, python…)."""
    try:
        simples = guarda_git.ordenes_simples(orden)
    except ValueError:
        return bool(LANZA_CLAUDE.search(orden))
    for simple in simples:
        argumentos, _ = guarda_git.desenvolver(simple)
        if not argumentos:
            continue
        programa = os.path.basename(argumentos[0])
        if programa in LANZADORES:
            return True
        if programa in ENVOLTORIOS and any(
                os.path.basename(a) in LANZADORES or LANZA_CLAUDE.search(" " + a) for a in argumentos[1:]):
            return True
    return False


def subordenes_git(orden):
    subs = []
    for simple in guarda_git.ordenes_simples(orden):
        argumentos, _ = guarda_git.desenvolver(simple)
        if argumentos and os.path.basename(argumentos[0]) == "git":
            resto = list(argumentos[1:])
            while resto and resto[0].startswith("-"):
                if resto[0] not in ("-C", "--no-pager"):
                    return []  # opciones globales que no se revisan: se deniega
                resto = resto[2:] if resto[0] == "-C" else resto[1:]
            if resto:
                subs.append((resto[0], resto[1:]))
        elif argumentos and os.path.basename(argumentos[0]) in ("bash", "sh", "eval", "xargs"):
            return []
    return subs


def evaluar_ruta(herramienta, ruta, cwd, autonomo, conf):
    privado = privada()
    real = os.path.realpath(os.path.expanduser(ruta or ""))
    if PRIVADOS.search(real):
        raise Denegar("P6: la lista privada, las horas y el token de autonomo.sh no se abren desde Claude")
    privado_real = os.path.realpath(privado) if privado else None
    en_privado = bool(privado_real) and real.startswith(privado_real + "/")
    nombre_privado = os.path.relpath(real, privado_real) if en_privado else ""
    casa = os.path.realpath(os.path.expanduser("~"))
    if real == "/proc" or real.startswith("/proc/"):
        raise Denegar("P6: /proc guarda el entorno de los procesos (tokens); no se lee desde Claude")
    for credencial in CREDENCIALES:
        destino = os.path.join(casa, credencial)
        if real == destino or real.startswith(destino + "/"):
            raise Denegar(f"P6: ~/{credencial} guarda credenciales; no se abre desde Claude")
    if en_privado and nombre_privado.startswith("autonomo/") and herramienta not in EDICION:
        raise Denegar("P6: autonomo/ (token, logs y huellas) solo lo lee autonomo.sh")
    if herramienta not in EDICION:
        if autonomo and en_privado and nombre_privado not in PRIVADOS_LEGIBLES \
                and not nombre_privado.startswith(("sesiones/", "cierres/")):
            raise Denegar("En modo autónomo, de la carpeta privada solo se leen la hoja, el estado y los rastros")
        if autonomo and not en_privado and (real == casa or real.startswith(casa + "/")):
            permitidas = [raiz_repo(cwd), os.environ.get("PHARMASIGNAL_BASE", ""),
                          os.path.join(casa, ".cache", "pharmasignal")]
            if not any(p and (real == os.path.realpath(p) or real.startswith(os.path.realpath(p) + "/"))
                       for p in permitidas):
                raise Denegar("En modo autónomo, de la carpeta personal solo se lee el repositorio y los datos")
        return
    for vetado in CASA_VETADA:
        destino = os.path.join(casa, vetado)
        if real == destino or real.startswith(destino + "/"):
            raise Denegar(f"~/{vetado} ejecuta código o guarda credenciales: no se edita desde Claude")
    raiz = raiz_repo(os.path.dirname(real) if os.path.isdir(os.path.dirname(real)) else cwd) or raiz_repo(cwd)
    rel = relativa(real, raiz)
    if rel.startswith("data/raw/") or rel == "data/raw":
        raise Denegar("P2: data/raw no se modifica nunca")
    if privado and real.startswith(os.path.realpath(os.path.join(privado, "autonomo")) + "/"):
        raise Denegar("autonomo/ (estado, logs, candado y huellas) solo lo escribe autonomo.sh (0.16)")
    if "/.venv/" in real + "/" and rel.startswith(".venv"):
        raise Denegar("El entorno virtual corre fuera del sandbox: no se edita a mano")
    if autonomo:
        if en_privado:
            if nombre_privado not in PRIVADOS_ESCRIBIBLES:
                raise Denegar("En modo autónomo, en la carpeta privada solo se escriben estado.md, la hoja, "
                              "supervisor.log y progreso.json")
            return
        repo_sesion = raiz_repo(cwd)
        if not repo_sesion or not (real.startswith(repo_sesion.rstrip("/") + "/")):
            raise Denegar("En modo autónomo solo se escribe dentro del repositorio de la sesión")
        rel = os.path.relpath(real, repo_sesion)
        if rel.startswith(".git/") or en_lista(rel, conf.get("ficheros_maquinaria") or MAQUINARIA_MINIMA) \
                or en_lista(rel, REGLAS):
            raise Denegar(f"P4: en modo autónomo no se edita la maquinaria ni las reglas ({rel}); las cambia Santos")
        return
    # Interactivo: lo de fuera del repositorio y las reglas los decide Santos, no el hook.
    escribibles = en_privado and nombre_privado in PRIVADOS_ESCRIBIBLES
    temporal = real.startswith(os.path.join(tempfile.gettempdir(), f"claude-{os.getuid()}") + "/")
    memoria = real.startswith(os.path.join(casa, ".claude", "projects") + "/")
    if not escribibles and not temporal and not memoria:
        if rel.startswith("/"):
            raise Pasar("Escribir fuera del repositorio: lo decide Santos")
        if en_lista(rel, REGLAS):
            raise Pasar(f"Cambiar las reglas o la maquinaria ({rel}): lo decide Santos")


def evaluar(datos, conf_lazy):
    """Devuelve ("aprobar" | "denegar" | "pasar", motivo)."""
    herramienta = datos.get("tool_name")
    entrada = datos.get("tool_input")
    cwd = datos.get("cwd") or os.getcwd()
    if not isinstance(herramienta, str) or not isinstance(entrada, dict):
        return "denegar", "Entrada del hook ilegible"
    autonomo = os.environ.get("PHARMASIGNAL_AUTONOMO") == "1"
    try:
        if herramienta == "Bash":
            orden = entrada.get("command")
            if not isinstance(orden, str):
                return "denegar", "Bash sin orden legible"
            if entrada.get("dangerouslyDisableSandbox"):
                return "denegar", "Salir del sandbox no lo aprueba el hook (dangerouslyDisableSandbox)"
            try:
                evaluar_bash(orden, cwd, autonomo, conf_lazy())
            except ValueError:
                return "denegar", "No se pudo analizar la orden (comillas sin cerrar)"
            return "aprobar", ""
        if herramienta in EDICION or herramienta == "Read":
            ruta = entrada.get("file_path") or entrada.get("notebook_path")
            if not isinstance(ruta, str):
                return "denegar", f"{herramienta} sin ruta legible"
            evaluar_ruta(herramienta, ruta, cwd, autonomo, conf_lazy())
            return "aprobar", ""
        if herramienta in ("Grep", "Glob"):
            texto = " ".join(str(v) for v in entrada.values())
            if PRIVADOS.search(texto):
                raise Denegar("P6: la lista privada, las horas y el token de autonomo.sh no se abren desde Claude")
            ruta = entrada.get("path") or cwd
            if not isinstance(ruta, str):
                return "denegar", f"{herramienta} con ruta ilegible"
            evaluar_ruta("Read", os.path.join(cwd, ruta), cwd, autonomo, conf_lazy())
            real = os.path.realpath(os.path.expanduser(os.path.join(cwd, ruta)))
            casa = os.path.realpath(os.path.expanduser("~"))
            privado = privada()
            sensibles = [os.path.join(casa, c) for c in CREDENCIALES] + ["/proc"]
            if privado:
                sensibles.append(os.path.join(os.path.realpath(privado), "autonomo"))
            if any(s.startswith(real.rstrip("/") + "/") for s in sensibles):
                raise Denegar(f"P6: {herramienta} recursivo sobre una carpeta que contiene credenciales")
            return "aprobar", ""
        if herramienta == "WebFetch":
            url = entrada.get("url")
            if not isinstance(url, str):
                return "denegar", "WebFetch sin URL legible"
            if autonomo:
                hosts = URL.findall(url)
                if not url.lower().startswith("https://"):
                    raise Denegar("Red: en modo autónomo WebFetch solo por https")
                conf = conf_lazy()
                dominios = (conf.get("dominios") or []) + (conf.get("dominios_consulta") or [])
                if not hosts or not dominio_admitido(hosts[0], dominios):
                    raise Denegar("Red: en modo autónomo WebFetch solo consulta las fuentes y la documentación de [autonomia]")
            return "aprobar", ""
        if herramienta.startswith("mcp__"):
            if autonomo:
                raise Denegar("P1: servicios externos (MCP) fuera del modo autónomo")
            return "pasar", "Servicio externo (MCP): lo decide Santos"
        if herramienta == "WebSearch" and autonomo:
            raise Denegar("Red: en modo autónomo no hay búsqueda web; WebFetch a las fuentes de [autonomia]")
        return "aprobar", ""
    except Denegar as motivo:
        return "denegar", str(motivo)
    except Pasar as motivo:
        return "pasar", str(motivo)


def anotar(evento, datos, decision, motivo):
    privado = privada()
    if not privado or not os.path.isdir(privado):
        return
    entrada = datos.get("tool_input") if isinstance(datos.get("tool_input"), dict) else {}
    bruto = entrada.get("command") or entrada.get("file_path") or entrada.get("url") or ""
    resumen = saneado.sanear(bruto, privado, RESUMEN_MAX)
    if PRIVADOS.search(resumen):
        resumen = "<oculto>"
    linea = json.dumps({
        "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "evento": evento, "herramienta": str(datos.get("tool_name"))[:60],
        "autonomo": os.environ.get("PHARMASIGNAL_AUTONOMO") == "1",
        "orden": resumen, "decision": decision, "motivo": saneado.sanear(motivo, privado, RESUMEN_MAX),
    }, ensure_ascii=False)
    fd = os.open(os.path.join(privado, LOG), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, (linea + "\n").encode("utf-8"))
    finally:
        os.close(fd)


def responder(evento, decision, motivo):
    if evento == "PermissionRequest":
        if decision == "pasar":
            return 0
        cuerpo = {"behavior": "allow"} if decision == "aprobar" else {"behavior": "deny", "message": motivo}
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": cuerpo}},
                         ensure_ascii=False))
        return 0
    if decision == "denegar":
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": f"Autorización (0.16): {motivo}."}},
                         ensure_ascii=False))
    return 0


def main():
    try:
        datos = json.loads(sys.stdin.read(1_000_000))
        if not isinstance(datos, dict):
            raise ValueError
    except (ValueError, UnicodeDecodeError):
        print("Autorización: entrada ilegible; se deniega por seguridad.", file=sys.stderr)
        return 2
    evento = datos.get("hook_event_name") or "PreToolUse"
    if evento not in ("PreToolUse", "PermissionRequest"):
        return 0
    cache = {}

    def conf_lazy():
        if "c" not in cache:
            cache["c"] = leer_autonomia(datos.get("cwd") or os.getcwd())
        return cache["c"]

    try:
        decision, motivo = evaluar(datos, conf_lazy)
    except Exception as error:  # noqa: BLE001 — ante cualquier fallo, se deniega
        decision, motivo = "denegar", f"Error del hook ({type(error).__name__}); se deniega por seguridad"
    if evento == "PermissionRequest" or decision == "denegar":
        try:
            anotar(evento, datos, decision, motivo)
        except OSError:
            pass
    return responder(evento, decision, motivo)


if __name__ == "__main__":
    sys.exit(main())
