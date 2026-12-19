"""
sello.py

Sello de ejecución (tarea 0.4, ADR 0024). Cada tabla Delta que escribe el
proyecto lleva, en el userMetadata del mismo commit que sus datos, un JSON con:

- version: versión del formato del sello.
- ejecucion: id de la ejecución (AAAAMMDD-<8 hex>), sin hora.
- origen: «lanzador» o «manual» (solo los scripts de [[lanzador.fuera]]).
- commit y sucio: commit de git del código y si había cambios sin commitear.
- fase y script: quién escribió la tabla.
- trimestres: trimestres de FAERS de los que salen los datos.
- entradas: versión Delta de cada tabla leída, con la ruta relativa a la base.
- equivalencias (opcional, 1.1): versión de RxNorm y sha256 del meta.json del
  diccionario de equivalencias que usó la tabla. Solo está si la tabla (o una
  de sus entradas) usó el diccionario; los sellos anteriores siguen siendo válidos.

El sello no lleva hora, usuario, máquina ni rutas absolutas: viaja en el
paquete público de la demo.

Se lee sin Spark, con deltalake: el sello vigente de una tabla es el del último
commit que cambió datos (OPTIMIZE, VACUUM y similares no lo tapan). Si el log ya
no conserva ese commit, se busca en la tabla de ejecuciones del lanzador, que
guarda qué tabla y qué versión escribió cada ejecución.

Solo usa la biblioteca estándar, deltalake y pyarrow, para que sirva en el
pipeline, en el venv de traducción y en la imagen de Docker.
"""

import hashlib
import json
import os
import re
import secrets
import shutil
# subprocess solo lanza git por ruta absoluta y sin shell, para leer el commit.
import subprocess  # nosec B404
import sys
from datetime import date
from pathlib import Path

from src import config

VERSION_SELLO = 1

# Variables de entorno con las que el lanzador pasa la ejecución a los scripts.
VAR_EJECUCION = "PHARMASIGNAL_EJECUCION"
VAR_COMMIT = "PHARMASIGNAL_COMMIT"
VAR_SUCIO = "PHARMASIGNAL_SUCIO"
VAR_FASE = "PHARMASIGNAL_FASE"

# Mismo código que un error de uso del lanzador.
SALIDA_SIN_LANZADOR = 2

ORIGENES = ("lanzador", "manual")

# Se comprueban con fullmatch: con match, «$» deja pasar un salto de línea final.
RE_ID = re.compile(r"^\d{8}-[0-9a-f]{8}$")
RE_COMMIT = re.compile(r"^[0-9a-f]{40}$")
RE_TRIMESTRE = re.compile(r"^\d{4}q[1-4]$")
RE_FASE = re.compile(r"^[a-z_]{1,40}$")
RE_VERSION_RXNORM = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
RE_SHA256 = re.compile(r"^[0-9a-f]{64}$")
# Rutas relativas sencillas: sin barra inicial, sin espacios y sin «..».
RE_RUTA = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]{0,199}$")

# Operaciones de Delta que no cambian los datos de la tabla: no tapan el sello.
OPERACIONES_SIN_DATOS = frozenset({
    "OPTIMIZE",
    "VACUUM START",
    "VACUUM END",
    "SET TBLPROPERTIES",
    "UNSET TBLPROPERTIES",
    "ADD CONSTRAINT",
    "DROP CONSTRAINT",
    "ADD COLUMNS",
    "ADD COLUMN",
    "CHANGE COLUMN",
    "RENAME COLUMN",
    "UPGRADE PROTOCOL",
    "ADD FEATURE",
    "DROP FEATURE",
    "REORG",
    "UPDATE FIELD METADATA",
    "UPDATE TABLE METADATA",
})


class SelloInvalido(ValueError):
    """El sello no cumple el formato esperado."""


# ── Piezas sueltas ────────────────────────────────────────────────────────────

def nuevo_id(hoy=None):
    """Id de ejecución: la fecha (sin hora) y 8 caracteres hexadecimales al azar."""
    hoy = date.today() if hoy is None else hoy
    return f"{hoy:%Y%m%d}-{secrets.token_hex(4)}"


