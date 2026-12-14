"""Ensayo de scripts/git/integrar.sh (0.14 y 0.16) sobre repositorios de juguete con un origin local."""
import json
import os
import pathlib
import pty
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
INTEGRAR = RAIZ / "scripts" / "git" / "integrar.sh"
RAMA = "fase0/0.99-ensayo"

PRUEBAS = RAIZ / "scripts" / "git" / "pruebas.sh"
# Entorno virtual con el que corren estas pruebas: el repositorio de juguete lo enlaza como su .venv.
VENV = pathlib.Path(sys.prefix)

manual = pytest.mark.skipif(
    not (VENV / "bin" / "pre-commit").exists() or sys.prefix == sys.base_prefix,
    reason="hace falta un entorno virtual con pre-commit",
)

# Prueba del repositorio de juguete: falla si pytest no corre con el entorno del proyecto
# exportado, como pasaba cuando integrar.sh lanzaba pytest sin él (preparar_demo.sh no
# encontraba deltalake).
PRUEBA_ENTORNO = '''import os
import shutil
import subprocess


def test_entorno_del_proyecto():
    venv = os.environ["VIRTUAL_ENV"]
    assert shutil.which("python3") == os.path.join(venv, "bin", "python3")
    subprocess.run(["python3", "-c", "import deltalake"], check=True)
'''
# Hook de pre-commit del juguete: también tiene que ver el Python del entorno.
PRE_COMMIT = """repos:
  - repo: local
    hooks:
      - id: entorno
        name: entorno del proyecto
        entry: sh -c 'test "$(command -v python3)" = "$VIRTUAL_ENV/bin/python3"'
        language: system
        pass_filenames: false
"""


def sin_venv_en_path():
    """PATH sin el bin del entorno virtual: como una terminal sin activar."""
    return os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep)
                           if p and pathlib.Path(p).resolve() != (VENV / "bin").resolve())


@pytest.fixture
def entorno(tmp_path):
    base = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    return dict(
        base,
        PATH=sin_venv_en_path(),
        PRE_COMMIT_HOME=str(tmp_path / "cache-pre-commit"),
        GIT_AUTHOR_NAME="prueba", GIT_AUTHOR_EMAIL="prueba@example.invalid",
        GIT_COMMITTER_NAME="prueba", GIT_COMMITTER_EMAIL="prueba@example.invalid",
        GIT_CONFIG_GLOBAL=os.devnull,
    )


def git(cwd, entorno, *argumentos):
    return subprocess.run(["git", *argumentos], cwd=cwd, env=entorno, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, entorno):
    """Clon de un origin desnudo, con main subido y una rama de tarea con un commit."""
    origen = tmp_path / "origen.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origen)], check=True, env=entorno)
    raiz = tmp_path / "repo"
    subprocess.run(["git", "clone", "-q", str(origen), str(raiz)], check=True, env=entorno, capture_output=True)
    git(raiz, entorno, "switch", "-q", "-c", "main")
    (raiz / "tests").mkdir()
    (raiz / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    (raiz / "tests" / "test_entorno.py").write_text(PRUEBA_ENTORNO, encoding="utf-8")
    (raiz / "scripts" / "git").mkdir(parents=True)
    shutil.copy2(PRUEBAS, raiz / "scripts" / "git" / "pruebas.sh")
    (raiz / ".venv").symlink_to(VENV, target_is_directory=True)
    (raiz / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n.venv\n", encoding="utf-8")
    (raiz / ".pre-commit-config.yaml").write_text(PRE_COMMIT, encoding="utf-8")
    git(raiz, entorno, "add", "-A")
    git(raiz, entorno, "commit", "-q", "-m", "inicio")
    git(raiz, entorno, "push", "-q", "origin", "main")
    git(raiz, entorno, "switch", "-q", "-c", RAMA)
    (raiz / "nuevo.txt").write_text("hola\n", encoding="utf-8")
    git(raiz, entorno, "add", "nuevo.txt")
    git(raiz, entorno, "commit", "-q", "-m", "[0.99] Paso 1")
    return raiz


def integrar(repo, entorno, *argumentos, respuesta="s\n", terminal=True):
    """Lanza el modo manual. Con terminal=True la entrada es un pty, como en una terminal real."""
    if not terminal:
        return subprocess.run(["bash", str(INTEGRAR), *argumentos], cwd=repo, env=entorno,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True)
    maestro, esclavo = pty.openpty()
    try:
        proceso = subprocess.Popen(["bash", str(INTEGRAR), *argumentos], cwd=repo, env=entorno,
                                   stdin=esclavo, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        os.write(maestro, respuesta.encode())
        salida, error = proceso.communicate(timeout=300)
    finally:
        os.close(maestro)
        os.close(esclavo)
    return subprocess.CompletedProcess(proceso.args, proceso.returncode, salida, error)


@manual
def test_integra_y_sube(repo, entorno):
    resultado = integrar(repo, entorno, RAMA)
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
    assert "coinciden" in resultado.stdout
    assert git(repo, entorno, "log", "-1", "--format=%s", "main") == f"[0.99] Fusión de {RAMA} en main"
    assert git(repo, entorno, "rev-parse", "main") == git(repo, entorno, "ls-remote", "origin", "refs/heads/main").split()[0]


@manual
def test_si_se_responde_no_main_no_cambia(repo, entorno):
    antes = git(repo, entorno, "rev-parse", "main")
    resultado = integrar(repo, entorno, RAMA, respuesta="n\n")
    assert resultado.returncode == 1 and "cancelado" in resultado.stderr
    assert git(repo, entorno, "rev-parse", "main") == antes
    assert git(repo, entorno, "branch", "--show-current") == RAMA


@manual
def test_main_por_detras_de_origin(repo, entorno, tmp_path):
    otro = tmp_path / "otro"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "origen.git"), str(otro)], check=True, env=entorno,
                   capture_output=True)
    git(otro, entorno, "commit", "-q", "--allow-empty", "-m", "otro")
    git(otro, entorno, "push", "-q", "origin", "main")
    resultado = integrar(repo, entorno, RAMA)
    assert resultado.returncode == 1 and "origin/main" in resultado.stderr


