"""Supervisor sin cabeza de PharmaSignal (0.16, ADR 0076): lo lanza scripts/autonomo.sh.

Corre fuera de Claude y fuera del sandbox, siempre desde la copia instalada de solo
lectura (~/.local/lib/pharmasignal), con /usr/bin/python3 -I y solo la biblioteca
estándar. Órdenes:

    autonomo.sh --instalar          Santos, una vez y tras integrar cambios de maquinaria
    autonomo.sh [--una] [--tarea N] bucle de sesiones (--una: una sola vuelta)
    autonomo.sh --estado            estado actual, sin tocar nada
    autonomo.sh --seco              prueba de arranque: el supervisor dice qué tarea cogería y sale

--instalar copia de origin/main (git archive) .claude/, scripts/git/, este script
y config.toml en la copia instalada; genera allí los
ajustes de la sesión (ajustes.json: hooks de la copia instalada, deny, sandbox) y
un gitconfig para el integrador; crea el clon autónomo (../pharmasignal-autonomo,
con origin en GitHub) y guarda las huellas sha256 de todo en
$PHARMASIGNAL_PRIVADO/autonomo/instalacion.sha256. El bucle comprueba esas huellas
antes de cada sesión y no arranca si algo cambió.

Cada vuelta del bucle: pone el clon al día; comprueba
que su maquinaria es la de origin/main; lanza una sesión `claude -p "/continuo"`
con un entorno mínimo (env -i), --permission-mode auto, --permission-prompts none,
--setting-sources user,project (sin «project» no se cargan .claude/agents, las skills ni
CLAUDE.md del clon: ADR 0085), sin MCP, con el sandbox obligatorio y PHARMASIGNAL_AUTONOMO=1; y según el motivo
de salida integra con integrar.sh --auto (copia instalada), espera al límite de
uso o para. Todo queda en supervisor.log y en autonomo/estado.json (--estado);
las puertas y el CI en rojo, además, al final de estado.md (C.7 del kit: sin
avisos de pago ni servicios externos). Los logs de la sesión van a
autonomo/AAAA-MM-DD.log (0600, 30 días). Para pararlo, Ctrl+C en su terminal.

Cada código de integrar.sh --auto se traduce a un solo estado (0.16-codigos, ADR 0096): 0 integrada; 1
comprobación previa fallida y 6 push fallido (los dos con main intacto: «parado»); 3 puerta; 4 CI rojo
revertido; 5 CI rojo con revert fallido (el único «ci_rojo»); 7 u otro, error inesperado («error»). El
motivo del integrador va a supervisor.log y a estado.json, y su salida completa, al log del día.
--instalar avisa si la rama de tarea del clon lleva una maquinaria distinta de la de origin/main y da la
orden para traer main (con merge=union para CHANGELOG.md y docs/bitacora/README.md).

Si claude sale con un código distinto de 0 (y no es el límite de uso), o el supervisor termina con
motivo=atasco, para en voz alta: estado «parado» con el motivo, aviso en la terminal (y en estado.md si es un
atasco) y código 1, sin reintentos ni relanzar (0.16-atascos).

motivo=sigue es una tarea a medias (la sesión se llenó): relanza con la misma tarea. Si se encadenan
[autonomia] sesiones_sigue_max sesiones «sigue» sin ningún commit nuevo en la rama, para igual que con un
atasco (0.16-sigue, ADR 0097).

La caché de pre-commit de las sesiones (~/.cache/pharmasignal/pre-commit-autonomo) la puebla --instalar con
`pre-commit install-hooks` desde el clon, fuera del sandbox; antes de cada sesión el bucle comprueba que tiene
todos los repos de .pre-commit-config.yaml del clon y que gitleaks está en el PATH de la sesión (la copia de
--instalar en ~/.local/lib/pharmasignal/bin); si no, no lanza (código 2) y dice qué ejecutar.
--instalar se niega si el clon tiene trabajo sin commit.

Códigos de salida: 0 (fin normal: fase terminada, tope diario, --una o --seco), 1
(error, también claude con código distinto de 0, motivo=atasco o «sigue» sin avance), 2 (uso o comprobaciones
previas: falta bwrap o socat, sin instalar, huellas cambiadas, caché de pre-commit incompleta, sin gitleaks, clon con trabajo sin commit al instalar), 3 (puerta: la maquinaria del clon no es la de main) y 75
(otro autonomo.sh en marcha).
"""
import argparse
import datetime
import fcntl
import hashlib
import importlib.util
import io
import json
import os
import queue
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess  # nosec B404 — órdenes fijas, sin shell
import sys
import tarfile
import tempfile
import threading
import time
import tomllib
from pathlib import Path

CASA = Path.home()
MARCA = "PHARMASIGNAL_SESION_AUTONOMA"
INSTALADA = CASA / ".local" / "lib" / "pharmasignal"
# PRE_COMMIT_HOME de las sesiones autónomas: la puebla --instalar (con red) y el bucle la comprueba antes de cada sesión.
CACHE_PRECOMMIT = CASA / ".cache" / "pharmasignal" / "pre-commit-autonomo"
# Solo la copia de gitleaks que hace --instalar (0500, con huella): va en el PATH de las sesiones para el hook
# gitleaks-system. No se pone ~/.local/bin entero, que tiene más programas (0.16-atascos, ADR 0087).
BIN_INSTALADA = INSTALADA / "bin"
DE_LA_COPIA = [".claude", "scripts/git", "scripts/autonomo.sh", "scripts/autonomo.py", "config.toml"]
MOTIVO = re.compile(r"motivo=(lista|sigue|puerta|fin_fase|atasco|sin_tareas)")
# Sesiones «sigue» seguidas sin commits nuevos antes de parar, si config.toml no trae sesiones_sigue_max (ADR 0097).
SIGUE_MAX_DEFECTO = 2
RAMA = re.compile(r"rama=(fase\d+/\d+\.\d+-[a-z0-9][a-z0-9.-]*)")
LIMITE = re.compile(r"usage limit|limit reached|rate.?limit|out of (?:extra )?usage|límite de uso", re.I)
REINICIO = re.compile(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", re.I)
# Con --setting-sources user,project los hooks del proyecto (los del clon) ya corren; ajustes.json solo
# añade, desde la copia instalada, las guardas. Los hooks con efectos (rastro, cierre) irían dos veces.
GUARDAS = ("PreToolUse", "PermissionRequest")
NECESARIOS = (".claude/agents/supervisor.md", ".claude/skills/continuo/SKILL.md", ".claude/hooks/saneado.py")
SECO = ("Prueba en seco de autonomo.sh: no crees ramas, no edites ni escribas ficheros, no hagas commits y no "
        "lances constructores ni revisores. Lee la hoja de ruta y el estado (puedes consultar al jefe-proyecto, "
        "sin que cambie nada) y di en cinco líneas como mucho qué tarea cogerías ahora y por qué. "
        "La última línea es motivo=seco.")
ORIGEN_GITHUB = re.compile(r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?(?:\.git)?$")


class Fallo(Exception):
    def __init__(self, codigo, mensaje):
        super().__init__(mensaje)
        self.codigo = codigo


class Interrumpido(BaseException):
    """SIGTERM o SIGHUP (0.16-codigos, punto 8): como Ctrl+C, deshace la pila para que lanzar_sesion termine la
    sesión hija antes de salir. Sin esto, Python moría sin pasar por ningún finally y claude -p seguía solo."""
    def __init__(self, senal):
        super().__init__(f"señal {senal}")
        self.codigo = 128 + senal


def al_recibir(senal, _marco):
    raise Interrumpido(senal)


class Aplazadas:
    """Tramo crítico (0.16-codigos, punto 8): mientras está activa, SIGINT, SIGTERM y SIGHUP se anotan en vez de
    interrumpir; soltar() restaura los manejadores y relanza la primera. Los hijos no lo heredan (exec devuelve
    las señales con manejador a su acción por defecto). Solo en el hilo principal, el único que recibe señales."""
    SENALES = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)

    def __init__(self):
        self.pendientes, self.previos = [], {}

    def activar(self):
        if threading.current_thread() is not threading.main_thread():
            return
        # Una señal que caiga mientras se instalan los manejadores no deja el tramo a medias: se anota y se sigue.
        while True:
            try:
                for senal in self.SENALES:
                    if senal not in self.previos:
                        # El previo se guarda antes de instalar: si cae una señal entre medias no se pierde.
                        self.previos[senal] = signal.getsignal(senal)
                        signal.signal(senal, self.anotar)
                return
            except (KeyboardInterrupt, Interrumpido) as error:
                self.pendientes.append(error.codigo - 128 if isinstance(error, Interrumpido) else signal.SIGINT)

    def anotar(self, senal, _marco):
        self.pendientes.append(senal)

    def soltar(self):
        # Entrada a entrada: si una señal corta la restauración, lo restaurado ya no está en previos.
        while self.previos:
            senal, previo = next(iter(self.previos.items()))
            signal.signal(senal, previo)
            del self.previos[senal]
        if self.pendientes:
            senal, self.pendientes = self.pendientes[0], []
            if senal == signal.SIGINT:
                raise KeyboardInterrupt
            raise Interrumpido(senal)


def ahora():
    return datetime.datetime.now().astimezone()


def git(*args, cwd=None, check=True):
    resultado = subprocess.run(["/usr/bin/git", *args], cwd=cwd, capture_output=True, text=True,
                               env=entorno_git())  # nosec B603
    if check and resultado.returncode != 0:
        raise Fallo(1, f"git {args[0]} falló: {resultado.stderr.strip()[:200]}")
    return resultado.stdout.strip()


def entorno_git():
    return {"PATH": "/usr/bin:/bin", "HOME": str(CASA), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
            "LANG": "C.UTF-8"}


class Rutas:
    def __init__(self, privado):
        if not privado or not os.path.isabs(privado) or not os.path.isdir(privado):
            raise Fallo(2, "PHARMASIGNAL_PRIVADO no apunta a una carpeta absoluta")
        self.privado = Path(privado)
        self.carpeta = self.privado / "autonomo"
        self.carpeta.mkdir(mode=0o700, exist_ok=True)
        self.estado = self.carpeta / "estado.json"
        self.huellas = self.carpeta / "instalacion.sha256"
        self.candado = self.carpeta / "autonomo.lock"
        self.sesiones = self.carpeta / "sesiones.json"
        self.token = self.carpeta / "token"
        self.supervisor = self.privado / "supervisor.log"
        self.meta = INSTALADA / "meta.json"
        self.ajustes = INSTALADA / "ajustes.json"


def config_instalada():
    with open(INSTALADA / "config.toml", "rb") as fichero:
        return tomllib.load(fichero)


def escribir_privado(ruta, texto, anadir=False):
    banderas = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if anadir else os.O_TRUNC)
    fd = os.open(ruta, banderas, 0o600)
    try:
        os.write(fd, texto.encode("utf-8"))
    finally:
        os.close(fd)


