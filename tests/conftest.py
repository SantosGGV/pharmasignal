"""Configuración común de las pruebas.

Incluye la maquinaria de la prueba de referencia de extremo a extremo (0.5):
las opciones, los marcadores y la fixture que lanza el pipeline sobre la muestra
sintética con el lanzador, en una base temporal. Solo se ejecuta si se pide.
"""
import contextlib
import io
import json
import os
import re
import resource
import shutil
# subprocess solo lanza sys.executable con una orden fija, sin shell.
import subprocess  # nosec B404
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from src import config as cfg

# Las cifras de memoria y tiempo de cada módulo con ejecución de referencia; las
# imprime pytest_terminal_summary al final, también sin -s.
MEDIDAS = {}

# Líneas de la cola de salida y de los logs que se enseñan si la ejecución falla.
LINEAS_COLA = 40
INTERVALO_SONDA_S = 1.0


@pytest.fixture(autouse=True)
def sin_variables_git(monkeypatch):
    """Quita todas las variables de entorno GIT_* mientras dura cada prueba.

    Dentro del hook de pre-commit en un worktree, git exporta GIT_DIR y
    GIT_INDEX_FILE con rutas absolutas. Si se heredan, las órdenes de git que
    lanzan las pruebas en sus repositorios temporales tocarían el índice y la
    config del repositorio de verdad en vez de los suyos.
    """
    for nombre in [n for n in os.environ if n.startswith("GIT_")]:
        monkeypatch.delenv(nombre)


# --- Opciones y marcadores de la prueba de referencia ----------------------------

def pytest_addoption(parser):
    grupo = parser.getgroup("referencia", "Prueba de referencia (0.5)")
    grupo.addoption("--referencia", action="store_true", default=False,
                    help="ejecuta las pruebas de extremo a extremo sobre la muestra sintética "
                         "(lanza Spark con el lanzador y su candado; pide memoria libre)")
    grupo.addoption("--referencia-mutaciones", action="store_true", default=False,
                    help="ejecuta las mutaciones reales sobre una copia temporal del código "
                         "(una ejecución completa por mutación)")
    grupo.addoption("--huella-nueva", metavar="RUTA", default=None,
                    help="escribe la huella de esta ejecución en RUTA, fuera del repositorio, "
                         "y no la compara con tests/referencia/huella.json")


def destino_huella_nueva(ruta):
    """Ruta absoluta del fichero de la huella nueva; falla si cae dentro del repositorio
    o si ya existe. Una carpeta existente recibe `huella.json`."""
    destino = Path(ruta).expanduser().resolve()
    if destino.is_dir():
        destino = destino / "huella.json"
    raiz = cfg.RAIZ_REPO.resolve()
    if destino == raiz or raiz in destino.parents:
        raise pytest.UsageError(
            f"--huella-nueva: {destino} está dentro del repositorio; la huella del repositorio "
            "no se sobrescribe sola, elige una ruta fuera de él")
    if destino.exists():
        raise pytest.UsageError(f"--huella-nueva: {destino} ya existe y no se sobrescribe")
    return destino


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "referencia: prueba de extremo a extremo de la referencia (0.5); pide --referencia")
    config.addinivalue_line(
        "markers", "referencia_mutaciones: mutaciones reales de la referencia (0.5); "
                   "pide --referencia-mutaciones")
    nueva = config.getoption("--huella-nueva")
    if nueva is not None:
        if not (config.getoption("--referencia") or config.getoption("--referencia-mutaciones")):
            raise pytest.UsageError("--huella-nueva solo tiene sentido con --referencia")
        destino_huella_nueva(nueva)
    # Las sesiones de Spark de las pruebas escriben su temporal en [lanzador] temporal,
    # no en /tmp (solo lectura en el sandbox). TMPDIR no se toca: es el de tmp_path.
    spark = cfg.entorno_spark()
    os.environ["SPARK_LOCAL_DIRS"] = spark["SPARK_LOCAL_DIRS"]
    os.environ["SPARK_SUBMIT_OPTS"] = spark["SPARK_SUBMIT_OPTS"]