@manual
def test_sin_terminal_no_sigue(repo, entorno):
    resultado = integrar(repo, entorno, RAMA, terminal=False)
    assert resultado.returncode == 1 and "terminal" in resultado.stderr


@manual
@pytest.mark.parametrize("rama", ["", "main", "experimento", "fase0/sin-id"])
def test_rama_sin_formato(repo, entorno, rama):
    resultado = integrar(repo, entorno, *([rama] if rama else []))
    assert resultado.returncode == 1


@manual
def test_arbol_sucio(repo, entorno):
    (repo / "suelto.txt").write_text("x\n", encoding="utf-8")
    resultado = integrar(repo, entorno, RAMA)
    assert resultado.returncode == 1 and "limpio" in resultado.stderr


@manual
def test_pruebas_en_rojo_paran(repo, entorno):
    (repo / "tests" / "test_mal.py").write_text("def test_mal():\n    assert False\n", encoding="utf-8")
    git(repo, entorno, "add", "-A")
    git(repo, entorno, "commit", "-q", "-m", "[0.99] Rompe")
    antes = git(repo, entorno, "rev-parse", "main")
    resultado = integrar(repo, entorno, RAMA)
    assert resultado.returncode == 1 and "pruebas" in resultado.stderr
    assert git(repo, entorno, "rev-parse", "main") == antes
    assert git(repo, entorno, "branch", "--show-current") == RAMA


@manual
def test_usa_el_entorno_del_proyecto_sin_activarlo(repo, entorno):
    """Sin VIRTUAL_ENV ni el entorno en el PATH, pruebas y pre-commit corren con el .venv del proyecto."""
    assert "VIRTUAL_ENV" not in entorno
    resultado = integrar(repo, entorno, RAMA)
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
    assert "entorno del proyecto" in resultado.stdout and "Passed" in resultado.stdout


@manual
def test_sin_entorno_virtual_no_sigue(repo, entorno):
    (repo / ".venv").unlink()
    antes = git(repo, entorno, "rev-parse", "main")
    resultado = integrar(repo, entorno, RAMA)
    assert resultado.returncode == 1 and "entorno virtual" in resultado.stderr
    assert git(repo, entorno, "rev-parse", "main") == antes


# ---------------------------------------------------------------------------------------------
# Modo --auto (0.16): repos de juguete, copia instalada en un HOME temporal y una API de CI falsa
# ---------------------------------------------------------------------------------------------
CONFIG_BASE = """[proyecto]
nombre = "juguete"

[autonomia]
ci_espera_min = 0.5
ficheros_protegidos = [".claude/", "scripts/git/", "scripts/autonomo.sh", ".pre-commit-config.yaml", ".github/", "requirements", "CLAUDE.md"]
rutas_nivel_a = ["src/analisis/", "src/curacion/", "docs/criterio.md"]
secciones_nivel_a = ["senal"]

[senal]
prr_min = 2.0
"""
# Desde 0.16-codigos el Cierre lleva la marca estructurada del nivel; sin ella la tarea cuenta como de nivel A.
CIERRE = "# Bitácora\n\n## Cierre de la tarea 0.99\n\n- Nivel: C\n\nHecho.\n"
DICTAMEN = "# Dictamen final · 0.99 Ensayo\n\n## 1. Veredicto: **favorable**\n"


def cierre_a(medicion="ejecución 20261212-0a1b2c3d", dictamen="docs/ciencia/2026-12-12_0.99-dictamen-final.md",
             nivel="A"):
    """Cierre de nivel A con las marcas estructuradas (cada una se puede quitar pasando None)."""
    lineas = ["# Bitácora", "", "## Cierre de la tarea 0.99", ""]
    if nivel:
        lineas.append(f"- Nivel: {nivel}")
    if medicion is not None:
        lineas.append(f"- Medición sobre datos reales: {medicion}")
    if dictamen is not None:
        lineas.append(f"- Dictamen final del científico: {dictamen}")
    return "\n".join(lineas + ["", "Hecho.", "", "## Para contar", "- Nivel: C", ""])