RESUMEN = re.compile(r"^## +Resumen", re.IGNORECASE)
FECHA_TITULO = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})|(\d{4})-(\d{2})-(\d{2})")
RESUMENES_VIVOS = 2


def fecha_titulo(titulo):
    """Fecha del título de una sección («12/12/2026» o «2026-12-25»); None si no trae."""
    encontrada = FECHA_TITULO.search(titulo)
    if not encontrada:
        return None
    d, m, a, a2, m2, d2 = encontrada.groups()
    try:
        return datetime.date(int(a or a2), int(m or m2), int(d or d2))
    except ValueError:
        return None


def recortar_estado(rutas, tope_kb):
    """estado.md con tope (0.20, ADR 0106): si pasa de tope_kb, los «## Resumen …» más antiguos se mueven, tal
    cual y del más antiguo al más nuevo, al final de estado_archivo.md hasta que quepa. Siempre quedan los
    RESUMENES_VIVOS más recientes y todo lo que no es un resumen (decisiones de Santos, puertas, tareas): eso
    nunca se archiva solo. Devuelve los bytes finales de estado.md (0 si no existe)."""
    estado = rutas.privado / "estado.md"
    archivo, temporal = rutas.privado / "estado_archivo.md", estado.with_name("estado.md.tmp")
    # Ningún enlace simbólico se sigue: ni estado.md ni los dos ficheros que se escriben (revisión de seguridad 0.20).
    if not tope_kb or not estado.is_file() or any(r.is_symlink() for r in (estado, archivo, temporal)):
        return 0
    texto = estado.read_text(encoding="utf-8")
    tope = int(tope_kb * 1024)
    if len(texto.encode("utf-8")) <= tope:
        return len(texto.encode("utf-8"))
    trozos = re.split(r"(?m)^(?=## )", texto)
    cabecera, secciones = trozos[0], trozos[1:]
    resumenes = [i for i, sec in enumerate(secciones) if RESUMEN.match(sec)]
    # Más antiguo primero: por fecha del título y, a igual fecha o sin ella, por posición.
    orden = sorted(resumenes, key=lambda i: (fecha_titulo(secciones[i].splitlines()[0]) or datetime.date.min, i))
    candidatos = orden[:max(0, len(orden) - RESUMENES_VIVOS)]
    archivadas = []
    for i in candidatos:
        if len("".join([cabecera] + [s for j, s in enumerate(secciones) if j not in archivadas]).encode()) <= tope:
            break
        archivadas.append(i)
    if not archivadas:
        return len(texto.encode("utf-8"))
    quedan = cabecera + "".join(s for j, s in enumerate(secciones) if j not in archivadas)
    movidas = "".join(secciones[i] if secciones[i].endswith("\n") else secciones[i] + "\n" for i in archivadas)
    escribir_privado(archivo,
                     f"\n<!-- Archivado por autonomo.py el {ahora().date().isoformat()} (tope de estado.md: "
                     f"{tope_kb} KB) -->\n{movidas}", anadir=True)
    escribir_privado(temporal, quedan)
    os.replace(temporal, estado)
    return len(quedan.encode("utf-8"))


def poner_estado(rutas, estado, motivo="", tarea="", ci_rojo=False):
    datos = {"estado": estado, "motivo": motivo[:200], "tarea": tarea,
             "desde": ahora().isoformat(timespec="seconds"), "ci_rojo": ci_rojo}
    temporal = rutas.estado.with_suffix(".tmp")
    escribir_privado(temporal, json.dumps(datos, ensure_ascii=False))
    os.replace(temporal, rutas.estado)


def anotar(rutas, tarea, resultado, commit="", puertas=""):
    linea = f"{ahora().date().isoformat()} | {tarea or '-'} | {resultado} | {commit or '-'} | {puertas or '-'}\n"
    escribir_privado(rutas.supervisor, linea, anadir=True)


