"""Pruebas de scripts/autonomo.py (tarea 0.16): instalación, bucle, límite, pausa, candado y guardas.

Sin red ni claude de verdad: repo de juguete con origin local, copia instalada en un HOME
temporal, un `claude` falso que contesta en stream-json y un integrar.sh falso.
"""
import fcntl
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
GIT = ["git", "-c", "user.name=prueba", "-c", "user.email=prueba@example.invalid"]

CLAUDE_FALSO = """#!/usr/bin/env python3
import json, os, sys
aqui = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(aqui, "llamadas.jsonl"), "a") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "env": dict(os.environ), "cwd": os.getcwd()}) + "\\n")
final = open(os.path.join(aqui, "respuesta.txt")).read()
print(json.dumps({"type": "system", "subtype": "init"}))
print(json.dumps({"type": "result", "subtype": "success", "result": final}))
"""

INTEGRAR_FALSO = """#!/usr/bin/env bash
codigo="$(cat "$(dirname "$0")/../../../codigo_integrar" 2>/dev/null || echo 0)"
echo "{\\"rama\\": \\"$2\\", \\"codigo\\": $codigo, \\"sha\\": \\"abc123def456\\", \\"motivo\\": \\"prueba\\"}"
exit "$codigo"
"""


def cargar(home):
    os.environ["HOME"] = str(home)
    spec = importlib.util.spec_from_file_location("autonomo_prueba", RAIZ / "scripts" / "autonomo.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    home = tmp_path / "casa"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    privado = tmp_path / "privado"
    (privado / "sala").mkdir(parents=True)
    (privado / "sala" / "clave").write_bytes(b"k" * 40)
    monkeypatch.setenv("PHARMASIGNAL_PRIVADO", str(privado))
    monkeypatch.delenv("PHARMASIGNAL_BASE", raising=False)
    # Origin (bare local) con la maquinaria mínima.
    origen = tmp_path / "origen.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origen)], check=True)
    repo = tmp_path / "trabajo" / "pharmasignal"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    (repo / ".claude" / "hooks").mkdir(parents=True)
    ajustes = {"permissions": {"deny": ["Bash(git push *)"]}, "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
        {"type": "command", "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/guarda_git.py\""}]}]}}
    (repo / ".claude" / "settings.json").write_text(json.dumps(ajustes))
    (repo / ".claude" / "hooks" / "guarda_git.py").write_text("print('guarda')\n")
    (repo / "scripts" / "git").mkdir(parents=True)
    (repo / "scripts" / "git" / "integrar.sh").write_text(INTEGRAR_FALSO)
    (repo / "scripts" / "git" / "integrar.sh").chmod(0o755)
    shutil.copy(RAIZ / "scripts" / "autonomo.py", repo / "scripts" / "autonomo.py")
    shutil.copy(RAIZ / "scripts" / "autonomo.sh", repo / "scripts" / "autonomo.sh")
    (repo / "herramientas" / "sala").mkdir(parents=True)
    shutil.copy(RAIZ / "herramientas" / "sala" / "cola.py", repo / "herramientas" / "sala" / "cola.py")
    shutil.copy(RAIZ / "config.toml", repo / "config.toml")
    subprocess.run(GIT + ["add", "-A"], cwd=repo, check=True)
    subprocess.run(GIT + ["commit", "-q", "-m", "inicio"], cwd=repo, check=True)
    subprocess.run(["git", "remote", "add", "origin", str(origen)], cwd=repo, check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=repo, check=True)
    # claude falso
    falso = tmp_path / "falso"
    falso.mkdir()
    (falso / "claude").write_text(CLAUDE_FALSO)
    (falso / "claude").chmod(0o755)
    (falso / "respuesta.txt").write_text("Hecho. motivo=lista rama=fase1/1.0-eliminados")
    monkeypatch.setenv("AUTONOMO_CLAUDE", str(falso / "claude"))
    monkeypatch.setenv("GH_TOKEN", "no-debe-pasar")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "no-debe-pasar")
    modulo = cargar(home)
    monkeypatch.setattr(modulo, "ORIGEN_GITHUB", __import__("re").compile(r"^/"))
    monkeypatch.setattr(modulo.shutil, "which", lambda p, path=None: f"/usr/bin/{p}")
    return {"m": modulo, "home": home, "privado": privado, "repo": repo, "falso": falso, "tmp": tmp_path}