VERDE = {"workflow_runs": [{"status": "completed", "conclusion": "success"}]}
ROJO = {"workflow_runs": [{"status": "completed", "conclusion": "failure"}]}
SIN_RUNS = {"workflow_runs": []}
# Se construyen por trozos para que el propio fichero de pruebas no dispare gitleaks.
SECRETO = "ghp_" + "aB3dE5gH7jK9mN1pQ3sT5vW7yZ9bC2eF4hJ6"
RUTA_PERSONAL = "ruta = /ho" + "me/alguien/datos"


class ApiFalsa:
    """Servidor HTTP en 127.0.0.1 que responde a /actions/runs con el cuerpo que se le ponga."""

    def __init__(self):
        self.cuerpo = SIN_RUNS
        self.estados = []  # códigos HTTP que se sirven primero (403, 429...); luego 200
        self.siempre = None  # si se fija, todas las respuestas llevan este código
        api = self

        class Manejador(BaseHTTPRequestHandler):
            def do_GET(self):
                datos = json.dumps(api.cuerpo).encode()
                estado = api.siempre or (api.estados.pop(0) if api.estados else 200)
                self.send_response(estado)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

            def log_message(self, *args):
                pass

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        self.url = f"http://127.0.0.1:{self.servidor.server_address[1]}"
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()

    def cerrar(self):
        self.servidor.shutdown()
        self.servidor.server_close()


def localizar_gitleaks():
    """El gitleaks real, o None si no está instalado (el runner del CI no lo trae)."""
    for candidato in (shutil.which("gitleaks"), pathlib.Path.home() / ".local" / "bin" / "gitleaks"):
        if candidato and pathlib.Path(candidato).is_file():
            return pathlib.Path(candidato)
    return None


# Sustituto de gitleaks para cuando no está instalado: no detecta nada y sale con 0.
# Solo sirve a las pruebas que ejercitan la lógica de integrar.sh (protegidos,
# términos, rutas, CI, reversión…); la que comprueba que un secreto se detecta
# exige el gitleaks real y se salta, con su motivo, si falta.
GITLEAKS_SUSTITUTO = "#!/bin/sh\nexit 0\n"
MOTIVO_SIN_GITLEAKS = ("gitleaks no está instalado: la detección real de secretos no se puede "
                       "comprobar aquí (el resto del modo --auto sí, con un sustituto)")


@pytest.fixture
def api():
    servidor = ApiFalsa()
    yield servidor
    servidor.cerrar()


class Auto:
    """Escenario completo del modo --auto."""

    def __init__(self, tmp_path, api):
        self.tmp = tmp_path
        self.api = api
        base = {"GIT_CONFIG_GLOBAL": os.devnull, "PATH": "/usr/bin:/bin",
                "GIT_AUTHOR_NAME": "autonomo", "GIT_AUTHOR_EMAIL": "autonomo@example.invalid",
                "GIT_COMMITTER_NAME": "autonomo", "GIT_COMMITTER_EMAIL": "autonomo@example.invalid"}
        self.base = base
        self.origen = tmp_path / "origen.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origen)], check=True, env=base)
        self.repo = self.clonar("repo")
        git(self.repo, base, "switch", "-q", "-c", "main")
        self.escribir(self.repo, {"config.toml": CONFIG_BASE, "README.md": "base\n"})
        git(self.repo, base, "add", "-A")
        git(self.repo, base, "commit", "-q", "-m", "inicio")
        git(self.repo, base, "push", "-q", "origin", "main")
        self.antes = git(self.repo, base, "rev-parse", "main")
        self.desde = self.clonar("desde")
        git(self.desde, base, "switch", "-q", "-c", RAMA)
        self.trabajo({"nuevo.txt": "hola\n", "docs/bitacora/2026-12-08_0.99-ensayo.md": CIERRE})

        # Copia instalada, con su HOME
        self.home = tmp_path / "home"
        self.inst = self.home / ".local" / "lib" / "pharmasignal"
        (self.inst / "scripts" / "git").mkdir(parents=True)
        (self.inst / "bin").mkdir()
        self.instalado = self.inst / "scripts" / "git" / "integrar.sh"
        shutil.copy2(INTEGRAR, self.instalado)
        shutil.copy2(RAIZ / "scripts" / "git" / "terminos_prohibidos.sh", self.inst / "scripts" / "git")
        real = localizar_gitleaks()
        self.gitleaks_real = real is not None
        if real:
            shutil.copy2(real, self.inst / "bin" / "gitleaks")
        else:
            sustituto = self.inst / "bin" / "gitleaks"
            sustituto.write_text(GITLEAKS_SUSTITUTO, encoding="utf-8")
            sustituto.chmod(0o755)
        (self.inst / "config.toml").write_text(CONFIG_BASE, encoding="utf-8")
        (self.inst / "gitconfig").write_text(
            "[user]\n\tname = autonomo\n\temail = autonomo@example.invalid\n[credential]\n\thelper =\n",
            encoding="utf-8")
        self.privado = tmp_path / "privado"
        self.privado.mkdir()
        (self.privado / "terminos_prohibidos.txt").write_text("TERMINOINVENTADO\n", encoding="utf-8")

    def clonar(self, nombre):
        destino = self.tmp / nombre
        subprocess.run(["git", "clone", "-q", str(self.origen), str(destino)], check=True, env=self.base,
                       capture_output=True)
        return destino

    @staticmethod
    def escribir(raiz, ficheros):
        for ruta, contenido in ficheros.items():
            destino = raiz / ruta
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(contenido, encoding="utf-8")

    def trabajo(self, ficheros, mensaje="[0.99] Paso", entorno=None):
        self.escribir(self.desde, ficheros)
        git(self.desde, self.base, "add", "-A")
        git(self.desde, entorno or self.base, "commit", "-q", "-m", mensaje)

    def lanzar(self, *argumentos, script=None, **extra):
        entorno = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "TMPDIR": str(self.tmp),
                   "PHARMASIGNAL_PRIVADO": str(self.privado), "INTEGRAR_API_CI": self.api.url,
                   "INTEGRAR_SONDEO_S": "1", **extra}
        entorno = {k: v for k, v in entorno.items() if v is not None}
        argumentos = argumentos or ("--auto", RAMA, "--desde", str(self.desde))
        resultado = subprocess.run(["bash", str(script or self.instalado), *argumentos], cwd=self.repo,
                                   env=entorno, capture_output=True, text=True, timeout=120)
        ultima = resultado.stdout.strip().splitlines()[-1] if resultado.stdout.strip() else "{}"
        return resultado, json.loads(ultima)

    def main_origen(self):
        return git(self.origen, self.base, "rev-parse", "main")