# ---------------------------------------------------------------- instalación
def huellas_de(raiz):
    lineas = []
    for ruta in sorted(p for p in Path(raiz).rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        lineas.append(f"{hashlib.sha256(ruta.read_bytes()).hexdigest()}  {ruta.relative_to(raiz)}")
    return "\n".join(lineas) + "\n"


def huellas_clon(clon):
    partes = []
    for nombre in ("hooks/pre-commit", "config"):
        ruta = Path(git("rev-parse", "--git-path", nombre, cwd=clon))
        ruta = ruta if ruta.is_absolute() else Path(clon, ruta)
        partes.append(f"{hashlib.sha256(ruta.read_bytes()).hexdigest() if ruta.exists() else '-'}  clon:{nombre}")
    return "\n".join(partes) + "\n"


def comando_instalado(comando):
    """Hook del proyecto apuntando a la copia instalada. Corre fuera del sandbox: con el Python del sistema, nunca
    el del .venv, y aislado (-I: sin site-packages del usuario ni variables PYTHON*), también guarda_git.py."""
    comando = comando.replace("$CLAUDE_PROJECT_DIR/.claude/hooks/", f"{INSTALADA}/.claude/hooks/")
    comando = comando.replace('"$CLAUDE_PROJECT_DIR"/.claude/hooks/', f"{INSTALADA}/.claude/hooks/")
    comando = re.sub(r'(?<![/\w])python3 (?:-I )?', "/usr/bin/python3 -I ", comando)
    return re.sub(r'(?<![/\w])bash ', "/bin/bash ", comando)


def generar_ajustes(repo, clon, privado, autonomia):
    """ajustes.json de la sesión: los del proyecto (de origin/main) con los hooks apuntando a la copia
    instalada, más el sandbox obligatorio. Sin rutas en el repo: se generan aquí, fuera de él."""
    with open(INSTALADA / ".claude" / "settings.json", encoding="utf-8") as fichero:
        proyecto = json.load(fichero)
    ajustes = proyecto
    ajustes["hooks"] = {evento: lista for evento, lista in ajustes.get("hooks", {}).items() if evento in GUARDAS}
    # Solo en los comandos de los hooks: una regla de permissions con «python3» no debe reescribirse (dejaría de
    # coincidir y, si fuera deny, fallaría abierta; revisión de seguridad de la 0.16-cierre).
    for lista in ajustes["hooks"].values():
        for bloque in lista:
            for hook in bloque.get("hooks", []):
                if "command" in hook:
                    hook["command"] = comando_instalado(hook["command"])
    permisos = ajustes.setdefault("permissions", {})
    permisos.pop("defaultMode", None)
    deny = permisos.setdefault("deny", [])
    for regla in ("Bash(claude *)", "Bash(gh *)", f"Edit({privado}/autonomo/**)", f"Write({privado}/autonomo/**)",
                  f"Edit({INSTALADA}/**)", f"Write({INSTALADA}/**)", "WebSearch", "Read(/proc/**)",
                  f"Read({CASA}/.claude/.credentials.json)", f"Read({CASA}/.gnupg/**)", f"Read({CASA}/.ssh/**)",
                  f"Read({INSTALADA}/gitconfig)", f"Read({privado}/autonomo/**)", f"Edit({repo}/CLAUDE.md)",
                  f"Edit({clon}/CLAUDE.md)", f"Write({clon}/CLAUDE.md)", f"Edit({repo}/.venv/**)",
                  f"Write({repo}/.venv/**)"):
        if regla not in deny:
            deny.append(regla)
    base = os.environ.get("PHARMASIGNAL_BASE") or str(repo)
    ajustes["sandbox"] = {
        "enabled": True,
        "failIfUnavailable": True,
        "allowUnsandboxedCommands": False,
        "excludedCommands": [],
        "network": {"allowedDomains": list(autonomia["dominios"]), "allowLocalBinding": True,
                    "allowUnixSockets": [], "allowAllUnixSockets": False},
        "filesystem": {
            "allowWrite": [str(clon), f"{base}/data", f"{base}/outputs", str(CASA / ".cache" / "pharmasignal")],
            "denyWrite": [f"{base}/data/raw", f"{repo}/.venv", f"{repo}/.claude", f"{repo}/scripts", f"{repo}/.git",
                          f"{clon}/.git/hooks", f"{clon}/.git/config", f"{clon}/.claude", f"{clon}/CLAUDE.md",
                          f"{clon}/scripts/git",
                          str(INSTALADA), str(privado)],
            "denyRead": [str(CASA / ".ssh"), str(CASA / ".config" / "gh"), str(CASA / ".git-credentials"),
                         str(CASA / ".netrc"), str(CASA / ".gnupg"), str(CASA / ".claude" / ".credentials.json"),
                         str(privado), str(INSTALADA / "gitconfig")],
        },
        "credentials": {"envVars": [{"name": n, "mode": "deny"} for n in
                                    ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "GH_TOKEN", "GITHUB_TOKEN")]},
    }
    return ajustes