def pytest_collection_modifyitems(config, items):
    """Sin la opción correspondiente, las pruebas marcadas se saltan."""
    pedidos = {"referencia": config.getoption("--referencia"),
               "referencia_mutaciones": config.getoption("--referencia-mutaciones")}
    avisos = {"referencia": "prueba de referencia de extremo a extremo: pide --referencia",
              "referencia_mutaciones": "mutaciones de la referencia: pide --referencia-mutaciones"}
    for marca, pedido in pedidos.items():
        if pedido:
            continue
        salto = pytest.mark.skip(reason=avisos[marca])
        for item in items:
            if marca in item.keywords:
                item.add_marker(salto)


def pytest_terminal_summary(terminalreporter):
    if not MEDIDAS:
        return
    terminalreporter.section("Prueba de referencia: medidas de la ejecución")
    for modulo, m in MEDIDAS.items():
        terminalreporter.write_line(f"{modulo}:")
        for clave, valor in m.items():
            terminalreporter.write_line(f"  {clave}: {valor}")


# --- Medidas ----------------------------------------------------------------------

def memoria_disponible_gb():
    """MemAvailable de /proc/meminfo, en GB (GiB)."""
    with open("/proc/meminfo", encoding="ascii") as f:
        for linea in f:
            if linea.startswith("MemAvailable:"):
                return int(linea.split()[1]) / 1024 ** 2
    raise RuntimeError("/proc/meminfo no tiene MemAvailable")


class SondaMemoria(threading.Thread):
    """Mínimo de MemAvailable mientras corre, sondeado cada segundo en un hilo."""

    def __init__(self, intervalo=INTERVALO_SONDA_S):
        super().__init__(daemon=True)
        self.intervalo = intervalo
        self.minimo = memoria_disponible_gb()
        self._parar = threading.Event()

    def run(self):
        while not self._parar.wait(self.intervalo):
            self.minimo = min(self.minimo, memoria_disponible_gb())

    def parar(self):
        self._parar.set()
        self.join()
        self.minimo = min(self.minimo, memoria_disponible_gb())
        return self.minimo


def _rss_hijos_mb():
    """ru_maxrss de los hijos esperados (KB en Linux), en MB. Es una marca máxima de
    todo el proceso de pytest, no solo de esta ejecución."""
    return resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024


# --- Fixture de la ejecución de referencia -----------------------------------------

@dataclass
class Referencia:
    """Resultado de una ejecución completa del pipeline sobre la muestra."""
    base: Path
    rc: int
    salida: str
    logs: Path
    ejecuciones: Path
    id_ejecucion: str | None
    real_antes: dict = field(default_factory=dict)
    real_despues: dict = field(default_factory=dict)
    medidas: dict = field(default_factory=dict)

    def cola(self, lineas=LINEAS_COLA):
        """Cola de la salida del lanzador y del último log, para el mensaje de un fallo."""
        trozos = ["\n".join(self.salida.splitlines()[-lineas:])]
        logs = sorted(Path(self.logs).glob("*.log")) if Path(self.logs).is_dir() else []
        if logs:
            texto = logs[-1].read_text(encoding="utf-8", errors="replace")
            trozos.append(f"--- cola de {logs[-1].name}\n" + "\n".join(texto.splitlines()[-lineas:]))
        return "\n".join(trozos)


def versiones_delta(raices):
    """{ruta relativa a la base: versión Delta} de las tablas de las capas y de ejecuciones."""
    from deltalake import DeltaTable
    versiones = {}
    base = Path(cfg.BASE)
    for raiz in raices:
        raiz = Path(raiz)
        if (raiz / "_delta_log").is_dir():
            tablas = [raiz]
        elif raiz.is_dir():
            tablas = sorted(p for p in raiz.iterdir() if (p / "_delta_log").is_dir())
        else:
            tablas = []
        for t in tablas:
            versiones[t.relative_to(base).as_posix()] = DeltaTable(str(t), without_files=True).version()
    return versiones


def _raices_reales():
    return [cfg.RUTAS_BRONCE, cfg.RUTAS_PLATA, cfg.RUTAS_ORO, cfg.RUTAS_EJECUCIONES]