@pytest.fixture
def auto(tmp_path, api):
    return Auto(tmp_path, api)


def test_auto_verde_integra(auto):
    auto.api.cuerpo = VERDE
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
    assert salida["resultado"] == "integrada" and salida["codigo"] == 0 and salida["id"] == "0.99"
    assert salida["rama"] == RAMA and salida["sha"] == auto.main_origen()
    assert git(auto.origen, auto.base, "log", "-1", "--format=%s", "main") == \
        f"[0.99] Fusión de {RAMA} en main (integrar.sh --auto)"
    assert git(auto.origen, auto.base, "show", "main:nuevo.txt") == "hola"
    assert "/home/" not in resultado.stdout


def test_auto_release_existente_integra(auto):
    auto.api.cuerpo = VERDE
    auto.trabajo({"docker/Dockerfile": "ARG URL_DATOS=https://github.com/o/r/releases/download/datos-demo-v9/x.tar.gz\n"})
    git(auto.origen, auto.base, "tag", "datos-demo-v9", "main")
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
    assert salida["resultado"] == "integrada"


@pytest.mark.parametrize("ficheros", [
    {"scripts/git/otro.sh": "echo\n"},
    {".claude/settings.json": "{}\n"},
    {"requirements-nuevo.txt": "x==1\n"},
], ids=["scripts-git", "claude", "requirements"])
def test_auto_toca_protegidos(auto, ficheros):
    auto.trabajo(ficheros)
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and salida["resultado"] == "puerta"
    assert auto.main_origen() == auto.antes


def test_auto_symlink(auto):
    os.symlink("nuevo.txt", auto.desde / "enlace")
    auto.trabajo({})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "simbólico" in salida["motivo"]
    assert auto.main_origen() == auto.antes


def test_auto_cambia_autonomia(auto):
    auto.trabajo({"config.toml": CONFIG_BASE.replace("ci_espera_min = 0.5", "ci_espera_min = 1")})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "autonomia" in salida["motivo"]
    assert auto.main_origen() == auto.antes


def test_auto_cambio_de_otra_seccion_no_es_puerta(auto):
    auto.api.cuerpo = VERDE
    auto.trabajo({"config.toml": CONFIG_BASE.replace('nombre = "juguete"', 'nombre = "otro"')})
    resultado, _ = auto.lanzar()
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr


def test_auto_secreto(auto):
    if not auto.gitleaks_real:
        pytest.skip(MOTIVO_SIN_GITLEAKS)
    auto.trabajo({"notas.txt": f"token = {SECRETO}\n"})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "gitleaks" in salida["motivo"]
    assert SECRETO not in resultado.stdout + resultado.stderr
    assert auto.main_origen() == auto.antes


def test_auto_sin_gitleaks(auto):
    (auto.inst / "bin" / "gitleaks").unlink()
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "gitleaks" in salida["motivo"]


def test_auto_ruta_personal(auto):
    auto.trabajo({"notas.txt": RUTA_PERSONAL + "\n"})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "rutas" in salida["motivo"]
    assert "alguien" not in resultado.stdout + resultado.stderr
    assert auto.main_origen() == auto.antes


def test_auto_termino_prohibido(auto):
    auto.trabajo({"notas.txt": "aquí va TERMINOINVENTADO\n"})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "términos" in salida["motivo"]
    assert "TERMINOINVENTADO" not in resultado.stdout + resultado.stderr


def test_auto_termino_solo_en_commit_intermedio(auto):
    auto.trabajo({"notas.txt": "aquí va TERMINOINVENTADO\n"})
    auto.trabajo({"notas.txt": "limpio\n"})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "historial" in salida["motivo"], resultado.stdout + resultado.stderr
    assert "TERMINOINVENTADO" not in resultado.stdout + resultado.stderr
    assert auto.main_origen() == auto.antes