def estado_git(raiz):
    """Devuelve (commit, sucio) del repositorio, o (None, None) si no hay git o repo.

    «sucio» es True si hay cambios sin commitear, ficheros nuevos sin ignorar
    incluidos: un script nuevo sin commitear tampoco está en el commit.
    """
    git = shutil.which("git")
    if git is None:
        return None, None
    try:
        sha = subprocess.run(  # nosec B603
            [git, "-C", str(raiz), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        estado = subprocess.run(  # nosec B603
            [git, "-C", str(raiz), "status", "--porcelain"],
            capture_output=True, text=True, check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None, None
    if not RE_COMMIT.fullmatch(sha):
        return None, None
    return sha, bool(estado.strip())


def relativa(ruta, base=None):
    """Ruta de una tabla relativa a la base, con «/». Falla si cae fuera de la base."""
    base = Path(config.BASE if base is None else base).resolve()
    try:
        rel = Path(ruta).resolve().relative_to(base).as_posix()
    except ValueError:
        raise ValueError(f"la tabla no está dentro de la base del proyecto: {Path(ruta).name}") from None
    if not _ruta_valida(rel):
        raise ValueError(f"ruta relativa no válida para el sello: {rel}")
    return rel


def version(ruta):
    """Versión Delta vigente de una tabla, sin cargar la lista de ficheros."""
    from deltalake import DeltaTable
    return DeltaTable(str(ruta), without_files=True).version()


# ── Validación ────────────────────────────────────────────────────────────────

def _ruta_valida(rel):
    return (isinstance(rel, str) and bool(RE_RUTA.fullmatch(rel))
            and ".." not in rel.split("/") and "//" not in rel)


def validar(sello):
    """Comprueba el formato del sello y lo devuelve; lanza SelloInvalido si no vale.

    El sello viaja en el paquete público de la demo: la interfaz solo pinta lo
    que pasa por aquí.
    """
    if not isinstance(sello, dict):
        raise SelloInvalido("no es un objeto")
    esperadas = {"version", "ejecucion", "origen", "commit", "sucio", "fase",
                 "script", "trimestres", "entradas"}
    if set(sello) - {"equivalencias"} != esperadas:
        raise SelloInvalido("claves inesperadas")
    if "equivalencias" in sello:
        eq = sello["equivalencias"]
        if (not isinstance(eq, dict) or set(eq) != {"version_rxnorm", "sha256"}
                or not isinstance(eq["version_rxnorm"], str)
                or not RE_VERSION_RXNORM.fullmatch(eq["version_rxnorm"])
                or not isinstance(eq["sha256"], str) or not RE_SHA256.fullmatch(eq["sha256"])):
            raise SelloInvalido("equivalencias")
    if sello["version"] != VERSION_SELLO:
        raise SelloInvalido("versión de sello desconocida")
    if not isinstance(sello["ejecucion"], str) or not RE_ID.fullmatch(sello["ejecucion"]):
        raise SelloInvalido("id de ejecución")
    if sello["origen"] not in ORIGENES:
        raise SelloInvalido("origen")
    if sello["commit"] is not None and (not isinstance(sello["commit"], str)
                                        or not RE_COMMIT.fullmatch(sello["commit"])):
        raise SelloInvalido("commit")
    if sello["sucio"] is not None and not isinstance(sello["sucio"], bool):
        raise SelloInvalido("sucio")
    if sello["fase"] is not None and (not isinstance(sello["fase"], str)
                                      or not RE_FASE.fullmatch(sello["fase"])):
        raise SelloInvalido("fase")
    if not _ruta_valida(sello["script"]):
        raise SelloInvalido("script")
    trimestres = sello["trimestres"]
    if trimestres is not None:
        if not isinstance(trimestres, list) or not all(
                isinstance(t, str) and RE_TRIMESTRE.fullmatch(t) for t in trimestres):
            raise SelloInvalido("trimestres")
    entradas = sello["entradas"]
    if not isinstance(entradas, dict):
        raise SelloInvalido("entradas")
    for rel, v in entradas.items():
        if not _ruta_valida(rel) or not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise SelloInvalido("entradas")
    return sello


def desde_texto(texto):
    """Sello validado a partir del texto del userMetadata, o None si no hay o no vale."""
    if not isinstance(texto, str) or not texto:
        return None
    try:
        return validar(json.loads(texto))
    except (ValueError, SelloInvalido):
        return None


def a_texto(sello):
    """Texto JSON estable del sello (claves ordenadas, sin espacios)."""
    return json.dumps(validar(sello), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


# ── Lectura del sello vigente ─────────────────────────────────────────────────

def leer(ruta, ejecuciones=None, base=None):
    """Sello vigente de una tabla, o None si no tiene.

    Es el del último commit que cambió datos. Devuelve el sello con dos claves
    más: «version_tabla» (versión Delta de ese commit) y «via» («log» si sale
    del log de la tabla; «ejecuciones» si el log ya no conserva el commit y se
    ha encontrado en la tabla de ejecuciones del lanzador).
    """
    from deltalake import DeltaTable
    dt = DeltaTable(str(ruta), without_files=True)
    actual = dt.version()
    for commit in dt.history():  # del más reciente al más antiguo
        if commit.get("operation") in OPERACIONES_SIN_DATOS:
            continue
        sello = desde_texto(commit.get("userMetadata"))
        if sello is None:
            return None
        return {**sello, "version_tabla": commit.get("version"), "via": "log"}
    return _desde_ejecuciones(ruta, actual, ejecuciones, base)


def _desde_ejecuciones(ruta, actual, ejecuciones, base):
    """Busca la última escritura anotada de la tabla con versión <= la vigente."""
    ejecuciones = config.RUTAS_EJECUCIONES if ejecuciones is None else ejecuciones
    if not (Path(ejecuciones) / "_delta_log").is_dir():
        return None
    from deltalake import DeltaTable
    try:
        rel = relativa(ruta, base)
    except ValueError:
        return None
    filas = DeltaTable(str(ejecuciones)).to_pyarrow_table(
        columns=["tabla", "version", "sello"]).to_pylist()
    candidatas = [f for f in filas
                  if f["tabla"] == rel and f["version"] is not None and f["version"] <= actual]
    if not candidatas:
        return None
    ultima = max(candidatas, key=lambda f: f["version"])
    sello = desde_texto(ultima["sello"])
    if sello is None:
        return None
    return {**sello, "version_tabla": ultima["version"], "via": "ejecuciones"}


def tablas_de_ejecucion(ejecucion, carpetas, base=None):
    """Tablas Delta de las carpetas que escribió una ejecución: [(tabla, versión, sello)].

    Recorre las subcarpetas con _delta_log y se queda con los commits cuyo sello
    lleva ese id. Lo usa el lanzador para anotar la tabla de ejecuciones.
    """
    from deltalake import DeltaTable
    escritas = []
    for carpeta in carpetas:
        carpeta = Path(carpeta)
        if not carpeta.is_dir():
            continue
        for tabla in sorted(p for p in carpeta.iterdir() if (p / "_delta_log").is_dir()):
            for commit in DeltaTable(str(tabla), without_files=True).history():
                sello = desde_texto(commit.get("userMetadata"))
                if sello is not None and sello["ejecucion"] == ejecucion:
                    escritas.append((relativa(tabla, base), commit["version"], a_texto(sello)))
    return sorted(escritas)


# ── Tabla de ejecuciones ──────────────────────────────────────────────────────

def _esquema_ejecuciones():
    import pyarrow as pa
    return pa.schema([
        ("ejecucion", pa.string()),
        ("fecha", pa.string()),
        ("origen", pa.string()),
        ("commit", pa.string()),
        ("sucio", pa.bool_()),
        ("orden", pa.string()),
        ("codigo_salida", pa.int32()),
        ("tabla", pa.string()),
        ("version", pa.int64()),
        ("sello", pa.string()),
    ])


def anotar_ejecucion(ruta, ejecucion, origen, commit, sucio, orden, codigo_salida,
                     escritas, script, fecha=None):
    """Añade a la tabla de ejecuciones una fila por tabla escrita (o una sin tabla).

    El commit de esta escritura también lleva sello, como todos los del proyecto.
    """
    import pyarrow as pa
    from deltalake import CommitProperties, write_deltalake
    fecha = (date.today() if fecha is None else fecha).isoformat()
    comunes = {"ejecucion": ejecucion, "fecha": fecha, "origen": origen, "commit": commit,
               "sucio": sucio, "orden": orden, "codigo_salida": codigo_salida}
    filas = [{**comunes, "tabla": t, "version": v, "sello": s} for t, v, s in escritas]
    if not filas:
        filas = [{**comunes, "tabla": None, "version": None, "sello": None}]
    propio = {"version": VERSION_SELLO, "ejecucion": ejecucion, "origen": origen,
              "commit": commit, "sucio": sucio, "fase": None, "script": script,
              "trimestres": None, "entradas": {}}
    write_deltalake(
        str(ruta),
        pa.Table.from_pylist(filas, schema=_esquema_ejecuciones()),
        mode="append",
        commit_properties=CommitProperties(custom_metadata={"userMetadata": a_texto(propio)}),
    )


# ── La ejecución vista desde un script ────────────────────────────────────────

class Ejecucion:
    """Lo que un script necesita para sellar lo que escribe.

    Se crea con Ejecucion.desde_lanzador(__file__) (scripts del lanzador) o con
    Ejecucion.manual(__file__) (scripts de [[lanzador.fuera]]). Cada lectura con
    leer_delta() fija la versión vigente con versionAsOf y la anota como
    entrada, para que lo anotado sea exactamente lo leído.
    """

    def __init__(self, ejecucion, origen, commit, sucio, fase, script, base=None, raiz=None):
        self.base = config.BASE if base is None else base
        raiz = config.RAIZ_REPO if raiz is None else raiz
        self.ejecucion = ejecucion
        self.origen = origen
        self.commit = commit
        self.sucio = sucio
        self.fase = fase
        self.script = relativa(script, raiz)
        self.entradas = {}
        self.equivalencias = None
        self._trimestres = set()
        self._sin_trimestres = False
        # Comprueba ya el formato, para fallar antes de leer nada.
        self.sello()

    @classmethod
    def desde_lanzador(cls, script, entorno=None, **kw):
        """Ejecución del lanzador, desde las variables de entorno. Sin ellas, sale con 2."""
        entorno = os.environ if entorno is None else entorno
        ejecucion = entorno.get(VAR_EJECUCION, "")
        if not RE_ID.fullmatch(ejecucion):
            print(f"Error: {Path(script).name} escribe tablas y solo se ejecuta con el "
                  "lanzador, que pone el sello: python src/lanzador.py --solo <fase>",
                  file=sys.stderr)
            sys.exit(SALIDA_SIN_LANZADOR)
        commit = entorno.get(VAR_COMMIT) or None
        sucio = {"1": True, "0": False}.get(entorno.get(VAR_SUCIO, ""))
        fase = entorno.get(VAR_FASE) or None
        return cls(ejecucion, "lanzador", commit, sucio, fase, script, **kw)

    @classmethod
    def manual(cls, script, raiz=None, **kw):
        """Ejecución a mano de un script de [[lanzador.fuera]], con su propio id y commit."""
        raiz = config.RAIZ_REPO if raiz is None else raiz
        commit, sucio = estado_git(raiz)
        return cls(nuevo_id(), "manual", commit, sucio, None, script, raiz=raiz, **kw)

    def anotar(self, ruta):
        """Anota la versión vigente de una tabla de entrada y la devuelve."""
        v = version(ruta)
        self.entradas[relativa(ruta, self.base)] = v
        previo = leer(ruta, base=self.base)
        if previo is None or previo["trimestres"] is None:
            self._sin_trimestres = True
        else:
            self._trimestres.update(previo["trimestres"])
        # La versión de las equivalencias se hereda de la entrada que la lleva (1.1).
        if previo is not None and previo.get("equivalencias") is not None:
            self._fijar_equivalencias(previo["equivalencias"])
        return v

    def _fijar_equivalencias(self, eq):
        if self.equivalencias is not None and self.equivalencias != eq:
            raise SelloInvalido("las entradas usan versiones distintas de las equivalencias")
        self.equivalencias = dict(eq)

    def anotar_equivalencias(self, directorio):
        """Anota la versión del diccionario de equivalencias que usa lo que se escribe.

        Lee meta.json (no valida el diccionario: eso lo hace quien lo carga) y
        guarda su versión de RxNorm y su sha256, que a su vez fija las sumas de
        todos los ficheros. Devuelve lo anotado.
        """
        ruta = Path(directorio) / "meta.json"
        datos = ruta.read_bytes()
        meta = json.loads(datos)
        eq = {"version_rxnorm": meta["version_rxnorm"],
              "sha256": hashlib.sha256(datos).hexdigest()}
        validar({**self.sello(), "equivalencias": eq})
        self._fijar_equivalencias(eq)
        return dict(eq)

    def leer_delta(self, spark, ruta, anotar=True):
        """Lee una tabla Delta con Spark fijada en su versión vigente.

        Con anotar=False (tablas temporales de la propia ejecución) se fija la
        versión, pero no se anota como entrada.
        """
        v = self.anotar(ruta) if anotar else version(ruta)
        return spark.read.format("delta").option("versionAsOf", v).load(str(ruta))

    def sello(self, trimestres=None):
        """Sello de lo que se escribe ahora.

        Los trimestres son los dados (ingesta) o la unión de los de las
        entradas; None si alguna entrada no tiene sello o no hay entradas.
        """
        if trimestres is not None:
            trimestres = sorted(set(trimestres))
        elif self.entradas and not self._sin_trimestres:
            trimestres = sorted(self._trimestres)
        sello = {
            "version": VERSION_SELLO,
            "ejecucion": self.ejecucion,
            "origen": self.origen,
            "commit": self.commit,
            "sucio": self.sucio,
            "fase": self.fase,
            "script": self.script,
            "trimestres": trimestres,
            "entradas": dict(sorted(self.entradas.items())),
        }
        if self.equivalencias is not None:
            sello["equivalencias"] = dict(self.equivalencias)
        return validar(sello)

    def opciones_escritura(self, trimestres=None):
        """Opciones del writer de Spark: el sello va en el mismo commit que los datos."""
        return {"userMetadata": a_texto(self.sello(trimestres))}

    def commit_properties(self, trimestres=None):
        """CommitProperties de deltalake con el sello, para write_deltalake."""
        from deltalake import CommitProperties
        return CommitProperties(custom_metadata={"userMetadata": a_texto(self.sello(trimestres))})
