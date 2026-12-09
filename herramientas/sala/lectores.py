"""Lectores de la sala de control (0.17): todo lo que la web enseña, sin efectos.

Solo lee. Nunca coge el candado del lanzador (miraría /proc/locks), nunca lanza
«git status» (escribe el índice) y nunca abre la lista privada, sus huellas, la
clave ni los ficheros de horas. Todo texto que sale hacia la web pasa por el
saneado del hook y, si hay huellas al día, por la comprobación de la lista
privada; sin huellas, los textos privados (estado.md, hoja, cierres) se ocultan.

Solo biblioteca estándar: el servidor corre con «python3 -I», fuera del .venv.
"""
import collections
import datetime
import importlib.util
import json
import os
import re
import subprocess  # nosec B404
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cola  # noqa: E402

RAIZ_REPO = Path(__file__).resolve().parents[2]
if str(RAIZ_REPO) not in sys.path:
    sys.path.insert(0, str(RAIZ_REPO))
from src import config  # noqa: E402


def _cargar_hook():
    ruta = RAIZ_REPO / ".claude" / "hooks" / "sala_evento.py"
    spec = importlib.util.spec_from_file_location("sala_evento", ruta)
    modulo = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(modulo)  # type: ignore[union-attr]
    return modulo


hook = _cargar_hook()

# Ficheros que la sala no abre nunca, ni aunque se le pida.
PROHIBIDOS = ("terminos_prohibidos.txt", "terminos.sha256", "clave")
LEER_MAX = 512_000
TEXTO_MAX = 6000
RETIRADA = "[línea retirada: contiene un término de la lista privada]"
OCULTO = "[oculto: faltan las huellas de la lista privada; arranca la sala con arrancar.sh]"
TAREA_EN_RAMA = re.compile(r"^fase(\d+)/(\d+\.\d+)-")
TAREA_EN_TEXTO = re.compile(r"\[(\d+\.\d+)\]")
MESES = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
         "jul": 7, "ago": 8, "sep": 9, "oct": 10, "nov": 11, "dic": 12}


class LecturaProhibida(PermissionError):
    pass


def leer(ruta, maximo=LEER_MAX):
    """Lee texto con tope de tamaño; nunca abre los ficheros prohibidos ni los de horas."""
    nombre = os.path.basename(str(ruta))
    if nombre in PROHIBIDOS or nombre.startswith("horas"):
        raise LecturaProhibida(nombre)
    with open(ruta, encoding="utf-8", errors="replace") as f:
        return f.read(maximo)


def leer_o_vacio(ruta, maximo=LEER_MAX):
    try:
        return leer(ruta, maximo)
    except LecturaProhibida:
        raise
    except OSError:
        return ""


# --- Saneado de lo que sale hacia la web ----------------------------------------

class Saneador:
    """Saneado del hook línea a línea y lista privada por huellas (recargadas si cambian)."""

    def __init__(self, privado):
        self.privado = str(privado) if privado else None
        self._huellas = None
        self._firma = None
        self._memo = {}  # (texto, maximo) -> saneado; se vacía si cambian las huellas

    def huellas(self):
        if not self.privado:
            return None
        ruta = os.path.join(self.privado, config.SALA_CARPETA, hook.FICHERO_HUELLAS)
        try:
            st = os.stat(ruta)
            firma = (st.st_mtime_ns, st.st_size)
        except OSError:
            return None
        if firma != self._firma:
            # La lee el hook, no la sala: la sala solo recibe sal y huellas.
            self._huellas = hook.cargar_huellas(self.privado)
            self._firma = firma
            self._memo = {}
        return self._huellas

    def linea(self, texto, maximo=300):
        texto = str(texto or "")
        clave = (texto, maximo)
        if clave in self._memo:
            return self._memo[clave]
        if len(self._memo) > 20_000:
            self._memo = {}
        self._memo[clave] = resultado = self._linea(texto, maximo)
        return resultado

    def _linea(self, texto, maximo):
        huellas = self.huellas()
        # Tope antes de comparar: una línea enorme no bloquea el hilo del servidor.
        texto = texto[: maximo + max(huellas[1], default=0) if huellas else maximo + 200]
        if huellas is not None and hook.contiene_termino(texto, huellas):
            return RETIRADA
        limpio = hook.sanear(texto, self.privado, maximo)
        return limpio[:maximo]

    def texto(self, texto, privado_personal=False, maximo=TEXTO_MAX):
        """Un bloque de varias líneas, línea a línea. Los privados se ocultan sin huellas."""
        if privado_personal and self.huellas() is None:
            return OCULTO
        lineas = [self.linea(x, 400) for x in str(texto or "").splitlines()]
        return "\n".join(lineas)[:maximo]