def test_auto_termino_en_mensaje_de_commit(auto):
    auto.trabajo({"otro.txt": "limpio\n"}, mensaje="[0.99] menciona TERMINOINVENTADO")
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "historial" in salida["motivo"]
    assert "TERMINOINVENTADO" not in resultado.stdout + resultado.stderr
    assert auto.main_origen() == auto.antes


def test_auto_ruta_personal_en_commit_intermedio(auto):
    auto.trabajo({"notas.txt": RUTA_PERSONAL + "\n"})
    auto.trabajo({"notas.txt": "limpio\n"})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "historial" in salida["motivo"]
    assert "alguien" not in resultado.stdout + resultado.stderr
    assert auto.main_origen() == auto.antes


def test_auto_autor_con_otro_correo(auto):
    otro = dict(auto.base, GIT_AUTHOR_EMAIL="otra@example.invalid")
    auto.trabajo({"otro.txt": "x\n"}, entorno=otro)
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "otro correo" in salida["motivo"]
    assert "otra@example" not in resultado.stdout + resultado.stderr
    assert auto.main_origen() == auto.antes


def test_auto_api_403_no_cuenta_como_rojo(auto):
    auto.api.cuerpo = ROJO
    auto.api.siempre = 403
    (auto.inst / "config.toml").write_text(CONFIG_BASE.replace("ci_espera_min = 0.5", "ci_espera_min = 0.03"),
                                           encoding="utf-8")
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 4, resultado.stdout + resultado.stderr
    assert salida["motivo"].startswith("CI sin dato (límite de la API)") and "CI rojo" not in salida["motivo"]
    assert "403" in salida["aviso"]


def test_auto_api_403_y_luego_verde_integra(auto):
    auto.api.cuerpo = VERDE
    auto.api.estados = [403, 429]
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 0 and salida["resultado"] == "integrada", resultado.stdout + resultado.stderr
    assert "límite" in salida["aviso"]


def test_auto_release_ausente(auto):
    auto.trabajo({"docker/Dockerfile": "ARG URL_DATOS=https://github.com/o/r/releases/download/datos-demo-v9/x.tar.gz\n"})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "release" in salida["motivo"]
    assert auto.main_origen() == auto.antes


def test_auto_sin_cierre(auto):
    git(auto.desde, auto.base, "rm", "-q", "docs/bitacora/2026-12-08_0.99-ensayo.md")
    git(auto.desde, auto.base, "commit", "-q", "-m", "quita")
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 1 and "Cierre" in salida["motivo"]


def test_auto_sin_commits_nuevos(auto):
    git(auto.desde, auto.base, "switch", "-q", "-c", "fase0/0.98-vacia", "main")
    resultado, _ = auto.lanzar("--auto", "fase0/0.98-vacia", "--desde", str(auto.desde))
    assert resultado.returncode == 1


def test_auto_rama_sin_origin_main_no_se_integra(auto):
    """0.16-codigos, punto 7: la rama salió de un main que origin/main ya ha dejado atrás."""
    auto.trabajo({"nuevo.txt": "hola"})
    otro = auto.clonar("otro")
    auto.escribir(otro, {"de_main.txt": "main avanza\n"})
    git(otro, auto.base, "add", "de_main.txt")
    git(otro, auto.base, "commit", "-q", "-m", "main avanza")
    git(otro, auto.base, "push", "-q", "origin", "main")
    antes = auto.main_origen()
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 1 and salida["resultado"] == "precondicion"
    assert "origin/main" in salida["motivo"] and auto.main_origen() == antes


@pytest.mark.parametrize("rama", ["experimento", "main", "fase0/sin-id"])
def test_auto_rama_mal_formada(auto, rama):
    resultado, salida = auto.lanzar("--auto", rama, "--desde", str(auto.desde))
    assert resultado.returncode == 1 and salida["resultado"] == "precondicion"


def test_auto_fuera_de_la_copia_instalada(auto):
    resultado, salida = auto.lanzar(script=INTEGRAR)
    assert resultado.returncode == 1 and "copia instalada" in salida["motivo"]
    assert auto.main_origen() == auto.antes


def test_auto_api_ci_con_origin_no_local(auto):
    git(auto.repo, auto.base, "remote", "set-url", "origin", "https://github.com/ejemplo/ejemplo.git")
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 1 and "INTEGRAR_API_CI" in salida["motivo"]


def test_auto_origin_no_admitido(auto):
    git(auto.repo, auto.base, "remote", "set-url", "origin", "ssh://git@example.invalid/x/y.git")
    resultado, _ = auto.lanzar(INTEGRAR_API_CI=None)
    assert resultado.returncode == 1


def test_auto_ci_rojo_revierte(auto):
    auto.api.cuerpo = ROJO
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 4 and salida["resultado"] == "revertida", resultado.stdout + resultado.stderr
    fusion = salida["sha"]
    nuevo = auto.main_origen()
    assert nuevo != auto.antes
    # main = fusión + revert, con el árbol de antes y el main anterior en su historia
    assert git(auto.origen, auto.base, "diff", auto.antes, nuevo) == ""
    subprocess.run(["git", "merge-base", "--is-ancestor", auto.antes, nuevo], cwd=auto.origen, env=auto.base, check=True)
    assert git(auto.origen, auto.base, "log", "-1", "--format=%s", nuevo).startswith("Revert")
    assert git(auto.origen, auto.base, "rev-list", "--count", f"{auto.antes}..{nuevo}") == "3"
    # el trabajo se recupera en <rama>-r1 del clon --desde
    rama_r1 = f"{RAMA}-r1"
    assert git(auto.desde, auto.base, "show", f"{rama_r1}:nuevo.txt") == "hola"
    assert git(auto.desde, auto.base, "rev-parse", f"{rama_r1}~1") == fusion
    assert not subprocess.run(["git", "tag", "-l"], cwd=auto.origen, env=auto.base, capture_output=True,
                              text=True).stdout.strip()