def fases_de_referencia(raiz_codigo, base):
    """Las fases del lanzador con los scripts de raiz_codigo, las rutas en la base
    temporal y sin lo que queda fuera de la referencia (`[[referencia.fuera]]`).
    Las fases que se quedan sin scripts (validacion y control) desaparecen."""
    fuera = {Path(f["script"]).relative_to(cfg.RAIZ_REPO) for f in cfg.REFERENCIA_FUERA}

    def en_temporal(ruta):
        return str(Path(base) / Path(ruta).relative_to(cfg.BASE))

    fases = []
    for f in cfg.LANZADOR_FASES:
        scripts = [Path(s).relative_to(cfg.RAIZ_REPO) for s in f["scripts"]]
        scripts = [str(Path(raiz_codigo) / s) for s in scripts if s not in fuera]
        if scripts:
            fases.append({**f, "scripts": scripts,
                          "entrada": [en_temporal(r) for r in f["entrada"]],
                          "salida": [en_temporal(r) for r in f["salida"]]})
    return fases


# Carpeta del diccionario sintético de equivalencias dentro de la muestra (1.1); la
# escribe tests/referencia/generar_muestra.py (DICCIONARIO_CARPETA).
DICCIONARIO_MUESTRA = "rxnorm"


def _sin_diccionario(carpeta, nombres):
    """Para copytree: deja fuera la carpeta del diccionario, solo en la raíz de la muestra."""
    return [DICCIONARIO_MUESTRA] if Path(carpeta) == Path(cfg.REFERENCIA_MUESTRA) and \
        DICCIONARIO_MUESTRA in nombres else []