# --- Eventos -------------------------------------------------------------------------

class Eventos:
    """Seguimiento incremental de sala/eventos-AAAA-MM-DD.jsonl, con las últimas N líneas."""

    def __init__(self, carpeta, maximo=None):
        self.carpeta = Path(carpeta)
        self.lineas = collections.deque(maxlen=maximo or config.SALA_LINEAS_MEMORIA)
        self.fichero = None
        self.desplazamiento = 0
        self.siguiente_id = 1

    def _ficheros(self):
        try:
            return sorted(p for p in self.carpeta.glob("eventos-*.jsonl") if p.is_file())
        except OSError:
            return []

    def sondear(self):
        """Lee lo nuevo y devuelve la lista de eventos nuevos (cada uno con su «id»)."""
        nuevos = []
        ficheros = self._ficheros()
        if not ficheros:
            return nuevos
        if self.fichero is None:
            self.fichero = ficheros[-1]
            self.desplazamiento = 0
        nuevos += self._leer_desde()
        posteriores = [f for f in ficheros if f.name > self.fichero.name]
        for siguiente in posteriores:
            self.fichero, self.desplazamiento = siguiente, 0
            nuevos += self._leer_desde()
        return nuevos

    def _leer_desde(self):
        try:
            with open(self.fichero, "rb") as f:
                f.seek(0, os.SEEK_END)
                fin = f.tell()
                if fin < self.desplazamiento:
                    self.desplazamiento = 0  # truncado o sustituido
                f.seek(self.desplazamiento)
                bloque = f.read(min(fin - self.desplazamiento, 4_000_000))
        except OSError:
            return []
        completo = bloque.rfind(b"\n")
        if completo < 0:
            return []
        self.desplazamiento += completo + 1
        nuevos = []
        for crudo in bloque[:completo].split(b"\n"):
            try:
                evento = json.loads(crudo.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if not isinstance(evento, dict) or "evento" not in evento:
                continue
            evento = {k: str(evento.get(k) if evento.get(k) is not None else "")[:400] for k in ("ts", "sesion", "evento", "agente", "agente_id",
                                                      "herramienta", "resumen", "rama", "tarea",
                                                      "resultado", "uso_id")}
            evento["id"] = self.siguiente_id
            self.siguiente_id += 1
            self.lineas.append(evento)
            nuevos.append(evento)
        return nuevos


def aplicar_retencion(carpeta, dias=None, hoy=None):
    """Borra solo sala/eventos-AAAA-MM-DD.jsonl con más de «dias» días. Devuelve los borrados."""
    dias = config.SALA_RETENCION_DIAS if dias is None else dias
    hoy = hoy or datetime.date.today()
    borrados = []
    for ruta in Path(carpeta).glob("eventos-*.jsonl"):
        m = re.fullmatch(r"eventos-(\d{4}-\d{2}-\d{2})\.jsonl", ruta.name)
        if not m:
            continue
        try:
            fecha = datetime.date.fromisoformat(m.group(1))
        except ValueError:
            continue
        if (hoy - fecha).days > dias:
            try:
                ruta.unlink()
                borrados.append(ruta.name)
            except OSError:
                pass
    return borrados


# --- Agentes ---------------------------------------------------------------------------

def definiciones_agentes(raiz=RAIZ_REPO):
    """Nombre, descripción, modelo, esfuerzo y color del frontmatter de .claude/agents/*.md."""
    agentes = {}
    for ruta in sorted(Path(raiz, ".claude", "agents").glob("*.md")):
        texto = leer_o_vacio(ruta, 20_000)
        if not texto.startswith("---"):
            continue
        campos = {}
        for linea in texto.split("\n")[1:]:
            if linea.strip() == "---":
                break
            m = re.match(r"^([a-z_]+):\s*(.*)$", linea)
            if m:
                campos[m.group(1)] = m.group(2).strip().strip('"').strip("'")
        nombre = campos.get("name") or ruta.stem
        agentes[nombre] = {"nombre": nombre, "descripcion": campos.get("description", "")[:300],
                           "modelo": campos.get("model", ""), "esfuerzo": campos.get("effort", ""),
                           "color": campos.get("color", "")}
    return agentes


def _segundos(ts, ahora):
    try:
        return (ahora - datetime.datetime.fromisoformat(ts)).total_seconds()
    except (TypeError, ValueError):
        return 1e9


def estado_agentes(eventos, definiciones, ahora=None):
    """Estado de cada agente, delegaciones activas y últimas acciones, a partir de los eventos."""
    ahora = ahora or datetime.datetime.now().astimezone()
    acciones = collections.defaultdict(lambda: collections.deque(maxlen=config.SALA_ACCIONES_AGENTE))
    usos_abiertos = {}            # uso_id -> evento PreToolUse
    subagentes = {}               # agente_id -> evento SubagentStart
    ultimo = {}                   # agente -> último evento
    ultimo_principal = {}         # sesion -> último evento de la sesión principal
    for ev in eventos:
        agente = ev.get("agente") or "principal"
        if ev.get("resultado") == "descartado":
            continue
        tipo = ev.get("evento")
        if tipo in ("PreToolUse", "PostToolUse", "PostToolUseFailure", "SubagentStart", "SubagentStop",
                    "Notification", "UserPromptSubmit", "Stop"):
            acciones[agente].append({k: ev.get(k, "") for k in ("id", "ts", "evento", "herramienta",
                                                                 "resumen", "resultado", "tarea")})
        ultimo[agente] = ev
        if agente == "principal" and ev.get("sesion"):
            ultimo_principal[ev["sesion"]] = ev
        uso = ev.get("uso_id")
        if tipo == "PreToolUse" and uso:
            usos_abiertos[uso] = ev
        elif tipo in ("PostToolUse", "PostToolUseFailure") and uso:
            usos_abiertos.pop(uso, None)
        elif tipo == "SubagentStart" and ev.get("agente_id"):
            subagentes[ev["agente_id"]] = ev
        elif tipo == "SubagentStop" and ev.get("agente_id"):
            subagentes.pop(ev["agente_id"], None)
        elif tipo == "SessionEnd":
            for clave in [k for k, v in subagentes.items() if v.get("sesion") == ev.get("sesion")]:
                subagentes.pop(clave)
            for clave in [k for k, v in usos_abiertos.items() if v.get("sesion") == ev.get("sesion")]:
                usos_abiertos.pop(clave)
    usos_abiertos = {k: v for k, v in usos_abiertos.items()
                     if _segundos(v.get("ts"), ahora) < config.SALA_USO_CADUCA_S}
    activos = collections.defaultdict(list)
    for ev in subagentes.values():
        if _segundos(ev.get("ts"), ahora) < config.SALA_USO_CADUCA_S:
            activos[ev.get("agente")].append(ev)

    def abierto_de(agente):
        candidatos = [v for v in usos_abiertos.values() if (v.get("agente") or "principal") == agente]
        return max(candidatos, key=lambda v: v.get("id", 0)) if candidatos else None

    tarjetas = []
    nombres = ["principal"] + list(definiciones)  # el supervisor es un agente más desde la 0.16
    for nombre in nombres:
        definicion = definiciones.get(nombre, {})
        tarjeta = {"nombre": nombre, "modelo": definicion.get("modelo", ""),
                   "esfuerzo": definicion.get("esfuerzo", ""), "color": definicion.get("color", ""),
                   "descripcion": definicion.get("descripcion", ""), "estado": "reposo",
                   "herramienta": "", "detalle": "", "tarea": "", "desde": "",
                   "acciones": list(acciones.get(nombre, []))[::-1]}
        if nombre == "principal":
            tarjeta["descripcion"] = "Sesión principal: orquesta la tarea"
        ev = ultimo.get(nombre)
        abierto = abierto_de(nombre)
        vivo = bool(activos.get(nombre)) if nombre != "principal" else bool(
            ev and _segundos(ev.get("ts"), ahora) < config.SALA_PENSANDO_S and ev.get("evento") not in ("Stop", "SessionEnd"))
        if ev:
            tarjeta["tarea"] = ev.get("tarea", "")
            tarjeta["desde"] = ev.get("ts", "")
        if nombre == "principal":
            esperando = abierto is not None and abierto.get("herramienta") in ("Agent", "Task")
            permiso = any(e.get("evento") == "Notification" and e.get("resultado") == "permiso"
                          for e in ultimo_principal.values())
            if permiso:
                tarjeta.update(estado="permiso", detalle="Espera un permiso en la terminal")
            elif esperando:
                tarjeta.update(estado="esperando", herramienta="Agent", detalle=abierto.get("resumen", ""))
            elif abierto is not None:
                tarjeta.update(_estado_herramienta(abierto, ahora))
            elif vivo:
                tarjeta.update(estado="pensando")
        elif vivo:
            if abierto is not None:
                tarjeta.update(_estado_herramienta(abierto, ahora))
            else:
                tarjeta.update(estado="pensando")
            tarjeta["tarea"] = activos[nombre][-1].get("tarea", "") or tarjeta["tarea"]
        tarjetas.append(tarjeta)
    delegaciones = [{"de": "principal", "a": ev.get("agente"), "tarea": ev.get("tarea", ""),
                     "desde": ev.get("ts", "")} for lista in activos.values() for ev in lista]
    return tarjetas, delegaciones


def _estado_herramienta(abierto, ahora):
    estado = "sin_respuesta" if _segundos(abierto.get("ts"), ahora) > config.SALA_SIN_RESPUESTA_S else "herramienta"
    return {"estado": estado, "herramienta": abierto.get("herramienta", ""), "detalle": abierto.get("resumen", "")}


# --- Recursos ------------------------------------------------------------------------

class Recursos:
    def __init__(self, candado=None):
        self.candado = candado or config.LANZADOR_CANDADO
        self._cpu_anterior = None

    @staticmethod
    def memoria():
        datos = {}
        try:
            with open("/proc/meminfo", encoding="ascii") as f:
                for linea in f:
                    clave, _, valor = linea.partition(":")
                    if clave in ("MemTotal", "MemAvailable"):
                        datos[clave] = int(valor.split()[0]) / 1024 / 1024
        except (OSError, ValueError):
            pass
        return {"total_gb": round(datos.get("MemTotal", 0), 1),
                "disponible_gb": round(datos.get("MemAvailable", 0), 1),
                "umbral_gb": config.REFERENCIA_MEMORIA_MIN_GB}

    def cpu(self):
        try:
            with open("/proc/stat", encoding="ascii") as f:
                campos = [int(x) for x in f.readline().split()[1:]]
        except (OSError, ValueError):
            return None
        reposo, total = campos[3] + (campos[4] if len(campos) > 4 else 0), sum(campos)
        anterior, self._cpu_anterior = self._cpu_anterior, (reposo, total)
        if not anterior or total == anterior[1]:
            return None
        return round(100 * (1 - (reposo - anterior[0]) / (total - anterior[1])), 1)

    def spark(self, ahora=None):
        """¿Tiene alguien el candado? Solo stat, /proc/locks y el texto: nunca flock."""
        ahora = ahora or time.time()
        try:
            st = os.stat(self.candado)
        except OSError:
            return {"en_curso": False, "fase": "", "minutos": None}
        cogido = False
        try:
            with open("/proc/locks", encoding="ascii") as f:
                for linea in f:
                    partes = linea.split()
                    # «1: FLOCK  ADVISORY  WRITE 1234 08:20:51620 0 EOF»
                    for parte in partes:
                        if parte.count(":") == 2 and parte.rsplit(":", 1)[1] == str(st.st_ino):
                            cogido = True
        except OSError:
            pass
        if not cogido:
            return {"en_curso": False, "fase": "", "minutos": None}
        texto = leer_o_vacio(self.candado, 200)
        m = re.search(r"fase=(\S+)", texto)
        return {"en_curso": True, "fase": m.group(1)[:40] if m else "",
                "minutos": round((ahora - st.st_mtime) / 60, 1)}

    def foto(self):
        return {"memoria": self.memoria(), "cpu_pct": self.cpu(), "spark": self.spark()}


# --- Git, solo lectura ----------------------------------------------------------------

def _git_dirs(raiz):
    """(gitdir, commondir) de la raíz, leyendo .git sin lanzar git."""
    punto = Path(raiz, ".git")
    try:
        if punto.is_file():
            destino = leer(punto, 4000).strip()
            gitdir = Path(destino.split(":", 1)[1].strip())
            gitdir = gitdir if gitdir.is_absolute() else (Path(raiz) / gitdir)
            comun = gitdir
            if (gitdir / "commondir").is_file():
                comun = (gitdir / leer(gitdir / "commondir", 4000).strip()).resolve()
            return gitdir, comun
        if punto.is_dir():
            return punto, punto
    except (OSError, IndexError):
        pass
    return None, None


class Git:
    def __init__(self, raiz=RAIZ_REPO, saneador=None):
        self.raiz = Path(raiz)
        self.saneador = saneador or Saneador(None)
        self._firma = None
        self._cache = {"worktrees": [], "sin_integrar": [], "fusiones": []}

    def _ejecutar(self, *argumentos, cwd=None):
        entorno = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        entorno["GIT_OPTIONAL_LOCKS"] = "0"
        entorno["LC_ALL"] = "C.UTF-8"
        try:
            r = subprocess.run(["git", "--no-pager", *argumentos], cwd=cwd or self.raiz,  # nosec B603 B607
                               capture_output=True, text=True, timeout=5, env=entorno, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return r.stdout if r.returncode == 0 else ""

    def firma(self):
        _, comun = _git_dirs(self.raiz)
        if comun is None:
            return None
        marcas = []
        for base in (comun / "refs" / "heads", comun / "worktrees"):
            for raiz_dir, _, ficheros in os.walk(base):
                for nombre in ficheros:
                    if nombre in ("HEAD",) or "heads" in raiz_dir:
                        try:
                            marcas.append(os.stat(os.path.join(raiz_dir, nombre)).st_mtime_ns)
                        except OSError:
                            pass
        for nombre in ("HEAD", "packed-refs"):
            try:
                marcas.append(os.stat(comun / nombre).st_mtime_ns)
            except OSError:
                pass
        return (len(marcas), max(marcas, default=0))

    def foto(self):
        firma = self.firma()
        if firma is not None and firma == self._firma:
            return self._cache
        self._firma = firma
        worktrees = []
        actual = {}
        for linea in self._ejecutar("worktree", "list", "--porcelain").splitlines() + [""]:
            if not linea:
                if actual.get("ruta"):
                    worktrees.append(actual)
                actual = {}
            elif linea.startswith("worktree "):
                actual["ruta"] = linea[len("worktree "):]
            elif linea.startswith("branch refs/heads/"):
                actual["rama"] = linea[len("branch refs/heads/"):]
        datos = []
        for wt in worktrees:
            rama = wt.get("rama", "")
            m = TAREA_EN_RAMA.match(rama)
            commits = []
            if m:
                salida = self._ejecutar("log", "--no-merges", "-n", "15", "--format=%h%x1f%s%x1f%cI",
                                        "main.." + rama)
                for linea in salida.splitlines():
                    partes = linea.split("\x1f")
                    if len(partes) == 3:
                        commits.append({"hash": partes[0], "asunto": self.saneador.linea(partes[1], 200),
                                        "fecha": partes[2]})
            datos.append({"ruta": wt["ruta"], "nombre": os.path.basename(wt["ruta"]), "rama": rama,
                          "tarea": m.group(2) if m else "", "commits": commits})
        sin_integrar = [r.strip().lstrip("*+ ").strip() for r in
                        self._ejecutar("branch", "--no-merged", "main").splitlines() if r.strip()]
        fusiones = []
        for linea in self._ejecutar("log", "main", "--merges", "-n", "40",
                                    "--format=%H%x1f%P%x1f%s%x1f%cI").splitlines():
            partes = linea.split("\x1f")
            if len(partes) != 4:
                continue
            padres = partes[1].split()
            m = TAREA_EN_TEXTO.search(partes[2])
            if len(padres) != 2 or not m:
                continue
            fechas = self._ejecutar("log", "--format=%cI", f"{padres[0]}..{padres[1]}").split()
            fusiones.append({"tarea": m.group(1), "hash": partes[0][:7], "fecha": partes[3],
                             "commits": len(fechas), "inicio": min(fechas) if fechas else partes[3]})
        self._cache = {"worktrees": datos, "sin_integrar": [self.saneador.linea(r, 80) for r in sin_integrar],
                       "fusiones": fusiones}
        return self._cache


# --- Bitácora, progreso, estado, hoja e historial ---------------------------------------------

def secciones_markdown(texto):
    """[(nivel, título, cuerpo)] de un markdown."""
    secciones, actual = [], None
    for linea in texto.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*)$", linea)
        if m:
            if actual:
                secciones.append(actual)
            actual = [len(m.group(1)), m.group(2).strip(), []]
        elif actual:
            actual[2].append(linea)
    if actual:
        secciones.append(actual)
    resultado = []
    for i, (nivel, titulo, cuerpo) in enumerate(secciones):
        # El cuerpo incluye las subsecciones más profundas.
        lineas = list(cuerpo)
        for nivel2, titulo2, cuerpo2 in secciones[i + 1:]:
            if nivel2 <= nivel:
                break
            lineas += ["#" * nivel2 + " " + titulo2] + cuerpo2
        resultado.append((nivel, titulo, "\n".join(lineas).strip()))
    return resultado


def ultima_bitacora(raiz_worktree):
    carpeta = Path(raiz_worktree, "docs", "bitacora")
    entradas = sorted(p for p in carpeta.glob("*.md") if re.match(r"^\d{4}-\d{2}-\d{2}_", p.name))
    return entradas[-1] if entradas else None


def leer_ordenes(carpeta, saneador, maximo=10):
    """Últimas órdenes de la cola (0.16) con su estado: pendiente, entregada, aplicada o rechazada."""
    marcas = {}
    for datos in cola._lineas(Path(carpeta, cola.HECHAS)):  # noqa: SLF001
        if datos and isinstance(datos.get("id"), str):
            marcas[datos["id"]] = datos
    filas = []
    for datos in cola._lineas(Path(carpeta, cola.COLA)):  # noqa: SLF001
        if not datos or not isinstance(datos.get("id"), str) or datos.get("orden") not in cola.ORDENES:
            continue
        marca = marcas.get(datos["id"], {})
        filas.append({"id": saneador.linea(datos["id"], 40), "ts": saneador.linea(datos.get("ts", ""), 25),
                      "orden": datos["orden"], "estado": marca.get("resultado", "pendiente")
                      if marca.get("resultado") in cola.RESULTADOS + ("pendiente",) else "pendiente",
                      "detalle": saneador.linea(marca.get("detalle", ""), 300)})
    return filas[-maximo:][::-1]


ESTADOS_AUTONOMO = {"trabajando", "esperando_limite", "pausado", "integrando", "parado", "puerta", "ci_rojo"}


def leer_autonomo(privado, saneador):
    """Estado de scripts/autonomo.sh (autonomo/estado.json), o {} si no corre."""
    if not privado:
        return {}
    try:
        with open(Path(privado, "autonomo", "estado.json"), encoding="utf-8") as fichero:
            datos = json.loads(fichero.read(8192))
    except (OSError, ValueError):
        return {}
    if not isinstance(datos, dict) or datos.get("estado") not in ESTADOS_AUTONOMO:
        return {}
    tarea = datos.get("tarea")
    return {"estado": datos["estado"], "motivo": saneador.linea(datos.get("motivo", ""), 200),
            "tarea": tarea if isinstance(tarea, str) and re.fullmatch(r"\d+\.\d+", tarea) else "",
            "desde": saneador.linea(datos.get("desde", ""), 25),
            "ci_rojo": bool(datos.get("ci_rojo"))}


def leer_bitacora(ruta, saneador):
    vacio = {"fichero": "", "plan": "", "pasos": [], "retomar": "", "puertas": []}
    if ruta is None:
        return vacio
    resultado = dict(vacio, fichero=ruta.name)
    for _, titulo, cuerpo in secciones_markdown(leer_o_vacio(ruta)):
        if titulo.startswith("Plan") and not resultado["plan"]:
            resultado["plan"] = saneador.texto(cuerpo)
            resultado["pasos"] = [saneador.linea(m.group(1), 200)
                                  for m in re.finditer(r"^\s*\d+\.\s+(.*)$", cuerpo, re.M)]
        elif titulo.startswith("Estado para retomar"):
            resultado["retomar"] = saneador.texto(cuerpo)
        elif titulo.startswith("Puertas duras") or titulo.startswith("Puertas abiertas"):
            if cuerpo and not cuerpo.lstrip("-* ").lower().startswith("ninguna"):
                items = [m.group(1) for m in re.finditer(r"^\s*[-*]\s+(.*)$", cuerpo, re.M)] or [cuerpo]
                resultado["puertas"] += [saneador.linea(x, 600) for x in items
                                         if not x.lower().startswith("ninguna")]
    return resultado


def leer_progreso(privado, nombre_worktree):
    """El progreso de la tarea del worktree, o None si falta o está mal (entrada externa)."""
    if not privado:
        return None
    if nombre_worktree.startswith("pharmasignal-"):
        nombre = f"progreso-{nombre_worktree[len('pharmasignal-'):]}.json"
    else:
        nombre = "progreso.json"
    try:
        datos = json.loads(leer(Path(privado, nombre), 4000))
        if not isinstance(datos, dict):
            return None
        pasos = max(int(datos.get("pasos", 1) or 1), 1)
        return {"tarea": str(datos.get("tarea", ""))[:12], "pasos": pasos,
                "hechos": min(max(int(datos.get("hechos", 0) or 0), 0), pasos),
                "paso_actual": str(datos.get("paso_actual", ""))[:160],
                "agente": str(datos.get("agente", ""))[:40]}
    except (OSError, ValueError, TypeError):
        return None


def _fecha_fin_fase(titulo):
    m = re.search(r"–\s*(\d{1,2})\s+([a-z]{3})[a-z]*\.?\s+(\d{4})\)", titulo)
    if not m or m.group(2) not in MESES:
        return None
    try:
        return datetime.date(int(m.group(3)), MESES[m.group(2)], int(m.group(1)))
    except ValueError:
        return None


def leer_hoja(privado, saneador, hechas=(), en_curso=(), hoy=None):
    """Tablero por fase desde la hoja privada. El estado se corrige con git: lo fusionado en
    main es «hecha» y lo que tiene rama activa, «en curso» (la columna de la hoja va con retraso)."""
    if not privado:
        return []
    if saneador.huellas() is None:
        return [{"fase": "?", "titulo": OCULTO, "fin": None, "retraso_dias": None, "tareas": []}]
    hoy = hoy or datetime.date.today()
    fases, actual, columnas = [], None, None
    for linea in leer_o_vacio(Path(privado, "hoja_de_ruta.md")).splitlines():
        m = re.match(r"^##\s+Fase\s+(\d+)\s*·\s*(.*)$", linea)
        if m:
            fin = _fecha_fin_fase(m.group(2))
            actual = {"fase": m.group(1), "titulo": saneador.linea(m.group(2), 120),
                      "fin": fin.isoformat() if fin else None, "retraso_dias": None, "tareas": []}
            fases.append(actual)
            columnas = None
            continue
        if linea.startswith("## "):
            actual = None
            continue
        if actual is None or not linea.startswith("|"):
            continue
        celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
        if columnas is None:
            columnas = [c.lower() for c in celdas]
            continue
        if set("".join(celdas)) <= set("-: "):
            continue
        fila = dict(zip(columnas, celdas))
        ident = fila.get("id", "")
        if not re.fullmatch(r"\d+\.\d+", ident):
            continue
        estado = (fila.get("estado") or "pendiente").lower()
        if ident in hechas:
            estado = "hecha"
        elif ident in en_curso:
            estado = "en curso"
        elif "bloque" in estado:
            estado = "bloqueada"
        elif "hech" in estado:
            estado = "hecha"
        elif "curso" in estado:
            estado = "en curso"
        else:
            estado = "pendiente"
        actual["tareas"].append({"id": ident, "titulo": saneador.linea(fila.get("entregable", ""), 140),
                                 "estado": estado})
    for fase in fases:
        if fase["fin"] and any(t["estado"] != "hecha" for t in fase["tareas"]):
            retraso = (hoy - datetime.date.fromisoformat(fase["fin"])).days
            fase["retraso_dias"] = retraso if retraso > 0 else 0
    return fases


def leer_estado_md(privado, saneador):
    if not privado:
        return ""
    return saneador.texto(leer_o_vacio(Path(privado, "estado.md")), privado_personal=True)


def agentes_de_bitacora(raiz, tarea, conocidos):
    """Agentes que intervinieron en una tarea, de las líneas «- Agentes:» de su bitácora."""
    nombres = set()
    for ruta in Path(raiz, "docs", "bitacora").glob(f"*_{tarea}-*.md"):
        for linea in leer_o_vacio(ruta, 20_000).splitlines():
            if linea.startswith("- Agentes:"):
                for trozo in re.split(r"[,;]| y ", linea.split(":", 1)[1]):
                    palabra = re.match(r"\s*([a-z][a-z\-]+)", trozo)
                    if palabra and palabra.group(1) in conocidos:
                        nombres.add(palabra.group(1))
    return sorted(nombres)


def leer_historial(raiz, fusiones, privado, saneador, conocidos=()):
    cierres = {}
    if privado and saneador.huellas() is not None:
        for ruta in sorted(Path(privado, "cierres").glob("*.md")):
            m = re.match(r"^\d{4}-\d{2}-\d{2}_(\d+\.\d+)-", ruta.name)
            if m:
                cierres.setdefault(m.group(1), []).append(ruta.name)
    historial = []
    for fusion in fusiones:
        try:
            dias = (datetime.datetime.fromisoformat(fusion["fecha"])
                    - datetime.datetime.fromisoformat(fusion["inicio"])).days
        except ValueError:
            dias = None
        historial.append({"tarea": fusion["tarea"], "fecha": fusion["fecha"][:10], "commits": fusion["commits"],
                          "dias": dias, "agentes": agentes_de_bitacora(raiz, fusion["tarea"], set(conocidos)),
                          "cierres": len(cierres.get(fusion["tarea"], [])), "ci": None})
    return historial


# --- La foto completa ------------------------------------------------------------------------------

class Sala:
    """Junta todos los lectores. «sondear» se llama desde un único hilo."""

    def __init__(self, privado, raiz=RAIZ_REPO, candado=None):
        self.privado = str(privado) if privado else None
        self.raiz = Path(raiz)
        self.carpeta = Path(self.privado, config.SALA_CARPETA) if self.privado else None
        self.saneador = Saneador(self.privado)
        self.eventos = Eventos(self.carpeta) if self.carpeta else None
        self.recursos = Recursos(candado)
        self.git = Git(self.raiz, self.saneador)
        self.definiciones = definiciones_agentes(self.raiz)
        self._cache = {}

    def _memo(self, clave, firma, funcion):
        """Recalcula solo si cambia la firma (mtimes, huellas…): cada sondeo es casi gratis."""
        guardado = self._cache.get(clave)
        if guardado is None or guardado[0] != firma:
            guardado = (firma, funcion())
            self._cache[clave] = guardado
        return guardado[1]

    @staticmethod
    def _mtimes(*rutas):
        marcas = []
        for ruta in rutas:
            try:
                st = os.stat(ruta)
                marcas.append((st.st_mtime_ns, st.st_size))
            except OSError:
                marcas.append(None)
        return tuple(marcas)

    def sondear(self):
        return self.eventos.sondear() if self.eventos else []

    def foto(self, ahora=None):
        ahora = ahora or datetime.datetime.now().astimezone()
        self.saneador.huellas()  # refresca la firma de las huellas antes de usar las cachés
        eventos = list(self.eventos.lineas) if self.eventos else []
        agentes, delegaciones = estado_agentes(eventos, self.definiciones, ahora)
        git = self.git.foto()
        hechas = {f["tarea"] for f in git["fusiones"]}
        tareas = []
        for wt in git["worktrees"]:
            if not wt["tarea"]:
                continue
            ruta = Path(wt["ruta"])
            fichero = ultima_bitacora(ruta)
            bitacora = self._memo(("bitacora", str(ruta)), (fichero, self._mtimes(fichero) if fichero else None,
                                                             self.saneador._firma),
                                  lambda f=fichero: leer_bitacora(f, self.saneador))
            tareas.append({"tarea": wt["tarea"], "rama": wt["rama"], "worktree": wt["nombre"],
                           "progreso": leer_progreso(self.privado, wt["nombre"]), "bitacora": bitacora,
                           "commits": wt["commits"]})
        en_curso = {t["tarea"] for t in tareas}
        puertas = [{"tarea": t["tarea"], "texto": p} for t in tareas for p in t["bitacora"]["puertas"]]
        permisos = [{"agente": "principal", "texto": "Un permiso espera respuesta en la terminal"}
                    for a in agentes if a["nombre"] == "principal" and a["estado"] == "permiso"]
        return {
            "generado": ahora.isoformat(timespec="seconds"),
            "tareas": tareas,
            "agentes": agentes,
            "delegaciones": delegaciones,
            "recursos": self.recursos.foto(),
            "puertas": puertas,
            "permisos": permisos,
            "eventos": eventos[-200:],
            "hoja": self._memo("hoja", (self._mtimes(Path(self.privado or "", "hoja_de_ruta.md")),
                                        frozenset(hechas), frozenset(en_curso), ahora.date(), self.saneador._firma),
                               lambda: leer_hoja(self.privado, self.saneador, hechas, en_curso, ahora.date())),
            "historial": self._memo("historial", (self.git._firma, self._mtimes(Path(self.privado or "", "cierres")),
                                                  self.saneador._firma),
                                    lambda: leer_historial(self.raiz, git["fusiones"], self.privado, self.saneador,
                                                           self.definiciones)),
            "sin_integrar": git["sin_integrar"],
            "estado_md": self._memo("estado_md", (self._mtimes(Path(self.privado or "", "estado.md")),
                                                  self.saneador._firma),
                                    lambda: leer_estado_md(self.privado, self.saneador)),
            "pausa": bool(self.carpeta and (self.carpeta / "pausa").exists()),
            "ordenes": leer_ordenes(self.carpeta, self.saneador) if self.carpeta else [],
            "autonomo": leer_autonomo(self.privado, self.saneador),
            "huellas": self.saneador.huellas() is not None,
        }