def test_auto_segunda_recuperacion_usa_r2(auto):
    auto.api.cuerpo = ROJO
    git(auto.desde, auto.base, "branch", f"{RAMA}-r1", RAMA)
    resultado, _ = auto.lanzar()
    assert resultado.returncode == 4, resultado.stdout + resultado.stderr
    assert git(auto.desde, auto.base, "show", f"{RAMA}-r2:nuevo.txt") == "hola"


def test_auto_tiempo_agotado_revierte(auto, tmp_path):
    auto.api.cuerpo = SIN_RUNS
    (auto.inst / "config.toml").write_text(CONFIG_BASE.replace("ci_espera_min = 0.5", "ci_espera_min = 0.03"),
                                           encoding="utf-8")
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 4 and "a tiempo" in salida["motivo"], resultado.stdout + resultado.stderr
    assert git(auto.origen, auto.base, "diff", auto.antes, auto.main_origen()) == ""
    assert git(auto.desde, auto.base, "show", f"{RAMA}-r1:nuevo.txt") == "hola"



# ---------------------------------------------------------------------------------------------
# 0.16-codigos: un código por caso y puerta de nivel A
# ---------------------------------------------------------------------------------------------
def gancho(origen, nombre, cuerpo):
    ruta = origen / "hooks" / nombre
    ruta.write_text("#!/bin/sh\n" + cuerpo, encoding="utf-8")
    ruta.chmod(0o755)


def test_auto_push_fallido_es_6_y_main_intacto(auto):
    """Incidente del 12/12: el push a main falló y salió con 1, que autonomo.py leyó como «CI rojo y revert
    fallido». Ahora es un código propio y dice que main sigue intacto."""
    auto.api.cuerpo = VERDE
    gancho(auto.origen, "pre-receive", "echo 'rechazado por la prueba' >&2\nexit 1\n")
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 6, resultado.stdout + resultado.stderr
    assert salida["resultado"] == "push_fallido" and salida["codigo"] == 6
    assert "main intacto" in salida["motivo"]
    assert "rechazado por la prueba" in resultado.stderr
    assert auto.main_origen() == auto.antes


def test_auto_main_distinto_tras_el_push_es_7(auto):
    auto.api.cuerpo = VERDE
    gancho(auto.origen, "post-receive", f"git update-ref refs/heads/main {auto.antes}\n")
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 7, resultado.stdout + resultado.stderr
    assert salida["resultado"] == "inesperado" and "no coincide" in salida["motivo"]


def test_auto_error_no_previsto_es_7_con_json(auto):
    """Un fallo que el script no esperaba (aquí, mktemp sin carpeta temporal) ya no sale con el código de la
    orden que falló (1, como una comprobación previa), sino con 7 y su línea JSON."""
    resultado, salida = auto.lanzar(TMPDIR=str(auto.tmp / "no-existe"))
    assert resultado.returncode == 7, resultado.stdout + resultado.stderr
    assert salida["resultado"] == "inesperado" and "línea" in salida["motivo"]
    assert "desconocida" not in salida["motivo"]  # el trap ERR da la línea real
    assert auto.main_origen() == auto.antes


def test_auto_codigos_documentados():
    cabecera = INTEGRAR.read_text(encoding="utf-8").split("set -euo pipefail")[0]
    for texto in ("0 integrada", "1 comprobación previa", "3 puerta", "4 CI rojo", "5 CI rojo",
                  "6 push", "7 error inesperado"):
        assert texto in cabecera


@pytest.mark.parametrize("ficheros, palabra", [
    ({"src/curacion/curar.py": "x = 1\n"}, "src/curacion/curar.py"),
    ({"docs/criterio.md": "PRR\n"}, "docs/criterio.md"),
    ({"config.toml": CONFIG_BASE.replace("prr_min = 2.0", "prr_min = 3.0")}, "[senal]"),
], ids=["ruta", "criterio", "seccion"])
def test_auto_nivel_a_por_lo_que_toca(auto, ficheros, palabra):
    """El Cierre dice «Nivel: C», pero la rama toca el método: cuenta como A y le falta la medición."""
    auto.api.cuerpo = VERDE
    auto.trabajo(ficheros)
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3, resultado.stdout + resultado.stderr
    assert "nivel A" in salida["motivo"] and palabra in salida["motivo"]
    assert auto.main_origen() == auto.antes


def test_auto_sin_marca_de_nivel_cuenta_como_a(auto):
    auto.api.cuerpo = VERDE
    auto.trabajo({"docs/bitacora/2026-12-08_0.99-ensayo.md": "# B\n\n## Cierre de la tarea 0.99\n\nHecho.\n"})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "sin marca de nivel" in salida["motivo"]
    assert auto.main_origen() == auto.antes