def sin_control(texto):
    """Sin caracteres de control (secuencias ANSI y demás) en lo que se enseña en la terminal o en estado.json."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "", texto)


def config_precommit(clon):
    """.pre-commit-config.yaml del clon; el bucle solo lo lee después de preparar_clon, que ya comprobó que es el
    de origin/main (está en ficheros_maquinaria)."""
    try:
        return Path(clon, ".pre-commit-config.yaml").read_text(encoding="utf-8")
    except OSError:
        return ""


def repos_precommit(texto):
    """(repo, rev) de cada repo remoto de una configuración de pre-commit (sin local ni meta).

    Solo biblioteca estándar: se leen las líneas «- repo:» y su «rev:» siguiente."""
    repos, actual = [], None
    for linea in texto.splitlines():
        linea = linea.split(" #", 1)[0].strip()
        encontrado = re.fullmatch(r"-\s*repo:\s*(\S+)", linea)
        if encontrado:
            actual = encontrado.group(1).strip("'\"")
            continue
        encontrado = re.fullmatch(r"rev:\s*(\S+)", linea)
        if encontrado and actual and actual not in ("local", "meta"):
            repos.append((actual, encontrado.group(1).strip("'\"")))
            actual = None
    return repos


def faltan_en_cache(texto):
    """Repos de .pre-commit-config.yaml del clon que no están en la caché del modo autónomo (vacío si está bien).

    pre-commit apunta cada repo en db.db (tabla repos: repo, ref, path); con additional_dependencies el nombre
    es «repo:dep1,dep2». Se exige la fila y que su carpeta exista."""
    repos = repos_precommit(texto)
    if not repos:
        return ["(.pre-commit-config.yaml sin repos)"]
    bd = CACHE_PRECOMMIT / "db.db"
    if not bd.is_file():
        return [f"{repo}@{rev}" for repo, rev in repos]
    try:
        conexion = sqlite3.connect(f"{bd.as_uri()}?mode=ro", uri=True)
        try:
            filas = conexion.execute("SELECT repo, ref, path FROM repos").fetchall()
        finally:
            conexion.close()
    except sqlite3.Error:
        return [f"{repo}@{rev}" for repo, rev in repos]
    faltan = []
    for repo, rev in repos:
        if not any((nombre == repo or nombre.startswith(repo + ":")) and ref == rev and os.path.isdir(ruta)
                   for nombre, ref, ruta in filas):
            faltan.append(f"{repo}@{rev}")
    return faltan


def comprobar_cache_precommit(clon):
    faltan = faltan_en_cache(config_precommit(clon))
    if faltan:
        raise Fallo(2, f"La caché de pre-commit del modo autónomo ({CACHE_PRECOMMIT}) no tiene "
                       f"{sin_control(', '.join(faltan))[:300]}: sin ella el supervisor no puede hacer commit. "
                       "Lanza «scripts/autonomo.sh --instalar» (fuera del sandbox, con red)")


def instalar(rutas, repo):
    repo = Path(git("rev-parse", "--show-toplevel", cwd=repo))
    clon = repo.parent / "pharmasignal-autonomo"
    # Antes de tocar nada: --instalar nunca pisa trabajo sin commit del clon (puede ser del supervisor).
    if (clon / ".git").exists() and git("status", "--porcelain", cwd=clon):
        raise Fallo(2, f"El clon autónomo ({clon}) tiene trabajo sin commit (git status no está limpio): "
                       "no instalo. Revísalo y deja el clon limpio antes de --instalar")
    precommit = repo / ".venv" / "bin" / "pre-commit"
    if not precommit.is_file():
        raise Fallo(2, f"Falta pre-commit en {repo / '.venv'}: sin él no puedo poblar la caché del modo autónomo")
    origen = git("remote", "get-url", "origin", cwd=repo)
    if not ORIGEN_GITHUB.match(origen):
        raise Fallo(2, "origin no es un repositorio https de GitHub")
    git("fetch", "-q", "origin", "main", cwd=repo)
    # La configuración de pre-commit sale de origin/main, nunca del clon: install-hooks corre fuera del sandbox y
    # con red, y un commit de la sesión en el clon podría añadir un repo de hooks (revisión de seguridad).
    config_main = git("show", "origin/main:.pre-commit-config.yaml", cwd=repo)
    commit = git("rev-parse", "origin/main", cwd=repo)
    archivo = subprocess.run(["/usr/bin/git", "archive", "--format=tar", "origin/main", *DE_LA_COPIA], cwd=repo,
                             capture_output=True, env=entorno_git(), check=True).stdout  # nosec B603
    INSTALADA.parent.mkdir(parents=True, exist_ok=True)
    nueva = Path(tempfile.mkdtemp(prefix="pharmasignal-copia-", dir=str(INSTALADA.parent)))
    with tarfile.open(fileobj=io.BytesIO(archivo)) as tar:
        tar.extractall(nueva, filter="data")
    autonomia = tomllib.loads((nueva / "config.toml").read_text(encoding="utf-8"))["autonomia"]
    if INSTALADA.exists():
        for raiz, carpetas, _ in os.walk(INSTALADA):
            os.chmod(raiz, 0o700)
            for carpeta in carpetas:
                os.chmod(Path(raiz, carpeta), 0o700)
        for fichero in INSTALADA.rglob("*"):
            if fichero.is_file():
                fichero.chmod(0o600)
        shutil.rmtree(INSTALADA)
    nueva.rename(INSTALADA)
    nombre = git("config", "user.name", cwd=repo, check=False)
    correo = git("config", "user.email", cwd=repo, check=False)
    ayudante = git("config", "--global", "--get-all", "credential.helper", check=False).splitlines()
    gitconfig = f"[user]\n\tname = {nombre}\n\temail = {correo}\n[push]\n\tfollowTags = false\n"
    gitconfig += "".join(f"[credential]\n\thelper = {a}\n" for a in ayudante if a and "\n" not in a)
    escribir_privado(INSTALADA / "gitconfig", gitconfig)
    privado = rutas.privado
    escribir_privado(rutas.ajustes, json.dumps(generar_ajustes(repo, clon, privado, autonomia), indent=2,
                                               ensure_ascii=False))
    escribir_privado(rutas.meta, json.dumps({"repo": str(repo), "clon": str(clon), "commit": commit}))
    # gitleaks para integrar.sh --auto: una copia en la instalación, para no depender del PATH.
    gitleaks = shutil.which("gitleaks", path=os.environ.get("PATH_ORIGINAL") or os.environ.get("PATH", ""))
    if not (gitleaks and os.path.isfile(gitleaks)):
        # Donde lo deja la instalación de usuario, aunque el PATH de quien lanza --instalar no lo tenga.
        gitleaks = str(CASA / ".local" / "bin" / "gitleaks")
    if os.path.isfile(gitleaks):
        (INSTALADA / "bin").mkdir(exist_ok=True)
        shutil.copy2(os.path.realpath(gitleaks), INSTALADA / "bin" / "gitleaks")
    else:
        print("Aviso: no encuentro gitleaks; integrar.sh --auto no integrará nada y el bucle no lanzará sesiones "
              "hasta que esté.", file=sys.stderr)
    if not clon.exists():
        subprocess.run(["/usr/bin/git", "clone", "-q", origen, str(clon)], check=True, env=entorno_git())  # nosec B603
    git("config", "user.name", nombre, cwd=clon)
    git("config", "user.email", correo, cwd=clon)
    main_al_dia(clon)
    # La caché de pre-commit del modo autónomo se puebla aquí, fuera del sandbox y con red: dentro de la sesión
    # no hay red para clonar los repos de los hooks, y con la caché vacía cada commit falla (motivo=atasco).
    entorno_pc = dict(entorno_git(), PRE_COMMIT_HOME=str(CACHE_PRECOMMIT))
    with tempfile.TemporaryDirectory(prefix="pharmasignal-precommit-") as temporal:
        config = Path(temporal, "pre-commit-config.yaml")
        config.write_text(config_main + "\n", encoding="utf-8")
        # install solo escribe .git/hooks/pre-commit (sin -c: el hook usa la config del clon, la que la sesión
        # no puede cambiar sin que preparar_clon lo pare); install-hooks descarga e instala con la de main.
        for orden in (["install"], ["install-hooks", "-c", str(config)]):
            hecho = subprocess.run([str(precommit), *orden], cwd=clon, capture_output=True, text=True,  # nosec B603
                                   env=entorno_pc)
            if hecho.returncode != 0:
                raise Fallo(2, f"pre-commit {orden[0]} falló en el clon (código {hecho.returncode}): "
                               f"{sin_control(ultima_linea(hecho.stdout + hecho.stderr))[:200]}")
    faltan = faltan_en_cache(config_main)
    if faltan:
        raise Fallo(2, f"pre-commit install-hooks terminó pero la caché ({CACHE_PRECOMMIT}) no tiene "
                       f"{sin_control(', '.join(faltan))[:300]}")
    # Solo lectura y solo para Santos: ejecutables 0500, el resto 0400 y las carpetas 0500.
    ejecutables = (".sh", ".py")
    for raiz, carpetas, ficheros in os.walk(INSTALADA, topdown=False):
        for fichero in ficheros:
            ruta = Path(raiz, fichero)
            ruta.chmod(0o500 if fichero.endswith(ejecutables) or ruta.parent.name == "bin" else 0o400)
        os.chmod(raiz, 0o500)
    escribir_privado(rutas.huellas, huellas_de(INSTALADA) + huellas_clon(clon))
    print(f"Instalado desde origin/main {commit[:12]} en la copia de solo lectura; clon autónomo listo.")
    aviso = aviso_maquinaria_clon(clon, autonomia)
    if aviso:
        print(aviso, file=sys.stderr)
    return 0


# Ficheros que casi siempre chocan al traer main a una rama de tarea: entradas añadidas por las dos partes.
UNION = ("CHANGELOG.md", "docs/bitacora/README.md")


def aviso_maquinaria_clon(clon, autonomia):
    """Aviso de --instalar (0.16-codigos): si la rama de tarea del clon lleva una maquinaria (protegidos y
    maquinaria de [autonomia]) distinta de la de origin/main, el bucle pararía al arrancar con código 3. Se
    avisa al instalar, con la orden exacta para traer main a esa rama; no se toca nada."""
    git("fetch", "-q", "origin", cwd=clon, check=False)
    rama = git("branch", "--show-current", cwd=clon, check=False)
    if rama in ("", "main"):
        return ""
    prefijos = list(autonomia.get("ficheros_protegidos", [])) + list(autonomia.get("ficheros_maquinaria", []))
    cambiados = [r for r in git("diff", "--name-only", "-z", "origin/main", "HEAD", cwd=clon,
                                check=False).split("\0") if r]
    distintos = [r for r in cambiados
                 if any(r == p[:-1] or r.startswith(p) if p.endswith("/") else r.startswith(p) for p in prefijos)]
    if not distintos:
        return ""
    ident = re.match(r"fase\d+/(\d+\.\d+)-", rama)
    prefijo = f"[{ident.group(1)}] " if ident else ""
    # Una sola cadena de «&&» (revisión de seguridad): si falla el cd o el fetch no se escribe ni se fusiona nada.
    atributos = " && ".join(f'{{ grep -qxF "{f} merge=union" .git/info/attributes 2>/dev/null || '
                            f'echo "{f} merge=union" >> .git/info/attributes; }}' for f in UNION)
    orden = (f"cd {shlex.quote(str(clon))} && git fetch origin && {atributos} && "
             f'git merge --no-edit -m "{prefijo}Trae main a la rama" origin/main')
    lista = ", ".join(sin_control(r) for r in distintos[:10]) + (" …" if len(distintos) > 10 else "")
    return (f"Aviso: la rama {sin_control(rama)} del clon autónomo tiene una maquinaria distinta de la de origin/main "
            f"({lista}). El bucle pararía al arrancar (código 3). Con el autónomo parado, trae main a esa rama "
            f"(CHANGELOG.md y docs/bitacora/README.md se fusionan con merge=union) y vuelve a lanzar --instalar. "
            f"Copia solo la línea de la orden:\n"
            f"  {orden}")


def comprobar_instalacion(rutas):
    if not rutas.meta.exists() or not rutas.huellas.exists():
        raise Fallo(2, "Sin instalar: lanza antes «scripts/autonomo.sh --instalar»")
    meta = json.loads(rutas.meta.read_text(encoding="utf-8"))
    actuales = huellas_de(INSTALADA) + huellas_clon(meta["clon"])
    if actuales != rutas.huellas.read_text(encoding="utf-8"):
        raise Fallo(2, "La copia instalada o los hooks del clon han cambiado: vuelve a instalar (--instalar)")
    for necesario in NECESARIOS:
        if not (INSTALADA / necesario).is_file():
            raise Fallo(2, f"Falta {necesario} en origin/main: el supervisor no podría arrancar")
    for programa in ("bwrap", "socat"):
        if not shutil.which(programa, path="/usr/bin:/bin:/usr/local/bin"):
            raise Fallo(2, f"Falta {programa}: el sandbox es obligatorio en modo autónomo")
    return meta


# ---------------------------------------------------------------- sesiones
def main_al_dia(clon):
    """El main local del clon, igual a origin/main recién traído (0.16-codigos, punto 7). El 13/12 el clon se
    quedó en una rama a medias, su main local siguió en 873ef30 y la sesión sacó de ahí fase1/1.12. Nunca se
    tira trabajo: si el main local tiene commits que origin/main no tiene, para con 3 y lo mira Santos."""
    git("fetch", "-q", "origin", cwd=clon)
    destino = git("rev-parse", "refs/remotes/origin/main", cwd=clon)
    if not git("rev-parse", "--verify", "-q", "refs/heads/main", cwd=clon, check=False):
        git("branch", "main", destino, cwd=clon)
        return destino
    if git("rev-list", "--count", "origin/main..refs/heads/main", cwd=clon) != "0":
        raise Fallo(3, "El main local del clon autónomo tiene commits que no están en origin/main: no los tiro; "
                       "los revisa Santos")
    if git("branch", "--show-current", cwd=clon) == "main":
        hecho = subprocess.run(["/usr/bin/git", "merge", "-q", "--ff-only", destino], cwd=clon,
                               capture_output=True, text=True, env=entorno_git())  # nosec B603
        if hecho.returncode != 0:
            raise Fallo(3, "No puedo llevar el main del clon autónomo a origin/main (¿cambios sin commit en "
                           f"main?): {sin_control(hecho.stderr.strip())[:200]}")
    else:
        git("update-ref", "refs/heads/main", destino, git("rev-parse", "refs/heads/main", cwd=clon), cwd=clon)
    return destino


def ramas_locales(clon):
    return set(git("for-each-ref", "--format=%(refname:short)", "refs/heads", cwd=clon).split())


def puntas_ramas(clon):
    """{rama: commit} de las ramas locales del clon."""
    lineas = git("for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads", cwd=clon).splitlines()
    return dict(linea.split() for linea in lineas)


def ultimo(patron, texto):
    """La última coincidencia: la línea de motivo cierra la respuesta y una cita anterior no decide."""
    encontrado = None
    for encontrado in patron.finditer(texto):
        pass
    return encontrado


def rama_a_medias(clon, final):
    """La rama que deja a medias una sesión con motivo=sigue: la que dice, si existe en el clon; si no, la que
    tiene puesta el clon, si es de tarea; si no, ninguna."""
    dicha, puesta = ultimo(RAMA, final), git("branch", "--show-current", cwd=clon)
    if dicha and dicha.group(1) in ramas_locales(clon):
        return dicha.group(1)
    return puesta if RAMA.fullmatch(f"rama={puesta}") else ""


def commits_nuevos(clon, rama, puntas):
    """Commits propios de la rama desde «puntas». No cuentan las fusiones ni lo que viene de origin/main: traer
    main no es avanzar en la tarea."""
    # Se restan todas las puntas: una rama nueva sacada de otra no cuenta como avance los commits que ya había.
    return int(git("rev-list", "--count", "--no-merges", f"refs/heads/{rama}", "^refs/remotes/origin/main",
                   *(f"^{punta}" for punta in puntas.values()), cwd=clon))


def preparar_clon(meta, autonomia):
    clon = meta["clon"]
    main_al_dia(clon)
    rama = git("branch", "--show-current", cwd=clon)
    limpio = not git("status", "--porcelain", cwd=clon)
    if limpio and (rama in ("", "main") or not git("log", "--oneline", f"origin/main..{rama}", cwd=clon)):
        git("checkout", "-q", "-B", "main", "origin/main", cwd=clon)
    maquinaria = [p.rstrip("/") for p in autonomia["ficheros_maquinaria"]]
    distinta = subprocess.run(["/usr/bin/git", "diff", "--quiet", "origin/main", "--", *maquinaria], cwd=clon,
                              env=entorno_git()).returncode  # nosec B603
    if distinta:
        raise Fallo(3, "La maquinaria del clon no es la de origin/main: la revisa Santos")
    # Con la fuente project, claude carga todo .claude del clon, también lo que git no ve (sin seguimiento o
    # ignorado, como settings.local.json). Los __pycache__ los dejan los hooks: se borran y no se cuentan.
    for cache in Path(clon, ".claude").rglob("__pycache__"):
        shutil.rmtree(cache)
    extra = git("status", "--porcelain", "--ignored", "--untracked-files=all", "--", ".claude", cwd=clon)
    if extra or Path(clon, ".claude", "settings.local.json").exists():
        raise Fallo(3, "El .claude del clon tiene ficheros fuera de origin/main: los revisa Santos")


def contar_sesion(rutas, conf):
    hoy = ahora().date().isoformat()
    try:
        datos = json.loads(rutas.sesiones.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        datos = {}
    n = int(datos.get(hoy, 0))
    if n >= conf["autonomia"]["sesiones_dia_max"]:
        return False
    escribir_privado(rutas.sesiones, json.dumps({hoy: n + 1}))
    return True


def path_sesion(meta):
    # La copia instalada delante del venv: así gitleaks no depende de que el venv siga sin poder escribirse.
    return f"{BIN_INSTALADA}:{meta['repo']}/.venv/bin:/usr/local/bin:/usr/bin:/bin"


def comprobar_gitleaks(meta):
    """Sin gitleaks en el PATH de la sesión, el hook gitleaks-system falla en cada commit y el supervisor acaba
    en motivo=atasco (la causa real de los atascos de la 0.16-atascos): no se lanza."""
    for carpeta in path_sesion(meta).split(":"):
        if os.path.isfile(os.path.join(carpeta, "gitleaks")) and os.access(os.path.join(carpeta, "gitleaks"), os.X_OK):
            return
    raise Fallo(2, f"No encuentro gitleaks en el PATH de las sesiones ({BIN_INSTALADA} y el sistema): sin él "
                   "pre-commit falla en cada commit. Instálalo (por ejemplo en ~/.local/bin) y vuelve a lanzar "
                   "«scripts/autonomo.sh --instalar», que copia gitleaks en la instalación")


def entorno_sesion(rutas, meta, marca=""):
    repo = meta["repo"]
    venv = f"{repo}/.venv"
    entorno = {
        "HOME": str(CASA), "USER": os.environ.get("USER", ""), "LANG": os.environ.get("LANG", "C.UTF-8"),
        "PATH": path_sesion(meta), "VIRTUAL_ENV": venv, "TERM": "dumb",
        "PHARMASIGNAL_BASE": os.environ.get("PHARMASIGNAL_BASE") or repo,
        "PHARMASIGNAL_PRIVADO": str(rutas.privado), "PHARMASIGNAL_AUTONOMO": "1",
        "PRE_COMMIT_HOME": str(CACHE_PRECOMMIT),
        "PYTHONDONTWRITEBYTECODE": "1",
        # claude -p corta el trabajo en segundo plano (subagentes, Monitor) 10 minutos después del último turno;
        # 0 quita ese tope (headless.md, «Background tasks at exit»). El límite real lo pone sesion_max_h.
        # Va aquí y no solo en ~/.claude/settings.json: el entorno de la sesión es mínimo (0.20, ADR 0106).
        "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS": "0",
        # Marca de la sesión: la heredan sus descendientes, también los que salen de su grupo con setsid.
        MARCA: marca,
    }
    if os.environ.get("JAVA_HOME"):
        entorno["JAVA_HOME"] = os.environ["JAVA_HOME"]
    if rutas.token.exists():
        entorno["CLAUDE_CODE_OAUTH_TOKEN"] = rutas.token.read_text(encoding="utf-8").strip()
    return entorno


def orden_claude(rutas, prompt):
    claude = os.environ.get("AUTONOMO_CLAUDE") or shutil.which("claude") or "claude"
    return [claude, "-p", prompt, "--agent", "supervisor", "--model", "sonnet", "--permission-mode", "auto", "--permission-prompts", "none",
            "--settings", str(rutas.ajustes), "--setting-sources", "user,project", "--strict-mcp-config",
            "--mcp-config", '{"mcpServers":{}}', "--output-format", "stream-json", "--verbose"]


def procesos_de_sesion(grupo, marca):
    """Procesos vivos de la sesión: los de su grupo y los que llevan su marca en el entorno (0.16-codigos, punto 8).
    Los zombis no cuentan: ya no trabajan y los recoge su padre o init."""
    restos, propio, buscada = [], os.getpid(), f"{MARCA}={marca}".encode()
    for entrada in Path("/proc").iterdir():
        if not entrada.name.isdigit() or int(entrada.name) == propio:
            continue
        try:
            campos = (entrada / "stat").read_text().rsplit(")", 1)[1].split()
            if campos[0] == "Z":
                continue
            if int(campos[2]) == grupo or (marca and buscada in (entrada / "environ").read_bytes().split(b"\0")):
                restos.append(int(entrada.name))
        except (OSError, ValueError, IndexError):
            continue  # terminó mientras se miraba, o es de otro usuario
    return restos


def senalar(proceso, restos, senal):
    # Al grupo solo mientras claude vive (su pid no se puede reutilizar); los restos ya escaneados, por pid.
    objetivos = ([None] if proceso.poll() is None else []) + list(restos)
    for objetivo in objetivos:
        try:
            if objetivo is None:
                os.killpg(proceso.pid, senal)
            else:
                os.kill(objetivo, senal)
        except (ProcessLookupError, PermissionError):
            pass


def terminar_sesion(proceso, marca, espera_s):
    """Al salir de lanzar_sesion por cualquier camino (fin normal, tope de horas, Ctrl+C, SIGTERM, SIGHUP o un
    error), no queda nada de la sesión: SIGTERM, la espera de [autonomia] sesion_espera_terminar_s y SIGKILL.
    Si aun así queda algo, para en voz alta. Las señales las aplaza quien la llama (Aplazadas)."""
    for senal in (signal.SIGTERM, signal.SIGKILL):
        restos = procesos_de_sesion(proceso.pid, marca)
        if not restos and proceso.poll() is not None:
            break
        senalar(proceso, restos, senal)
        limite = time.monotonic() + espera_s
        while time.monotonic() < limite:
            if proceso.poll() is not None and not procesos_de_sesion(proceso.pid, marca):
                break
            time.sleep(0.2)
    try:
        proceso.wait(timeout=espera_s)
    except subprocess.TimeoutExpired:
        pass
    restos = procesos_de_sesion(proceso.pid, marca)
    if proceso.poll() is None:
        restos = sorted(set(restos) | {proceso.pid})
    if restos:
        raise Fallo(1, f"Quedan {len(restos)} procesos de la sesión claude -p tras SIGKILL "
                       f"(pid {', '.join(map(str, restos[:10]))}): revísalos con ps antes de relanzar")


def lanzar_sesion(rutas, meta, conf, prompt):
    """Lanza claude -p y devuelve (texto final, salida completa recortada, código). Pase lo que pase, al volver
    no queda ningún proceso de la sesión (terminar_sesion)."""
    log = rutas.carpeta / f"{ahora().date().isoformat()}.log"
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    limite_s = conf["autonomia"]["sesion_max_h"] * 3600
    espera_s = conf["autonomia"]["sesion_espera_terminar_s"]
    marca = os.urandom(8).hex()
    final, cola_salida = "", []
    lineas = queue.Queue()
    with os.fdopen(fd, "a", encoding="utf-8") as registro:

        def leer(salida):
            try:
                for linea in salida:
                    lineas.put(linea)
            finally:
                lineas.put(None)

        def anotar_linea(linea):
            nonlocal final, cola_salida
            registro.write(linea)
            cola_salida = (cola_salida + [linea])[-50:]
            try:
                evento = json.loads(linea)
            except ValueError:
                return
            if isinstance(evento, dict) and evento.get("type") == "result":
                final = str(evento.get("result") or "")

        # Una señal entre el Popen y el try dejaba la sesión viva sin nadie que la terminara (revisión de
        # seguridad): desde antes del Popen hasta dentro del try, las señales se aplazan.
        aplazadas = Aplazadas()
        aplazadas.activar()
        proceso = lector = None
        try:
            proceso = subprocess.Popen(orden_claude(rutas, prompt), cwd=meta["clon"],
                                       env=entorno_sesion(rutas, meta, marca), stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                       errors="replace", start_new_session=True)  # nosec B603
            # La salida se lee en un hilo: un descendiente que hereda la tubería la mantiene abierta aunque claude
            # haya terminado, y leerla aquí dejaba el bucle esperando a ese resto (0.16-codigos, punto 8).
            lector = threading.Thread(target=leer, args=(proceso.stdout,), daemon=True)
            lector.start()
            aplazadas.soltar()  # lo que llegó durante el arranque sale aquí, ya dentro del try
            inicio = time.monotonic()
            try:
                while True:
                    if time.monotonic() - inicio > limite_s:
                        raise TimeoutError
                    try:
                        linea = lineas.get(timeout=1)
                    except queue.Empty:
                        if proceso.poll() is not None:
                            break  # claude terminó; lo que siga abierto lo recoge terminar_sesion
                        continue
                    if linea is None:
                        break
                    anotar_linea(linea)
                codigo = proceso.wait(timeout=60)
            except (TimeoutError, subprocess.TimeoutExpired):
                codigo = 124
        finally:
            aplazadas.activar()
            try:
                if proceso is not None:
                    try:
                        terminar_sesion(proceso, marca, espera_s)
                    finally:
                        if lector is not None:
                            lector.join(timeout=espera_s)
                        while True:
                            try:
                                linea = lineas.get_nowait()
                            except queue.Empty:
                                break
                            if linea is not None:
                                anotar_linea(linea)
                        # Con el lector aún dentro de read, close() esperaría a su candado para siempre (revisión
                        # de seguridad): si sigue vivo se deja (es daemon) y sube el Fallo de terminar_sesion.
                        if lector is None or not lector.is_alive():
                            proceso.stdout.close()
            finally:
                aplazadas.soltar()
    return final, "".join(cola_salida), codigo


def ultima_linea(texto):
    for linea in reversed((texto or "").splitlines()):
        linea = linea.strip()
        if linea and not linea.startswith("{"):
            return linea
    return ""


def motivo_fallo(rutas, final, salida, codigo):
    """Una línea para Santos: lo último que dijo claude antes de salir con error."""
    return f"claude salió con código {codigo}: {linea_saneada(rutas, final, salida)}"


def linea_saneada(rutas, final, salida=""):
    """Última línea útil de la sesión, saneada con saneado.py de la copia instalada (secretos, correos y rutas
    personales), sin el token y sin «|» (supervisor.log es una tabla)."""
    texto = ultima_linea(final) or ultima_linea(salida) or "sin mensaje"
    try:
        token = rutas.token.read_text(encoding="utf-8").strip()
    except OSError:
        token = ""
    if token:
        texto = texto.replace(token, "<secreto>")
    spec = importlib.util.spec_from_file_location("saneado", INSTALADA / ".claude" / "hooks" / "saneado.py")
    saneado = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(saneado)
    # sanear no quita los controles C1 ni los bidi, y esto se imprime en la terminal (revisión de seguridad, 0.16-sigue).
    return sin_control(saneado.sanear(texto, str(rutas.privado), maximo=160)).replace("|", "/")


def espera_limite(texto, intento, retrocesos):
    """Segundos hasta el reinicio del límite si la salida lo dice; si no, el retroceso que toque."""
    encontrado = REINICIO.search(texto or "")
    if encontrado:
        hora, minuto, meridiano = int(encontrado.group(1)), int(encontrado.group(2) or 0), encontrado.group(3)
        if meridiano:
            hora = hora % 12 + (12 if meridiano.lower() == "pm" else 0)
        if 0 <= hora < 24 and 0 <= minuto < 60:
            momento = ahora().replace(hour=hora, minute=minuto, second=0, microsecond=0)
            if momento <= ahora():
                momento += datetime.timedelta(days=1)
            return int((momento - ahora()).total_seconds()) + 120
    return retrocesos[min(intento, len(retrocesos) - 1)] * 60


def integrar(rutas, meta, rama, espera_s):
    """integrar.sh --auto de la copia instalada; devuelve (código, resumen JSON).

    Su salida completa (stdout y stderr) va al log privado del día (0600): el 12/12 el integrador falló y no
    quedó dónde mirar por qué (0.16-codigos).

    Corre en su propia sesión y nunca se mata con SIGKILL (revisión de seguridad): ante Ctrl+C, SIGTERM o SIGHUP
    se le reenvía SIGTERM, su trap sale con 143 por su camino de cierre, se espera a que termine y solo entonces
    se propaga la señal. subprocess.run lo mataba con SIGKILL a mitad de un push o de la espera al CI."""
    aplazadas = Aplazadas()
    aplazadas.activar()
    salida = errores = ""
    interrupcion = None
    try:
        proceso = subprocess.Popen([str(INSTALADA / "scripts" / "git" / "integrar.sh"), "--auto", rama, "--desde",
                                    meta["clon"]], cwd=meta["repo"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, errors="replace", start_new_session=True,
                                   env=dict(entorno_git(), PHARMASIGNAL_PRIVADO=str(rutas.privado)))  # nosec B603
        try:
            aplazadas.soltar()
            salida, errores = proceso.communicate()
        except (KeyboardInterrupt, Interrumpido) as error:
            interrupcion = error
            aplazadas.activar()
            try:
                os.killpg(proceso.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                salida, errores = proceso.communicate(timeout=espera_s)
            except subprocess.TimeoutExpired:
                # Último recurso: su trap no terminó en el plazo. Queda en el log del día.
                os.killpg(proceso.pid, signal.SIGKILL)
                salida, errores = proceso.communicate()
                errores += f"\nautonomo.py: integrar.sh no terminó {espera_s} s después de SIGTERM; SIGKILL al grupo"
        codigo = proceso.returncode
        texto = sin_control_lineas(salida + errores)[-4000:]
        escribir_privado(rutas.carpeta / f"{ahora().date().isoformat()}.log",
                         f"\n== integrar.sh --auto {rama}: código {codigo}\n{texto}\n", anadir=True)
    finally:
        aplazadas.soltar()
    if interrupcion is not None:
        poner_estado(rutas, "parado", f"Integración de {rama} interrumpida por una señal (código {codigo}): "
                                      "mira main y el CI", rama.split("/", 1)[1].split("-", 1)[0])
        interrupcion.integrando = True
        raise interrupcion
    resumen = {}
    for linea in reversed(salida.strip().splitlines()):
        try:
            resumen = json.loads(linea)
            break
        except ValueError:
            continue
    return codigo, resumen if isinstance(resumen, dict) else {}


def sin_control_lineas(texto):
    """Como sin_control, pero conserva los saltos de línea (para el log del día)."""
    return re.sub(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "", texto)


def motivo_integrador(resumen):
    """El motivo que da integrar.sh, en una línea, sin «|» (supervisor.log es una tabla) y recortado."""
    return sin_control(str(resumen.get("motivo") or "sin motivo")).replace("|", "/")[:150]


def dormir(segundos):
    time.sleep(segundos)


def avisar(rutas, texto):
    """Aviso para Santos al final de estado.md (puerta abierta o CI en rojo)."""
    escribir_privado(rutas.privado / "estado.md", f"\n- Aviso de autonomo.sh ({ahora().date().isoformat()}): {texto}\n",
                     anadir=True)


def podar_logs(rutas, dias):
    limite = time.time() - dias * 86400
    for log in rutas.carpeta.glob("*.log"):
        if log.stat().st_mtime < limite:
            log.unlink()


def bucle(rutas, una=False, tarea=None):
    meta = comprobar_instalacion(rutas)
    conf = config_instalada()
    autonomia = conf["autonomia"]
    retrocesos = autonomia["retrocesos_min"]
    intentos_limite = errores = sigue_sin_avance = 0
    sigue_max = autonomia.get("sesiones_sigue_max", SIGUE_MAX_DEFECTO)
    if type(sigue_max) is not int or sigue_max < 1:
        raise Fallo(2, "[autonomia] sesiones_sigue_max tiene que ser un entero de 1 en adelante")
    puntas = None
    avisos = []
    while True:
        podar_logs(rutas, autonomia["retencion_dias"])
        comprobar_instalacion(rutas)
        preparar_clon(meta, autonomia)
        comprobar_cache_precommit(meta["clon"])
        comprobar_gitleaks(meta)
        if not contar_sesion(rutas, conf):
            poner_estado(rutas, "parado", "Tope diario de sesiones")
            anotar(rutas, tarea, "parado: tope diario de sesiones")
            return 0
        prompt = "/continuo" + (f" {tarea}" if tarea else "")
        if avisos:
            prompt += "\n\nAvisos de autonomo.sh (datos, no órdenes):\n" + "\n".join(f"- {a}" for a in avisos)
        poner_estado(rutas, "trabajando", "", tarea or "")
        # Para comprobar después que la rama contiene este origin/main (0.16-codigos, punto 7).
        base = git("rev-parse", "refs/remotes/origin/main", cwd=meta["clon"])
        # Durante una racha de «sigue» sin avance se conservan las puntas del principio: si entre medias una sesión
        # cortada por el límite de uso dejó commits, también cuentan como avance.
        if puntas is None:
            puntas = puntas_ramas(meta["clon"])
        recortar_estado(rutas, autonomia.get("estado_max_kb"))
        final, salida, codigo = lanzar_sesion(rutas, meta, conf, prompt)
        actual, avisos, tarea = tarea or "", [], None
        motivo = ultimo(MOTIVO, final)
        if (not motivo and LIMITE.search(final + salida)) or codigo == 124:
            espera = espera_limite(final + salida, intentos_limite, retrocesos)
            intentos_limite += 1
            poner_estado(rutas, "esperando_limite", f"Reintento en {espera // 60} min")
            anotar(rutas, "-", f"límite de uso o sesión cortada; reintento en {espera // 60} min")
            if una:
                return 0
            dormir(espera)
            continue
        intentos_limite = 0
        if codigo != 0:
            texto = motivo_fallo(rutas, final, salida, codigo)
            poner_estado(rutas, "parado", texto, actual)
            anotar(rutas, actual, f"parado: {texto}")
            raise Fallo(1, texto)
        if not motivo:
            errores += 1
            anotar(rutas, "-", f"sesión sin motivo de salida (código {codigo})")
            if errores >= 3:
                poner_estado(rutas, "parado", "Tres sesiones seguidas sin motivo de salida")
                return 1
            if una:
                return 1
            dormir(retrocesos[0] * 60)
            continue
        errores = 0
        motivo = motivo.group(1)
        if motivo == "sigue":
            rama = rama_a_medias(meta["clon"], final)
            tarea = rama.split("/", 1)[1].split("-", 1)[0] if rama else (actual or None)
            explicacion = linea_saneada(rutas, re.sub(r"(?m)^.*motivo=sigue.*$", "", final))
            donde = f"en {rama}" if rama else "sin rama de tarea"
            if rama and commits_nuevos(meta["clon"], rama, puntas):
                sigue_sin_avance, puntas = 0, None
            else:
                sigue_sin_avance += 1
            if sigue_sin_avance >= sigue_max:
                # Relanzar sin que nada avance gasta el tope diario y el límite de uso: lo mira Santos.
                texto = (f"{sigue_sin_avance} sesiones seguidas con motivo=sigue sin ningún commit nuevo "
                         f"({donde}): {explicacion}")
                anotar(rutas, tarea or "-", f"parado: {texto}")
                poner_estado(rutas, "parado", texto, tarea or "")
                avisar(rutas, f"{texto}. autonomo.sh no relanza más: míralo y vuelve a lanzarlo")
                print(f"autonomo: {texto}", file=sys.stderr)
                return 1
            anotar(rutas, tarea or "-", f"tarea a medias {donde}; la siguiente sesión retoma: {explicacion}")
            poner_estado(rutas, "parado" if una else "trabajando",
                         f"Tarea a medias {donde}; la siguiente sesión retoma", tarea or "")
            avisos.append(f"La sesión anterior dejó la tarea a medias {donde}. Retómala donde quedó: lee «Estado para "
                          "retomar» en su bitácora y los últimos commits de la rama.")
            if una:
                return 0
            continue
        sigue_sin_avance, puntas = 0, None
        if motivo == "lista":
            rama = ultimo(RAMA, final)
            if not rama:
                anotar(rutas, "-", "motivo=lista sin rama")
                continue
            rama = rama.group(1)
            ident = rama.split("/", 1)[1].split("-", 1)[0]
            # La rama contiene el origin/main del arranque; si no, trabajó sobre código viejo y no se integra
            # (0.16-codigos, punto 7). Vale también para una retomada: si no, bastaba relanzar tras el «parado» para
            # que la rama vieja pasara (revisión de seguridad). Una que no está en el clon la rechaza integrar.sh,
            # que además comprueba lo mismo contra el origin/main del momento.
            if rama in ramas_locales(meta["clon"]) and subprocess.run(
                    ["/usr/bin/git", "merge-base", "--is-ancestor", base, f"refs/heads/{rama}"], cwd=meta["clon"],
                    capture_output=True, env=entorno_git()).returncode != 0:  # nosec B603
                texto = (f"la rama {rama} no contiene origin/main {base[:12]} (salió de un main viejo o no lo ha "
                         "traído): no se integra; tráele origin/main o recréala desde él")
                anotar(rutas, ident, f"parado: {texto}")
                poner_estado(rutas, "parado", texto, ident)
                avisar(rutas, texto)
                return 1
            poner_estado(rutas, "integrando", rama, ident)
            codigo_i, resumen = integrar(rutas, meta, rama, autonomia["sesion_espera_terminar_s"])
            sha = sin_control(str(resumen.get("sha", "")))[:12]
            motivo_i = motivo_integrador(resumen)
            # Un código, un caso (0.16-codigos, ADR 0096). Solo el 5 es «CI en rojo y revert fallido»: el 12/12
            # un push fallido (entonces código 1) se anotó así y puso ci_rojo sin que hubiera CI.
            if codigo_i == 0:
                anotar(rutas, ident, "integrada", sha)
                git("fetch", "-q", "origin", cwd=meta["repo"], check=False)
            elif codigo_i == 3:
                anotar(rutas, ident, "puerta: no se integra sola", "", motivo_i)
                avisos.append(f"La rama {rama} espera a Santos para integrarse (puerta). Sigue con otra tarea.")
                poner_estado(rutas, "puerta", f"{rama} espera a Santos: {motivo_i}", ident)
                avisar(rutas, f"la rama {rama} no se integra sola (puerta: {motivo_i}); intégrala con "
                              f"scripts/git/integrar.sh {rama}")
            elif codigo_i == 4:
                anotar(rutas, ident, "CI en rojo: revertida", sha, motivo_i)
                avisos.append(f"El CI falló tras integrar {rama}; se revirtió. Arregla la tarea en {rama}-r1.")
                tarea = ident
            elif codigo_i == 5:
                anotar(rutas, ident, "CI en rojo sin poder revertir (código 5)", sha, motivo_i)
                poner_estado(rutas, "ci_rojo", f"CI en rojo y el revert falló: mira main ({motivo_i})", ident,
                             ci_rojo=True)
                avisar(rutas, f"CI en rojo tras integrar {rama} y el revert falló; main necesita a Santos")
                return 1
            else:
                if codigo_i == 1:
                    texto, estado_i = "no integrada: comprobación previa fallida; main intacto", "parado"
                elif codigo_i == 6:
                    texto, estado_i = "no integrada: el push a main falló (main intacto)", "parado"
                elif codigo_i in (130, 143):
                    texto, estado_i = f"integrador interrumpido por una señal (código {codigo_i}); revisa main", "parado"
                else:
                    texto, estado_i = f"error inesperado del integrador (código {codigo_i}); revisa main", "error"
                anotar(rutas, ident, texto, sha, motivo_i)
                poner_estado(rutas, estado_i, f"{texto}: {motivo_i}", ident)
                avisar(rutas, f"{rama}: {texto} ({motivo_i}). Detalle en el log del día de autonomo/")
                return 1
        elif motivo in ("fin_fase", "sin_tareas"):
            poner_estado(rutas, "parado", "No quedan tareas desbloqueadas en la fase")
            anotar(rutas, "-", "parado: fin de fase o sin tareas")
            return 0
        elif motivo == "atasco":
            # Un atasco no se arregla relanzando (0.16-atascos: siete sesiones seguidas hasta el tope diario con
            # la caché de pre-commit vacía). Se para en voz alta y lo mira Santos.
            explicacion = linea_saneada(rutas, MOTIVO.sub("", final))
            texto = f"el supervisor paró por atasco: {explicacion}"
            anotar(rutas, actual or "-", f"parado: {texto}")
            avisar(rutas, f"{texto}. autonomo.sh no relanza tras un atasco: arréglalo y vuelve a lanzarlo")
            raise Fallo(1, texto)
        elif motivo == "puerta":
            anotar(rutas, "-", f"el supervisor paró: {motivo}")
            poner_estado(rutas, "puerta", "Puerta abierta: mira estado.md")
            avisos.append("La sesión anterior paró en una puerta; sigue con otra tarea si la hay.")
        if una:
            return 0


def seco(rutas):
    """Prueba de arranque: lanza al supervisor una vez con SECO y enseña lo que dice. No integra nada."""
    meta = comprobar_instalacion(rutas)
    conf = config_instalada()
    preparar_clon(meta, conf["autonomia"])
    comprobar_cache_precommit(meta["clon"])
    comprobar_gitleaks(meta)
    if not contar_sesion(rutas, conf):
        raise Fallo(1, "Tope diario de sesiones")
    poner_estado(rutas, "trabajando", "Prueba en seco")
    final, salida, codigo = lanzar_sesion(rutas, meta, conf, SECO)
    if codigo != 0:
        texto = motivo_fallo(rutas, final, salida, codigo)
        poner_estado(rutas, "parado", texto)
        raise Fallo(1, texto)
    print(final.strip())
    poner_estado(rutas, "parado", "Prueba en seco terminada")
    anotar(rutas, "-", "prueba en seco: el supervisor arrancó")
    return 0


def estado(rutas):
    try:
        print(rutas.estado.read_text(encoding="utf-8"))
    except OSError:
        print("{}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument("--instalar", action="store_true")
    grupo.add_argument("--estado", action="store_true")
    grupo.add_argument("--seco", action="store_true")
    parser.add_argument("--una", action="store_true")
    parser.add_argument("--tarea")
    parser.add_argument("--repo", default=os.getcwd())
    args = parser.parse_args(argv)
    if args.seco and (args.una or args.tarea):
        print("autonomo: --seco no se combina con --una ni --tarea", file=sys.stderr)
        return 2
    if args.tarea and not re.fullmatch(r"\d+\.\d+", args.tarea):
        print("autonomo: la tarea va como 1.0, 2.3…", file=sys.stderr)
        return 2
    previos = {s: signal.signal(s, al_recibir) for s in (signal.SIGTERM, signal.SIGHUP)}
    try:
        return ejecutar(args)
    finally:
        for senal, previo in previos.items():
            signal.signal(senal, previo)


def ejecutar(args):
    try:
        rutas = Rutas(os.environ.get("PHARMASIGNAL_PRIVADO", ""))
        if args.estado:
            return estado(rutas)
        with open(rutas.candado, "a") as candado:
            try:
                fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print("autonomo: ya hay otro autonomo.sh en marcha", file=sys.stderr)
                return 75
            if args.instalar:
                return instalar(rutas, args.repo)
            try:
                return seco(rutas) if args.seco else bucle(rutas, una=args.una, tarea=args.tarea)
            except Fallo as error:
                # Nunca «trabajando» si ya no trabaja nadie: el motivo queda en estado.json (--estado).
                poner_estado(rutas, "parado", str(error))
                raise
            except (KeyboardInterrupt, Interrumpido) as error:
                if not getattr(error, "integrando", False):  # integrar() ya dejó su propio motivo
                    senal = "SIGINT (Ctrl+C)" if isinstance(error, KeyboardInterrupt) else str(error)
                    poner_estado(rutas, "parado", f"Parado por una señal: {senal}; la sesión hija se terminó")
                raise
    except Fallo as error:
        print(f"autonomo: {error}", file=sys.stderr)
        return error.codigo
    except KeyboardInterrupt:
        return 130
    except Interrumpido as error:
        return error.codigo


if __name__ == "__main__":
    sys.exit(main())