def ejecutar_referencia(raiz_codigo, destino):
    """Lanza `lanzador.main(["todo"])` sobre la muestra, en `destino` como base, con el
    código de `raiz_codigo` (el repositorio o una copia) y el candado real.

    Falla, sin saltarse, si falta Java o memoria o si el candado está ocupado.
    """
    from src import lanzador

    destino = Path(destino)
    raiz_codigo = Path(raiz_codigo)
    with pytest.MonkeyPatch.context() as mp:
        # 1. Sin GIT_*: la fixture es de módulo y corre antes que la autouse de cada prueba.
        for nombre in [n for n in os.environ if n.startswith("GIT_")]:
            mp.delenv(nombre)

        # 2. Comprobaciones previas: aquí se falla, no se salta.
        if shutil.which("java") is None:
            pytest.fail("La prueba de referencia necesita Java (OpenJDK 17) y no está en el PATH.",
                        pytrace=False)
        antes_gb = memoria_disponible_gb()
        if antes_gb < cfg.REFERENCIA_MEMORIA_MIN_GB:
            pytest.fail(f"Memoria disponible insuficiente: {antes_gb:.1f} GB y la prueba de "
                        f"referencia pide al menos {cfg.REFERENCIA_MEMORIA_MIN_GB} GB. "
                        "Espera a que haya memoria y repite; no se fuerza.", pytrace=False)
        try:
            fd, quien = lanzador.coger_candado(cfg.LANZADOR_CANDADO)
        except lanzador.CandadoInseguro as e:
            pytest.fail(f"El candado no es seguro: {e}", pytrace=False)
        if fd is None:
            pytest.fail(f"El candado está ocupado ({quien}): hay otra ejecución en marcha. "
                        "Espera a que termine.", pytrace=False)
        os.close(fd)

        real_antes = versiones_delta(_raices_reales())

        # 3. La muestra, a la base temporal. El diccionario sintético de equivalencias (1.1)
        # no es de raw: se queda en la muestra y el pipeline lo lee de allí.
        raw = destino / Path(cfg.RUTAS_RAW).relative_to(cfg.BASE)
        shutil.copytree(cfg.REFERENCIA_MUESTRA, raw, ignore=_sin_diccionario)

        # 4. La base temporal y el diccionario de la muestra, para esta orden y para los
        # scripts que lanza el lanzador.
        mp.setenv("PHARMASIGNAL_BASE", str(destino))
        mp.setenv("PHARMASIGNAL_EQUIVALENCIAS", str(Path(cfg.REFERENCIA_MUESTRA) / DICCIONARIO_MUESTRA))

        # 5. Un proceso hijo, sin shell, confirma que la configuración cae en la temporal.
        hijo = subprocess.run(  # nosec B603
            [sys.executable, "-c", "from src import config; print(config.BASE)"],
            cwd=raiz_codigo, env=dict(os.environ), capture_output=True, text=True, timeout=120,
        )
        if hijo.returncode != 0 or Path(hijo.stdout.strip()).resolve() != destino.resolve():
            pytest.fail("config.BASE no apunta a la base temporal en un proceso hijo "
                        f"(código {hijo.returncode}): se para antes de escribir nada. "
                        f"{hijo.stderr.strip()[-300:]}", pytrace=False)

        # 6. Las fases.
        fases = fases_de_referencia(raiz_codigo, destino)

        # 7. La ejecución, con el candado real.
        logs = destino / Path(cfg.RUTAS_LOGS).relative_to(cfg.BASE)
        ejecuciones = destino / Path(cfg.RUTAS_EJECUCIONES).relative_to(cfg.BASE)
        salida = io.StringIO()
        sonda = SondaMemoria()
        rss_antes = _rss_hijos_mb()
        sonda.start()
        inicio = time.monotonic()
        try:
            with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(salida):
                rc = lanzador.main(
                    ["todo"], fases=fases, fuera=[], base=destino, raiz_repo=raiz_codigo,
                    raiz_scripts=raiz_codigo / "src", candado=cfg.LANZADOR_CANDADO,
                    espacio_min_gb=cfg.LANZADOR_ESPACIO_MIN_GB, logs=logs,
                    discos_extra=cfg.LANZADOR_DISCOS_EXTRA, ejecuciones=ejecuciones)
        finally:
            duracion = time.monotonic() - inicio
            minimo_gb = sonda.parar()
        rss_despues = _rss_hijos_mb()

    texto = salida.getvalue()
    (destino / "salida_lanzador.txt").write_text(texto, encoding="utf-8")
    m = re.search(r"^Ejecución (\d{8}-[0-9a-f]{8})", texto, re.MULTILINE)
    medidas = {
        "duración (s)": round(duracion, 1),
        "ru_maxrss de los hijos esperados, antes → después (MB)":
            f"{rss_antes:.0f} → {rss_despues:.0f}"
            + ("" if rss_despues > rss_antes else " (marca anterior no superada: no mide esta ejecución)"),
        "MemAvailable antes (GB)": round(antes_gb, 1),
        "MemAvailable mínimo (GB)": round(minimo_gb, 1),
        "caída de MemAvailable (GB)": round(antes_gb - minimo_gb, 1),
        "código de salida": rc,
    }
    (destino / "medidas.json").write_text(json.dumps(medidas, ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    return Referencia(base=destino, rc=rc, salida=texto, logs=logs, ejecuciones=ejecuciones,
                      id_ejecucion=m.group(1) if m else None,
                      real_antes=real_antes, real_despues=versiones_delta(_raices_reales()),
                      medidas=medidas)


@pytest.fixture(scope="session")
def huella_nueva(request):
    """Fichero donde escribir la huella de esta ejecución (--huella-nueva), o None."""
    ruta = request.config.getoption("--huella-nueva")
    return None if ruta is None else destino_huella_nueva(ruta)


@pytest.fixture(scope="module")
def raiz_codigo():
    """Código que ejecuta el lanzador: el repositorio. La prueba de mutaciones (paso 9)
    la sustituye en su módulo por una copia temporal."""
    return cfg.RAIZ_REPO


@pytest.fixture(scope="module")
def referencia(request, tmp_path_factory, raiz_codigo):
    """Una ejecución completa del pipeline sobre la muestra, compartida por el módulo."""
    ref = ejecutar_referencia(raiz_codigo, tmp_path_factory.mktemp("referencia"))
    MEDIDAS[request.module.__name__] = ref.medidas
    return ref


@pytest.fixture(scope="module")
def lanzar_referencia(request, tmp_path_factory):
    """Una ejecución completa de la referencia con el código de una carpeta cualquiera (la
    copia temporal de las mutaciones del paso 9) y su propia base temporal. Registra sus
    medidas bajo «<módulo>: <etiqueta>» para el resumen final."""
    def lanzar(etiqueta, raiz_codigo):
        ref = ejecutar_referencia(raiz_codigo, tmp_path_factory.mktemp(f"referencia_{etiqueta}"))
        MEDIDAS[f"{request.module.__name__}: {etiqueta}"] = ref.medidas
        return ref
    return lanzar