@pytest.mark.parametrize("cambios, palabra", [
    ({"medicion": None}, "medición"),
    ({"medicion": "sin medir"}, "medición"),
    ({"medicion": "pendiente; la lanza Santos"}, "medición"),
    ({"dictamen": None}, "dictamen"),
    ({"dictamen": "docs/ciencia/no-existe.md"}, "dictamen"),
    ({"dictamen": "docs/bitacora/2026-12-08_0.99-ensayo.md"}, "dictamen"),
], ids=["sin-medicion", "sin-medir", "pendiente", "sin-dictamen", "dictamen-ausente", "fuera-de-ciencia"])
def test_auto_nivel_a_incompleto_es_puerta(auto, cambios, palabra):
    auto.api.cuerpo = VERDE
    auto.trabajo({"docs/bitacora/2026-12-08_0.99-ensayo.md": cierre_a(**cambios),
                  "docs/ciencia/2026-12-12_0.99-dictamen-final.md": DICTAMEN})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3, resultado.stdout + resultado.stderr
    assert "nivel A" in salida["motivo"] and palabra in salida["motivo"]
    assert auto.main_origen() == auto.antes


@pytest.mark.parametrize("dictamen", [
    "# Dictamen final · 0.99 Ensayo\n\n## 1. Veredicto: **desfavorable**\n",
    "# Dictamen previo · 0.99 Ensayo\n\n## 1. Veredicto: **favorable**\n",
    "# Dictamen final · 0.98 Otra\n\n## 1. Veredicto: **favorable**\n",
    "# Dictamen final · 0.99 Ensayo\n\nSin veredicto.\n",
], ids=["desfavorable", "previo", "otra-tarea", "sin-veredicto"])
def test_auto_nivel_a_con_dictamen_que_no_vale(auto, dictamen):
    auto.api.cuerpo = VERDE
    auto.trabajo({"docs/bitacora/2026-12-08_0.99-ensayo.md": cierre_a(),
                  "docs/ciencia/2026-12-12_0.99-dictamen-final.md": dictamen})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "dictamen" in salida["motivo"], resultado.stdout + resultado.stderr
    assert auto.main_origen() == auto.antes


def test_auto_nivel_a_completo_integra(auto):
    auto.api.cuerpo = VERDE
    auto.trabajo({"docs/bitacora/2026-12-08_0.99-ensayo.md": cierre_a(),
                  "docs/ciencia/2026-12-12_0.99-dictamen-final.md": DICTAMEN,
                  "src/curacion/curar.py": "x = 1\n"})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
    assert salida["resultado"] == "integrada"


def test_auto_sin_listas_de_nivel_a_en_la_copia_es_puerta(auto):
    """Copia instalada antigua, sin rutas_nivel_a: no se puede decidir el nivel y no se integra."""
    auto.api.cuerpo = VERDE
    (auto.inst / "config.toml").write_text(CONFIG_BASE.replace('rutas_nivel_a = ["src/analisis/", "src/curacion/", '
                                                               '"docs/criterio.md"]\n', ""), encoding="utf-8")
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "rutas_nivel_a" in salida["motivo"], resultado.stdout + resultado.stderr

@manual
def test_manual_con_pty_sigue_funcionando(repo, entorno):
    resultado = integrar(repo, entorno, RAMA)
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr


def test_manual_ya_no_acepta_variable_de_terminal():
    assert "INTEGRAR_SIN_TERMINAL" not in INTEGRAR.read_text(encoding="utf-8")


# Revisión de seguridad de la 0.16-codigos: tres huecos de la puerta de nivel A
def test_auto_dictamen_que_ya_estaba_en_main_no_vale(auto):
    auto.api.cuerpo = VERDE
    auto.escribir(auto.repo, {"docs/ciencia/2026-12-12_0.99-dictamen-final.md": DICTAMEN})
    git(auto.repo, auto.base, "add", "-A")
    git(auto.repo, auto.base, "commit", "-q", "-m", "dictamen de una ronda anterior")
    git(auto.repo, auto.base, "push", "-q", "origin", "main")
    auto.antes = auto.main_origen()
    # La rama trae main (desde la 0.16-codigos, una rama que no contiene origin/main no llega a esta comprobación).
    git(auto.desde, auto.base, "fetch", "-q", "origin")
    git(auto.desde, auto.base, "merge", "-q", "--no-edit", "origin/main")
    auto.trabajo({"docs/bitacora/2026-12-08_0.99-ensayo.md": cierre_a()})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "no lo añade ni lo cambia" in salida["motivo"], \
        resultado.stdout + resultado.stderr
    assert auto.main_origen() == auto.antes


@pytest.mark.parametrize("nivel", ["Crítica", "Ce", "a-b"])
def test_auto_marca_de_nivel_no_exacta_cuenta_como_a(auto, nivel):
    auto.api.cuerpo = VERDE
    auto.trabajo({"docs/bitacora/2026-12-08_0.99-ensayo.md":
                  f"# B\n\n## Cierre de la tarea 0.99\n\n- Nivel: {nivel}\n\nHecho.\n"})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "nivel A" in salida["motivo"], resultado.stdout + resultado.stderr