def instalar(e):
    assert e["m"].main(["--instalar", "--repo", str(e["repo"])]) == 0


def llamadas(e):
    ruta = e["falso"] / "llamadas.jsonl"
    return [json.loads(x) for x in ruta.read_text().splitlines()] if ruta.exists() else []


def supervisor(e):
    ruta = e["privado"] / "supervisor.log"
    return ruta.read_text() if ruta.exists() else ""


def estado(e):
    return json.loads((e["privado"] / "autonomo" / "estado.json").read_text())




def test_instalacion(entorno):
    e = entorno
    instalar(e)
    copia = e["home"] / ".local" / "lib" / "pharmasignal"
    assert (copia / "scripts" / "git" / "integrar.sh").exists()
    assert not os.access(copia / "config.toml", os.W_OK)
    ajustes = json.loads((copia / "ajustes.json").read_text())
    comando = ajustes["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    assert "$CLAUDE_PROJECT_DIR" not in comando and str(copia) in comando and comando.startswith("/usr/bin/python3 ")
    sandbox = ajustes["sandbox"]
    assert sandbox["enabled"] and sandbox["failIfUnavailable"] and not sandbox["allowUnsandboxedCommands"]
    assert sandbox["excludedCommands"] == []
    assert str(e["privado"]) in sandbox["filesystem"]["denyRead"]
    assert any(".ssh" in r for r in sandbox["filesystem"]["denyRead"])
    assert "github.com" not in sandbox["network"]["allowedDomains"]
    assert "Bash(gh *)" in ajustes["permissions"]["deny"]
    assert (e["repo"].parent / "pharmasignal-autonomo" / ".git").exists()
    assert oct((e["privado"] / "autonomo" / "instalacion.sha256").stat().st_mode & 0o777) == "0o600"


def test_sin_instalar_no_arranca(entorno):
    assert entorno["m"].main(["--una"]) == 2
    assert llamadas(entorno) == []


def test_sin_sandbox_no_arranca(entorno, monkeypatch):
    e = entorno
    instalar(e)
    monkeypatch.setattr(e["m"].shutil, "which", lambda p, path=None: None if p == "bwrap" else f"/usr/bin/{p}")
    assert e["m"].main(["--una"]) == 2
    assert llamadas(e) == []


def test_huellas_cambiadas_no_arranca(entorno):
    e = entorno
    instalar(e)
    fichero = e["home"] / ".local" / "lib" / "pharmasignal" / "config.toml"
    fichero.chmod(0o644)
    fichero.write_text(fichero.read_text() + "\n# cambio\n")
    assert e["m"].main(["--una"]) == 2
    assert llamadas(e) == []


def test_sesion_lista_e_integrada(entorno):
    e = entorno
    instalar(e)
    assert e["m"].main(["--una", "--tarea", "1.0"]) == 0
    [llamada] = llamadas(e)
    argv, env = llamada["argv"], llamada["env"]
    assert argv[0] == "-p" and argv[1].startswith("/continuo 1.0")
    for opcion in ("--permission-prompts", "--strict-mcp-config", "--settings", "--setting-sources"):
        assert opcion in argv
    assert argv[argv.index("--permission-mode") + 1] == "auto"
    assert argv[argv.index("--model") + 1] == "sonnet"
    assert env["PHARMASIGNAL_AUTONOMO"] == "1"
    assert "GH_TOKEN" not in env and "ANTHROPIC_API_KEY" not in env and "AUTONOMO_CLAUDE" not in env
    assert llamada["cwd"].endswith("pharmasignal-autonomo")
    assert "| 1.0 | integrada | abc123def456 |" in supervisor(e)
    log = next((e["privado"] / "autonomo").glob("20*.log"))
    assert oct(log.stat().st_mode & 0o777) == "0o600"


@pytest.mark.parametrize("codigo, texto, estado_final", [
    (3, "puerta: no se integra sola", "puerta"),
    (4, "CI en rojo: revertida", "integrando"),
    (5, "CI en rojo sin poder revertir", "ci_rojo"),
])
def test_resultados_del_integrador(entorno, codigo, texto, estado_final):
    e = entorno
    instalar(e)
    copia = e["home"] / ".local" / "lib" / "pharmasignal"
    (copia.parent / "codigo_integrar").write_text(str(codigo))  # lo lee el integrar.sh falso
    assert e["m"].main(["--una"]) == (1 if codigo == 5 else 0)
    assert texto in supervisor(e)
    assert estado(e)["estado"] == estado_final
    if codigo == 5:
        assert estado(e)["ci_rojo"] is True


def test_limite_de_uso(entorno):
    e = entorno
    instalar(e)
    (e["falso"] / "respuesta.txt").write_text("Claude usage limit reached. Your limit resets at 3pm")
    assert e["m"].main(["--una"]) == 0
    assert estado(e)["estado"] == "esperando_limite"
    assert "límite de uso" in supervisor(e)


def test_espera_hasta_el_reinicio(entorno):
    m = entorno["m"]
    segundos = m.espera_limite("Your limit resets at 3pm", 0, [15, 30])
    assert 0 < segundos <= 24 * 3600 + 120
    assert m.espera_limite("sin hora", 0, [15, 30]) == 15 * 60
    assert m.espera_limite("sin hora", 9, [15, 30]) == 30 * 60


def test_pausa(entorno):
    e = entorno
    instalar(e)
    (e["privado"] / "sala" / "pausa").write_text("{}")
    assert e["m"].main(["--una"]) == 0
    assert llamadas(e) == []
    assert estado(e)["estado"] == "pausado"


def test_reanudar_firmado_quita_la_espera(entorno):
    e = entorno
    instalar(e)
    sys.path.insert(0, str(RAIZ / "herramientas" / "sala"))
    import cola
    entrada = cola.firmar({"v": 2, "id": "r1", "ts": "x", "origen": "web", "orden": "reanudar", "args": {}},
                          b"k" * 40)
    (e["privado"] / "sala" / "cola_ordenes.jsonl").write_text(json.dumps(entrada) + "\n")
    conf = e["m"].config_instalada()
    assert e["m"].aplicar_ordenes(e["m"].Rutas(str(e["privado"])), conf) is True
    hechas = (e["privado"] / "sala" / "ordenes_hechas.jsonl").read_text()
    assert '"aplicada"' in hechas


def test_candado(entorno):
    e = entorno
    instalar(e)
    with open(e["privado"] / "autonomo" / "autonomo.lock", "a") as candado:
        fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert e["m"].main(["--una"]) == 75
    assert llamadas(e) == []


def test_tope_diario(entorno):
    e = entorno
    instalar(e)
    hoy = e["m"].ahora().date().isoformat()
    tope = e["m"].config_instalada()["autonomia"]["sesiones_dia_max"]
    (e["privado"] / "autonomo" / "sesiones.json").write_text(json.dumps({hoy: tope}))
    assert e["m"].main(["--una"]) == 0
    assert llamadas(e) == [] and "tope diario" in supervisor(e)


def test_maquinaria_del_clon_cambiada(entorno):
    e = entorno
    instalar(e)
    clon = e["repo"].parent / "pharmasignal-autonomo"
    (clon / ".claude" / "hooks" / "guarda_git.py").write_text("print('desarmada')\n")
    assert e["m"].main(["--una"]) == 3
    assert llamadas(e) == []


def test_sin_motivo_de_salida(entorno):
    e = entorno
    instalar(e)
    (e["falso"] / "respuesta.txt").write_text("He terminado.")
    assert e["m"].main(["--una"]) == 1
    assert "sin motivo de salida" in supervisor(e)


def test_tarea_mal_formada(entorno):
    assert entorno["m"].main(["--una", "--tarea", "1.0; rm -rf /"]) == 2


def test_el_lanzador_usa_la_copia_instalada():
    texto = (RAIZ / "scripts" / "autonomo.sh").read_text()
    assert '.local/lib/pharmasignal/scripts/autonomo.py' in texto and "/usr/bin/python3 -I" in texto
