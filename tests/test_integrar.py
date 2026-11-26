"""Ensayo de scripts/git/integrar.sh (0.14) sobre un repositorio de juguete con un origin local."""
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
INTEGRAR = RAIZ / "scripts" / "git" / "integrar.sh"
RAMA = "fase0/0.99-ensayo"

pytestmark = pytest.mark.skipif(
    shutil.which("pre-commit", path=os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")) is None,
    reason="pre-commit no está instalado",
)


@pytest.fixture
def entorno(tmp_path):
    return dict(
        os.environ,
        PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""),
        PRE_COMMIT_HOME=str(tmp_path / "cache-pre-commit"),
        GIT_AUTHOR_NAME="prueba", GIT_AUTHOR_EMAIL="prueba@example.invalid",
        GIT_COMMITTER_NAME="prueba", GIT_COMMITTER_EMAIL="prueba@example.invalid",
        GIT_CONFIG_GLOBAL=os.devnull, INTEGRAR_SIN_TERMINAL="1",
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
    (raiz / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
    (raiz / ".pre-commit-config.yaml").write_text(
        "repos:\n  - repo: local\n    hooks:\n      - id: siempre\n        name: siempre\n"
        "        entry: 'true'\n        language: system\n        pass_filenames: false\n",
        encoding="utf-8",
    )
    git(raiz, entorno, "add", "-A")
    git(raiz, entorno, "commit", "-q", "-m", "inicio")
    git(raiz, entorno, "push", "-q", "origin", "main")
    git(raiz, entorno, "switch", "-q", "-c", RAMA)
    (raiz / "nuevo.txt").write_text("hola\n", encoding="utf-8")
    git(raiz, entorno, "add", "nuevo.txt")
    git(raiz, entorno, "commit", "-q", "-m", "[0.99] Paso 1")
    return raiz


def integrar(repo, entorno, *argumentos, respuesta="s\n"):
    return subprocess.run(["bash", str(INTEGRAR), *argumentos], cwd=repo, env=entorno,
                          input=respuesta, capture_output=True, text=True)


def test_integra_y_sube(repo, entorno):
    resultado = integrar(repo, entorno, RAMA)
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
    assert "coinciden" in resultado.stdout
    assert git(repo, entorno, "log", "-1", "--format=%s", "main") == f"[0.99] Fusión de {RAMA} en main"
    assert git(repo, entorno, "rev-parse", "main") == git(repo, entorno, "ls-remote", "origin", "refs/heads/main").split()[0]


def test_si_se_responde_no_main_no_cambia(repo, entorno):
    antes = git(repo, entorno, "rev-parse", "main")
    resultado = integrar(repo, entorno, RAMA, respuesta="n\n")
    assert resultado.returncode == 1 and "cancelado" in resultado.stderr
    assert git(repo, entorno, "rev-parse", "main") == antes
    assert git(repo, entorno, "branch", "--show-current") == RAMA


def test_main_por_detras_de_origin(repo, entorno, tmp_path):
    otro = tmp_path / "otro"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "origen.git"), str(otro)], check=True, env=entorno,
                   capture_output=True)
    git(otro, entorno, "commit", "-q", "--allow-empty", "-m", "otro")
    git(otro, entorno, "push", "-q", "origin", "main")
    resultado = integrar(repo, entorno, RAMA)
    assert resultado.returncode == 1 and "origin/main" in resultado.stderr


def test_sin_terminal_no_sigue(repo, entorno):
    entorno = {k: v for k, v in entorno.items() if k != "INTEGRAR_SIN_TERMINAL"}
    resultado = integrar(repo, entorno, RAMA)
    assert resultado.returncode == 1 and "terminal" in resultado.stderr


@pytest.mark.parametrize("rama", ["", "main", "experimento", "fase0/sin-id"])
def test_rama_sin_formato(repo, entorno, rama):
    resultado = integrar(repo, entorno, *([rama] if rama else []))
    assert resultado.returncode == 1


def test_arbol_sucio(repo, entorno):
    (repo / "suelto.txt").write_text("x\n", encoding="utf-8")
    resultado = integrar(repo, entorno, RAMA)
    assert resultado.returncode == 1 and "limpio" in resultado.stderr


def test_pruebas_en_rojo_paran(repo, entorno):
    (repo / "tests" / "test_mal.py").write_text("def test_mal():\n    assert False\n", encoding="utf-8")
    git(repo, entorno, "add", "-A")
    git(repo, entorno, "commit", "-q", "-m", "[0.99] Rompe")
    antes = git(repo, entorno, "rev-parse", "main")
    resultado = integrar(repo, entorno, RAMA)
    assert resultado.returncode == 1 and "pruebas" in resultado.stderr
    assert git(repo, entorno, "rev-parse", "main") == antes
    assert git(repo, entorno, "branch", "--show-current") == RAMA