@pytest.mark.parametrize("veredicto", ["con veto", "pendiente", "rechazado", "no favorable"])
def test_auto_veredicto_en_lista_blanca(auto, veredicto):
    auto.api.cuerpo = VERDE
    auto.trabajo({"docs/bitacora/2026-12-08_0.99-ensayo.md": cierre_a(),
                  "docs/ciencia/2026-12-12_0.99-dictamen-final.md":
                      f"# Dictamen final · 0.99 Ensayo\n\n## 1. Veredicto: **{veredicto}**\n"})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "veredicto" in salida["motivo"], resultado.stdout + resultado.stderr


def test_auto_favorable_con_condiciones_vale(auto):
    auto.api.cuerpo = VERDE
    auto.trabajo({"docs/bitacora/2026-12-08_0.99-ensayo.md": cierre_a(),
                  "docs/ciencia/2026-12-12_0.99-dictamen-final.md":
                      "# Dictamen final · 0.99 Ensayo\n\n## 1. Veredicto: **favorable con condiciones**\n"})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr


# Segunda revisión de seguridad de la 0.16-codigos
@pytest.mark.parametrize("dictamen", [
    "# Dictamen final · 0.99 Ensayo\n\n## 1. Veredicto: no es favorable\n",
    "# Dictamen final · 0.99 Ensayo\n\n## 1. Veredicto: poco favorable\n",
    "# Dictamen final · 0.99 Ensayo\n\n## 1. Veredicto: **favorable**\n\n- Veredicto: veto en método\n",
], ids=["no-es", "poco", "veto-en-otra-linea"])
def test_auto_veredicto_anclado(auto, dictamen):
    auto.api.cuerpo = VERDE
    auto.trabajo({"docs/bitacora/2026-12-08_0.99-ensayo.md": cierre_a(),
                  "docs/ciencia/2026-12-12_0.99-dictamen-final.md": dictamen})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "veredicto" in salida["motivo"], resultado.stdout + resultado.stderr


def test_auto_un_cierre_c_no_tapa_otro_a(auto):
    auto.api.cuerpo = VERDE
    auto.trabajo({"docs/bitacora/2026-12-07_0.99-a.md": "# B\n\n## Cierre de la tarea 0.99\n\n- Nivel: C\n",
                  "docs/bitacora/2026-12-09_0.99-b.md": "# B\n\n## Cierre de la tarea 0.99\n\n- Nivel: A\n"})
    resultado, salida = auto.lanzar()
    assert resultado.returncode == 3 and "nivel A" in salida["motivo"], resultado.stdout + resultado.stderr
    assert auto.main_origen() == auto.antes


def test_auto_sigterm_sale_con_143_y_no_con_7(auto):
    """Una señal durante la espera del CI no es un «error inesperado»: sale con 143 y su JSON."""
    import signal
    import time
    auto.api.cuerpo = SIN_RUNS  # el CI no responde: el integrador se queda sondeando
    entorno = {"HOME": str(auto.home), "PATH": "/usr/bin:/bin", "TMPDIR": str(auto.tmp),
               "PHARMASIGNAL_PRIVADO": str(auto.privado), "INTEGRAR_API_CI": auto.api.url,
               "INTEGRAR_SONDEO_S": "1"}
    proceso = subprocess.Popen(["bash", str(auto.instalado), "--auto", RAMA, "--desde", str(auto.desde)],
                               cwd=auto.repo, env=entorno, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    limite = time.monotonic() + 60
    while auto.main_origen() == auto.antes and time.monotonic() < limite:  # espera al push (ya sondeando)
        time.sleep(0.2)
    time.sleep(1)
    proceso.send_signal(signal.SIGTERM)
    salida, _ = proceso.communicate(timeout=60)
    assert proceso.returncode == 143
    assert json.loads(salida.strip().splitlines()[-1])["resultado"] == "interrumpido"


# Secciones de config.toml que no son de nivel A, cada una con su motivo (0.16-codigos). Una sección nueva tiene
# que ir a [autonomia] secciones_nivel_a o aquí: el 13/12 la 1.0 creó [ingesta] y [curacion] y no estaban.
SECCIONES_NO_A = {
    "rutas": "dónde están los datos, no cómo se calculan",
    "proyecto": "enlaces del pie de la interfaz",
    "comparador": "tolerancias de una herramienta de comprobación",
    "ciencia": "topes de memoria de las consultas del científico",
    "autonomia": "protegida: si cambia, integrar.sh --auto para con 3",
    "lanzador": "orquestación; src/lanzador.py y la sección son protegidos o se comprueban con la referencia",
}


def test_cada_seccion_de_config_esta_clasificada_para_el_nivel_a():
    import tomllib
    config = tomllib.loads((RAIZ / "config.toml").read_text(encoding="utf-8"))
    nivel_a = set(config["autonomia"]["secciones_nivel_a"])
    assert {"ingesta", "curacion", "controles"} <= nivel_a
    assert not nivel_a & set(SECCIONES_NO_A)
    assert set(config) == nivel_a | set(SECCIONES_NO_A), "clasifica la sección nueva"
