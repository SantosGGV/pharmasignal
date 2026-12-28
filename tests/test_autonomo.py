"""Pruebas de scripts/autonomo.py (tarea 0.16): instalación, bucle, límite, candado, avisos y guardas.

Sin red ni claude de verdad: repo de juguete con origin local, copia instalada en un HOME
temporal, un `claude` falso que contesta en stream-json y un integrar.sh falso.
"""
import fcntl
import importlib.util
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import time
import tomllib

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
GIT = ["git", "-c", "user.name=prueba", "-c", "user.email=prueba@example.invalid"]

CLAUDE_FALSO = """#!/usr/bin/env python3
import json, os, sys
aqui = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(aqui, "llamadas.jsonl"), "a") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "env": dict(os.environ), "cwd": os.getcwd()}) + "\\n")
# Como el CLI de verdad: los agentes del proyecto (.claude/agents) solo se cargan con la fuente «project».
argv = sys.argv[1:]
fuentes = argv[argv.index("--setting-sources") + 1].split(",") if "--setting-sources" in argv else ["user", "project"]
if "--agent" in argv:
    agente = argv[argv.index("--agent") + 1]
    if "project" not in fuentes or not os.path.isfile(os.path.join(".claude", "agents", agente + ".md")):
        print(f"--agent '{agente}' not found. Available agents: claude, Explore, general-purpose, Plan")
        sys.exit(1)
# Lo que haría la sesión dentro del clon (crear una rama, colgarse…): un script aparte, si lo hay.
accion = os.path.join(aqui, "accion.py")
if os.path.exists(accion):
    import subprocess
    subprocess.run([sys.executable, accion], check=True)
codigo = os.path.join(aqui, "codigo_salida.txt")
if os.path.exists(codigo):
    extra = os.path.join(aqui, "salida_extra.txt")
    if os.path.exists(extra):
        print(open(extra).read())
    print("Error: algo falló dentro de claude")
    sys.exit(int(open(codigo).read()))
final = open(os.path.join(aqui, "respuesta.txt")).read()
print(json.dumps({"type": "system", "subtype": "init"}))
print(json.dumps({"type": "result", "subtype": "success", "result": final}))
"""

INTEGRAR_FALSO = """#!/usr/bin/env bash
codigo="$(cat "$(dirname "$0")/../../../codigo_integrar" 2>/dev/null || echo 0)"
echo "detalle del integrador falso | con barra" >&2
echo "{\\"rama\\": \\"$2\\", \\"codigo\\": $codigo, \\"sha\\": \\"abc123def456\\", \\"motivo\\": \\"motivo real | de prueba\\"}"
exit "$codigo"
"""

PRECOMMIT_FALSO = """#!/usr/bin/env python3
import json, os, re, sqlite3, sys
aqui = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(aqui, "llamadas_precommit.jsonl"), "a") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(), "home": os.environ.get("PRE_COMMIT_HOME")}) + "\\n")
argv = sys.argv[1:]
if argv[:1] == ["install-hooks"] and not os.path.exists(os.path.join(aqui, "no_poblar")):
    casa = os.environ["PRE_COMMIT_HOME"]
    os.makedirs(casa, exist_ok=True)
    config = argv[argv.index("-c") + 1] if "-c" in argv else ".pre-commit-config.yaml"
    texto = open(config).read()
    bd = sqlite3.connect(os.path.join(casa, "db.db"))
    bd.execute("CREATE TABLE IF NOT EXISTS repos (repo TEXT NOT NULL, ref TEXT NOT NULL, path TEXT NOT NULL, "
               "PRIMARY KEY (repo, ref))")
    for i, (repo, rev) in enumerate(re.findall(r"- repo: (\\S+)\\s+rev: (\\S+)", texto)):
        ruta = os.path.join(casa, f"repo{i}")
        os.makedirs(ruta, exist_ok=True)
        bd.execute("INSERT OR REPLACE INTO repos VALUES (?, ?, ?)", (repo, rev, ruta))
    bd.commit()
"""

# Repos de juguete (sin red): lo que importa es que la caché tenga cada repo con su rev.
PRECOMMIT_CONFIG = """repos:
  - repo: https://example.invalid/gitleaks
    rev: v8.30.0
    hooks:
      - id: gitleaks-system
  - repo: https://example.invalid/bandit
    rev: 1.9.4
    hooks:
      - id: bandit
        args: ["-ll"]
  - repo: local
    hooks:
      - id: terminos-prohibidos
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
    privado.mkdir()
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
        {"type": "command", "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/guarda_git.py\""}]}],
        "SessionEnd": [{"hooks": [{"type": "command", "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/rastro.py\""}]}]}}
    (repo / ".claude" / "agents").mkdir()
    (repo / ".claude" / "agents" / "supervisor.md").write_text("---\nname: supervisor\ndescription: prueba\n---\nSupervisor.\n")
    (repo / ".claude" / "skills" / "continuo").mkdir(parents=True)
    (repo / ".claude" / "skills" / "continuo" / "SKILL.md").write_text("---\nname: continuo\n---\nContinuo.\n")
    (repo / ".claude" / "settings.json").write_text(json.dumps(ajustes))
    (repo / ".claude" / "hooks" / "guarda_git.py").write_text("print('guarda')\n")
    shutil.copy(RAIZ / ".claude" / "hooks" / "saneado.py", repo / ".claude" / "hooks" / "saneado.py")
    (repo / "scripts" / "git").mkdir(parents=True)
    (repo / "scripts" / "git" / "integrar.sh").write_text(INTEGRAR_FALSO)
    (repo / "scripts" / "git" / "integrar.sh").chmod(0o755)
    shutil.copy(RAIZ / "scripts" / "autonomo.py", repo / "scripts" / "autonomo.py")
    shutil.copy(RAIZ / "scripts" / "autonomo.sh", repo / "scripts" / "autonomo.sh")
    shutil.copy(RAIZ / "config.toml", repo / "config.toml")
    (repo / ".pre-commit-config.yaml").write_text(PRECOMMIT_CONFIG)
    subprocess.run(GIT + ["add", "-A"], cwd=repo, check=True)
    subprocess.run(GIT + ["commit", "-q", "-m", "inicio"], cwd=repo, check=True)
    subprocess.run(["git", "remote", "add", "origin", str(origen)], cwd=repo, check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=repo, check=True)
    # pre-commit falso en el venv del repo (fuera de git): install-hooks puebla la caché como el de verdad.
    (repo / ".venv" / "bin").mkdir(parents=True)
    (repo / ".venv" / "bin" / "pre-commit").write_text(PRECOMMIT_FALSO)
    (repo / ".venv" / "bin" / "pre-commit").chmod(0o755)
    # gitleaks falso donde lo tiene Santos (~/.local/bin), fuera del PATH mínimo de las sesiones.
    (home / ".local" / "bin").mkdir(parents=True)
    (home / ".local" / "bin" / "gitleaks").write_text("#!/bin/sh\necho 'gitleaks falso'\n")
    (home / ".local" / "bin" / "gitleaks").chmod(0o755)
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
    monkeypatch.setattr(modulo, "dormir", lambda segundos: None)  # ninguna prueba espera de verdad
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
    assert "Read(/proc/**)" in ajustes["permissions"]["deny"]
    assert any(r.startswith("Read(") and r.endswith("/autonomo/**)") for r in ajustes["permissions"]["deny"])
    assert any(r.endswith("/CLAUDE.md") for r in sandbox["filesystem"]["denyWrite"])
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


@pytest.mark.parametrize("codigo, texto, estado_final, salida", [
    (3, "puerta: no se integra sola", "puerta", 0),
    (4, "CI en rojo: revertida", "integrando", 0),
    (5, "CI en rojo sin poder revertir", "ci_rojo", 1),
    (1, "no integrada: comprobación previa fallida", "parado", 1),
    (6, "no integrada: el push a main falló (main intacto)", "parado", 1),
    (7, "error inesperado del integrador (código 7)", "error", 1),
    (2, "error inesperado del integrador (código 2)", "error", 1),
    (127, "error inesperado del integrador (código 127)", "error", 1),
    (143, "integrador interrumpido por una señal (código 143)", "parado", 1),
])
def test_resultados_del_integrador(entorno, codigo, texto, estado_final, salida):
    """0.16-codigos: cada código de integrar.sh --auto se traduce a un solo estado y a su texto; solo el 5
    marca ci_rojo. El incidente del 12/12 (código 1 leído como «CI en rojo y revert fallido») no se repite."""
    e = entorno
    instalar(e)
    copia = e["home"] / ".local" / "lib" / "pharmasignal"
    (copia.parent / "codigo_integrar").write_text(str(codigo))  # lo lee el integrar.sh falso
    assert e["m"].main(["--una"]) == salida
    assert texto in supervisor(e)
    assert estado(e)["estado"] == estado_final
    assert estado(e)["ci_rojo"] is (codigo == 5)
    if codigo not in (0, 4, 5):
        assert "CI en rojo" not in supervisor(e) and "CI en rojo" not in estado(e)["motivo"]
    if codigo in (1, 3, 6, 7):
        # el motivo real del integrador, en una línea de la tabla (sin «|») y en estado.json
        assert "motivo real / de prueba" in supervisor(e).splitlines()[-1]
        assert "motivo real" in estado(e)["motivo"]


def test_salida_del_integrador_en_el_log_del_dia(entorno):
    """Para que el próximo fallo deje evidencia: stdout y stderr de integrar.sh van al log privado del día."""
    e = entorno
    instalar(e)
    (e["home"] / ".local" / "lib" / "codigo_integrar").write_text("6")
    e["m"].main(["--una"])
    log = next((e["privado"] / "autonomo").glob("20*.log")).read_text()
    assert "integrar.sh --auto fase1/1.0-eliminados: código 6" in log
    assert "detalle del integrador falso" in log


def test_instalar_avisa_si_la_maquinaria_de_la_rama_del_clon_no_es_la_de_main(entorno, capsys):
    e = entorno
    instalar(e)
    clon = e["repo"].parent / "pharmasignal-autonomo"
    subprocess.run(GIT + ["checkout", "-q", "-b", "fase1/1.0-prueba"], cwd=clon, check=True)
    (clon / "trabajo.txt").write_text("de la tarea\n")
    subprocess.run(GIT + ["add", "trabajo.txt"], cwd=clon, check=True)
    subprocess.run(GIT + ["commit", "-qm", "[1.0] trabajo"], cwd=clon, check=True)
    # main gana maquinaria nueva después de que la rama saliera
    (e["repo"] / "scripts" / "git" / "nuevo.sh").write_text("echo\n")
    subprocess.run(GIT + ["add", "-A"], cwd=e["repo"], check=True)
    subprocess.run(GIT + ["commit", "-qm", "maquinaria"], cwd=e["repo"], check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=e["repo"], check=True)
    capsys.readouterr()
    assert e["m"].main(["--instalar", "--repo", str(e["repo"])]) == 0
    salida = capsys.readouterr()
    texto = salida.out + salida.err
    assert "fase1/1.0-prueba" in texto and "scripts/git/nuevo.sh" in texto
    assert "CHANGELOG.md merge=union" in texto and "docs/bitacora/README.md merge=union" in texto
    assert "git merge --no-edit" in texto and "origin/main" in texto and "[1.0]" in texto
    # revisión de seguridad: una sola cadena de «&&»; si falla el cd no se escribe ni se fusiona nada
    orden = [l.strip() for l in texto.splitlines() if l.strip().startswith("cd ")][0]
    assert "; grep" not in orden and "|| echo" in orden and orden.count(" && ") >= 4
    # solo avisa: la rama del clon sigue como estaba
    assert subprocess.run(["git", "branch", "--show-current"], cwd=clon, capture_output=True,
                          text=True).stdout.strip() == "fase1/1.0-prueba"
    assert not (clon / "scripts" / "git" / "nuevo.sh").exists()


def test_instalar_no_avisa_si_la_rama_del_clon_tiene_la_maquinaria_de_main(entorno, capsys):
    e = entorno
    instalar(e)
    clon = e["repo"].parent / "pharmasignal-autonomo"
    subprocess.run(GIT + ["checkout", "-q", "-b", "fase1/1.0-prueba"], cwd=clon, check=True)
    (clon / "trabajo.txt").write_text("de la tarea\n")
    subprocess.run(GIT + ["add", "trabajo.txt"], cwd=clon, check=True)
    subprocess.run(GIT + ["commit", "-qm", "[1.0] trabajo"], cwd=clon, check=True)
    capsys.readouterr()
    assert e["m"].main(["--instalar", "--repo", str(e["repo"])]) == 0
    salida = capsys.readouterr()
    assert "merge=union" not in salida.out + salida.err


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


def test_puerta_y_ci_rojo_avisan_en_estado_md(entorno):
    e = entorno
    instalar(e)
    (e["home"] / ".local" / "lib" / "codigo_integrar").write_text("3")
    assert e["m"].main(["--una"]) == 0
    texto = (e["privado"] / "estado.md").read_text()
    assert "Aviso de autonomo.sh" in texto and "fase1/1.0-eliminados" in texto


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


def test_el_supervisor_del_proyecto_se_encuentra(entorno):
    """Fallaba en la 0.16: con --setting-sources user, claude no ve .claude/agents y no encuentra al supervisor."""
    e = entorno
    instalar(e)
    assert e["m"].main(["--una"]) == 0
    [llamada] = llamadas(e)
    argv = llamada["argv"]
    assert argv[argv.index("--agent") + 1] == "supervisor"
    assert "project" in argv[argv.index("--setting-sources") + 1].split(",")
    assert "| 1.0 | integrada |" in supervisor(e)


def test_ajustes_sin_hooks_duplicados(entorno):
    """Con la fuente project, los hooks del proyecto ya corren: ajustes.json solo añade las guardas de la copia
    instalada, y no los hooks con efectos (rastro, cierre), que irían dos veces."""
    e = entorno
    instalar(e)
    ajustes = json.loads((e["home"] / ".local" / "lib" / "pharmasignal" / "ajustes.json").read_text())
    assert set(ajustes["hooks"]) <= {"PreToolUse", "PermissionRequest"}
    assert "PreToolUse" in ajustes["hooks"]


def test_fallo_de_claude_en_voz_alta(entorno, monkeypatch, capsys):
    """claude sale con código distinto de 0: estado «parado» con el motivo, aviso en la terminal, código 1,
    sin reintentos ni esperas, y el candado libre."""
    e = entorno
    instalar(e)
    (e["falso"] / "codigo_salida.txt").write_text("1")

    def no_dormir(segundos):
        raise AssertionError(f"autonomo.py no debe esperar {segundos} s tras un fallo de claude")

    monkeypatch.setattr(e["m"], "dormir", no_dormir)
    assert e["m"].main([]) == 1
    assert len(llamadas(e)) == 1
    final = estado(e)
    assert final["estado"] == "parado"
    assert "código 1" in final["motivo"] and "algo falló dentro de claude" in final["motivo"]
    assert "algo falló dentro de claude" in capsys.readouterr().err
    assert "código 1" in supervisor(e)
    with open(e["privado"] / "autonomo" / "autonomo.lock", "a") as candado:
        fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_agente_no_encontrado_para_en_voz_alta(entorno, monkeypatch, capsys):
    """El síntoma de la 0.16: si claude no encuentra al agente, se para y se dice, sin colgarse."""
    e = entorno
    instalar(e)
    monkeypatch.setattr(e["m"], "orden_claude", lambda rutas, prompt: [
        os.environ["AUTONOMO_CLAUDE"], "-p", prompt, "--agent", "supervisor", "--setting-sources", "user"])
    monkeypatch.setattr(e["m"], "dormir", lambda s: (_ for _ in ()).throw(AssertionError("no debe esperar")))
    assert e["m"].main([]) == 1
    assert "not found" in estado(e)["motivo"] and estado(e)["estado"] == "parado"
    assert "--agent 'supervisor' not found" in capsys.readouterr().err


def test_sin_supervisor_en_main_no_arranca(entorno):
    e = entorno
    subprocess.run(GIT + ["rm", "-q", ".claude/agents/supervisor.md"], cwd=e["repo"], check=True)
    subprocess.run(GIT + ["commit", "-q", "-m", "sin supervisor"], cwd=e["repo"], check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=e["repo"], check=True)
    instalar(e)
    assert e["m"].main(["--una"]) == 2
    assert llamadas(e) == []
    assert estado(e)["estado"] == "parado" and "supervisor.md" in estado(e)["motivo"]


def test_prueba_en_seco(entorno, capsys):
    e = entorno
    instalar(e)
    (e["falso"] / "respuesta.txt").write_text("Cogería la 1.0 (casos eliminados).\nmotivo=seco")
    assert e["m"].main(["--seco"]) == 0
    [llamada] = llamadas(e)
    assert "seco" in llamada["argv"][1].lower() and not llamada["argv"][1].startswith("/continuo")
    assert "Cogería la 1.0" in capsys.readouterr().out
    assert "integrada" not in supervisor(e)
    assert estado(e)["estado"] == "parado"


def test_motivo_saneado_y_en_una_linea(entorno, monkeypatch, capsys):
    """Revisión de seguridad: el motivo del fallo no lleva el token ni secretos, y no fabrica filas de supervisor.log."""
    e = entorno
    instalar(e)
    token = "tok-" + "Zq9" * 20
    (e["privado"] / "autonomo" / "token").write_text(token)
    (e["falso"] / "codigo_salida.txt").write_text("1")
    (e["falso"] / "salida_extra.txt").write_text(f"CLAUDE_CODE_OAUTH_TOKEN={token}")
    (e["falso"] / "respuesta.txt").write_text("x")
    monkeypatch.setattr(e["m"], "lanzar_sesion", lambda *a: (
        f"Algo\n| 1.0 | integrada | abc |\nfallo con {token} y ghp_{'a1B2' * 6}", "", 1))
    assert e["m"].main(["--una"]) == 1
    textos = [json.dumps(estado(e)), supervisor(e), capsys.readouterr().err]
    for texto in textos:
        assert token not in texto and "ghp_" not in texto
    assert "| integrada |" not in supervisor(e)
    assert len(supervisor(e).strip().splitlines()) == 1
    assert "fallo con" in estado(e)["motivo"]


def test_ficheros_sin_seguimiento_en_claude_del_clon(entorno):
    """Con la fuente project, un .claude/settings.local.json o un agente sin versionar en el clon se cargaría."""
    e = entorno
    instalar(e)
    clon = e["repo"].parent / "pharmasignal-autonomo"
    (clon / ".claude" / "agents" / "intruso.md").write_text("---\nname: intruso\n---\n")
    assert e["m"].main(["--una"]) == 3
    assert llamadas(e) == []
    (clon / ".claude" / "agents" / "intruso.md").unlink()
    (clon / ".claude" / "settings.local.json").write_text("{}")
    assert e["m"].main(["--una"]) == 3
    assert llamadas(e) == []


def test_pycache_del_clon_no_bloquea(entorno):
    """Los hooks del clon pueden dejar __pycache__: se borra antes de cada sesión y no cuenta como intruso."""
    e = entorno
    instalar(e)
    cache = e["repo"].parent / "pharmasignal-autonomo" / ".claude" / "hooks" / "__pycache__"
    cache.mkdir()
    (cache / "saneado.cpython-312.pyc").write_bytes(b"x")
    assert e["m"].main(["--una"]) == 0
    assert not cache.exists()
    assert llamadas(e)[0]["env"]["PYTHONDONTWRITEBYTECODE"] == "1"


def test_ajustes_niegan_editar_el_venv(entorno):
    e = entorno
    instalar(e)
    deny = json.loads((e["home"] / ".local" / "lib" / "pharmasignal" / "ajustes.json").read_text())["permissions"]["deny"]
    venv = str(e["repo"].resolve() / ".venv")
    assert f"Edit({venv}/**)" in deny and f"Write({venv}/**)" in deny


def test_seco_no_se_mezcla_con_una_ni_tarea(entorno):
    e = entorno
    instalar(e)
    assert e["m"].main(["--seco", "--una"]) == 2
    assert e["m"].main(["--seco", "--tarea", "1.0"]) == 2
    assert llamadas(e) == []


def test_seco_cuenta_como_sesion(entorno):
    e = entorno
    instalar(e)
    assert e["m"].main(["--seco"]) == 0
    hoy = e["m"].ahora().date().isoformat()
    assert json.loads((e["privado"] / "autonomo" / "sesiones.json").read_text())[hoy] == 1


def test_dominios_del_proyecto_iguales_a_config():
    """La fuente project suma el sandbox del clon: su lista de dominios no puede ir por libre de [autonomia]."""
    import tomllib
    dominios = tomllib.loads((RAIZ / "config.toml").read_text())["autonomia"]["dominios"]
    proyecto = json.loads((RAIZ / ".claude" / "settings.json").read_text())["sandbox"]["network"]["allowedDomains"]
    assert sorted(proyecto) == sorted(dominios)


def test_guardas_instaladas_con_python_del_sistema_aislado(entorno):
    """Pregunta de la 0.16-cierre: las guardas de ajustes.json corren con /usr/bin/python3 -I (sin site-packages
    del usuario ni variables PYTHON*), nunca con el del .venv, y la sesión no puede escribir en el .venv."""
    e = entorno
    instalar(e)
    ajustes = json.loads((e["home"] / ".local" / "lib" / "pharmasignal" / "ajustes.json").read_text())
    comandos = [h["command"] for lista in ajustes["hooks"].values() for bloque in lista for h in bloque["hooks"]]
    assert comandos and all(c.startswith("/usr/bin/python3 -I ") for c in comandos)
    assert all(c.count(" -I ") == 1 and "$CLAUDE_PROJECT_DIR" not in c for c in comandos)
    venv = str(e["repo"].resolve() / ".venv")
    assert venv in ajustes["sandbox"]["filesystem"]["denyWrite"]
    assert venv not in " ".join(ajustes["sandbox"]["filesystem"]["allowWrite"])


def test_la_regex_de_interpretes_solo_toca_los_hooks(entorno):
    """Revisión de seguridad de la 0.16-cierre: una regla deny con python3 no puede reescribirse y dejar de coincidir."""
    e = entorno
    settings = e["repo"] / ".claude" / "settings.json"
    datos = json.loads(settings.read_text())
    datos["permissions"]["deny"].append("Bash(python3 -c *)")
    datos["hooks"]["PreToolUse"][0]["hooks"].append({"type": "command", "command": "python3 -I \"$CLAUDE_PROJECT_DIR/.claude/hooks/guarda_git.py\""})
    settings.write_text(json.dumps(datos))
    subprocess.run(GIT + ["commit", "-qam", "deny con python3"], cwd=e["repo"], check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=e["repo"], check=True)
    instalar(e)
    ajustes = json.loads((e["home"] / ".local" / "lib" / "pharmasignal" / "ajustes.json").read_text())
    assert "Bash(python3 -c *)" in ajustes["permissions"]["deny"]
    comandos = [h["command"] for bloque in ajustes["hooks"]["PreToolUse"] for h in bloque["hooks"]]
    assert all(c.startswith("/usr/bin/python3 -I ") and c.count(" -I ") == 1 for c in comandos)


# ---------------------------------------------------------------- 0.16-atascos
def cache_precommit(e):
    return e["home"] / ".cache" / "pharmasignal" / "pre-commit-autonomo"


def test_atasco_para_sin_relanzar(entorno, capsys):
    """Siete sesiones seguidas con motivo=atasco hasta el tope diario: ahora para a la primera."""
    e = entorno
    instalar(e)
    (e["falso"] / "respuesta.txt").write_text("La caché de pre-commit está vacía y no puedo hacer commit.\nmotivo=atasco")
    codigo = e["m"].main([])  # sin --una: el bucle de verdad
    assert codigo != 0
    assert len(llamadas(e)) == 1
    final = estado(e)
    assert final["estado"] == "parado"
    assert "atasco" in final["motivo"] and "caché de pre-commit" in final["motivo"]
    assert "atasco" in capsys.readouterr().err
    assert "atasco" in supervisor(e)
    assert "atasco" in (e["privado"] / "estado.md").read_text()
    with open(e["privado"] / "autonomo" / "autonomo.lock", "a") as candado:
        fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)  # libre


# ---------------------------------------------------------------- 0.16-sigue
# Guion de la sesión falsa: en cada llamada, qué hace en el clon y con qué línea termina.
GUION = """import json, os, subprocess
aqui = os.path.dirname(os.path.abspath(__file__))
pasos = json.load(open(os.path.join(aqui, "guion.json")))
n = sum(1 for _ in open(os.path.join(aqui, "llamadas.jsonl"))) - 1
accion, final = pasos[min(n, len(pasos) - 1)]
def g(*a):
    subprocess.run(["git", "-c", "user.name=p", "-c", "user.email=p@example.invalid", *a], check=True)
if accion.startswith("rama:"):
    g("switch", "-q", "-c", accion[5:])
elif accion == "commit":
    g("switch", "-q", "fase1/1.1-rxnorm")  # una rama sin commits: preparar_clon vuelve a main
    g("commit", "-q", "--allow-empty", "-m", f"[1.1] paso {n}")
elif accion == "copia":
    g("switch", "-q", "-c", "fase1/1.1-otra", "fase1/1.1-rxnorm")
elif accion == "main":
    g("switch", "-q", "fase1/1.1-rxnorm")
    otro = os.path.join(aqui, "otro")
    g("clone", "-q", subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True,
                                    check=True).stdout.strip(), otro)
    g("-C", otro, "commit", "-q", "--allow-empty", "-m", "ajeno")
    g("-C", otro, "push", "-q", "origin", "main")
    g("fetch", "-q", "origin")
    g("merge", "-q", "--no-ff", "-m", "trae main", "origin/main")
open(os.path.join(aqui, "respuesta.txt"), "w").write(final)
"""
SIGUE = "Paro por tamaño de la sesión. La siguiente retoma en el paso 8.\nmotivo=sigue rama=fase1/1.1-rxnorm"


def guion(e, *pasos):
    (e["falso"] / "guion.json").write_text(json.dumps(pasos))
    (e["falso"] / "accion.py").write_text(GUION)


def test_sigue_relanza_la_sesion_con_la_misma_tarea(entorno):
    """El 18/12, en la 1.1, una sesión llena a mitad de tarea salió con motivo=atasco y autonomo.py paró del todo."""
    e = entorno
    instalar(e)
    guion(e, ["rama:fase1/1.1-rxnorm", SIGUE], ["commit", SIGUE], ["", "Nada más.\nmotivo=sin_tareas"])
    assert e["m"].main([]) == 0
    hechas = llamadas(e)
    assert len(hechas) == 3
    prompt = hechas[1]["argv"][1]
    assert prompt.startswith("/continuo 1.1\n") and "fase1/1.1-rxnorm" in prompt
    assert "a medias" in supervisor(e) and "paso 8" in supervisor(e)
    assert not (e["privado"] / "estado.md").exists()  # no necesita a Santos


def test_sigue_sin_commits_para_en_el_limite(entorno, capsys):
    e = entorno
    instalar(e)
    guion(e, ["rama:fase1/1.1-rxnorm", SIGUE], ["", SIGUE])
    assert e["m"].main([]) == 1
    assert len(llamadas(e)) == 2
    final = estado(e)
    assert final["estado"] == "parado" and final["tarea"] == "1.1"
    assert "motivo=sigue" in final["motivo"] and "sin ningún commit" in final["motivo"]
    assert "fase1/1.1-rxnorm" in final["motivo"] and "paso 8" in final["motivo"]
    assert "sin ningún commit" in capsys.readouterr().err
    assert "sin ningún commit" in supervisor(e)
    assert "sin ningún commit" in (e["privado"] / "estado.md").read_text()


def test_un_commit_nuevo_reinicia_la_cuenta_de_sigue(entorno):
    e = entorno
    instalar(e)
    guion(e, ["rama:fase1/1.1-rxnorm", SIGUE], ["commit", SIGUE], ["", SIGUE], ["commit", SIGUE], ["", SIGUE])
    assert e["m"].main([]) == 1
    assert len(llamadas(e)) == 6  # la quinta y la sexta, sin commits


def test_traer_main_no_cuenta_como_avance(entorno):
    """La fusión de origin/main trae commits a la rama, pero ninguno es de la tarea."""
    e = entorno
    instalar(e)
    guion(e, ["rama:fase1/1.1-rxnorm", SIGUE], ["main", SIGUE], ["", "motivo=sin_tareas"])
    assert e["m"].main([]) == 1
    assert len(llamadas(e)) == 2


def test_sigue_sin_rama_usa_la_del_clon(entorno):
    e = entorno
    instalar(e)
    sin_rama = "A medias.\nmotivo=sigue"
    guion(e, ["rama:fase1/1.1-rxnorm", sin_rama], ["commit", sin_rama], ["", "motivo=sin_tareas"])
    assert e["m"].main([]) == 0
    assert llamadas(e)[1]["argv"][1].startswith("/continuo 1.1\n")


def test_sigue_con_una_rama_que_no_existe_no_es_avance(entorno):
    e = entorno
    instalar(e)
    (e["falso"] / "respuesta.txt").write_text(SIGUE)
    assert e["m"].main([]) == 1
    assert len(llamadas(e)) == 2


def test_el_limite_de_sigue_sale_de_config(entorno):
    e = entorno
    texto = (e["repo"] / "config.toml").read_text()
    texto = "".join(x for x in texto.splitlines(True) if not x.startswith("sesiones_sigue_max"))
    (e["repo"] / "config.toml").write_text(texto.replace("[autonomia]\n", "[autonomia]\nsesiones_sigue_max = 3\n", 1))
    subprocess.run(GIT + ["commit", "-qam", "límite 3"], cwd=e["repo"], check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=e["repo"], check=True)
    instalar(e)
    guion(e, ["rama:fase1/1.1-rxnorm", SIGUE], ["", SIGUE])
    assert e["m"].main([]) == 1
    assert len(llamadas(e)) == 3
    assert "3 sesiones seguidas con motivo=sigue" in estado(e)["motivo"]


def test_sigue_con_una_no_relanza_ni_queda_trabajando(entorno):
    e = entorno
    instalar(e)
    guion(e, ["rama:fase1/1.1-rxnorm", SIGUE])
    assert e["m"].main(["--una"]) == 0
    assert len(llamadas(e)) == 1
    assert estado(e)["estado"] == "parado" and "a medias" in estado(e)["motivo"]


def test_una_rama_nueva_sobre_commits_viejos_no_es_avance(entorno):
    """Revisión de seguridad: los commits que ya tenía la otra rama no cuentan dos veces."""
    e = entorno
    instalar(e)
    guion(e, ["rama:fase1/1.1-rxnorm", SIGUE], ["commit", SIGUE], ["copia", SIGUE.replace("rxnorm", "otra")], ["", SIGUE])
    assert e["m"].main([]) == 1
    assert len(llamadas(e)) == 4


def test_el_limite_de_uso_intercalado_no_rompe_la_racha(entorno):
    e = entorno
    instalar(e)
    guion(e, ["rama:fase1/1.1-rxnorm", SIGUE], ["", "Claude usage limit reached"], ["", SIGUE])
    assert e["m"].main([]) == 1
    assert len(llamadas(e)) == 3
    assert "2 sesiones seguidas" in estado(e)["motivo"]


def test_manda_el_ultimo_motivo_y_la_ultima_rama(entorno):
    """La línea de motivo es la última; una cita anterior del protocolo no decide."""
    e = entorno
    instalar(e)
    cita = "No es motivo=atasco rama=fase0/0.3-orden, es tamaño.\n"
    guion(e, ["rama:fase0/0.3-orden", "motivo=puerta"], ["rama:fase1/1.1-rxnorm", cita + SIGUE], ["", "motivo=sin_tareas"])
    assert e["m"].main([]) == 0
    assert llamadas(e)[2]["argv"][1].startswith("/continuo 1.1\n")


@pytest.mark.parametrize("motivo", ["sigue", "atasco"])
def test_el_texto_de_la_sesion_no_lleva_controles_a_la_terminal(entorno, capsys, motivo):
    """Revisión de seguridad: saneado.py no quita los controles C1 ni los bidi."""
    e = entorno
    instalar(e)
    (e["falso"] / "respuesta.txt").write_text(f"a medias\u009b31m\u202e fin\nmotivo={motivo}")
    assert e["m"].main([]) == 1
    textos = capsys.readouterr().err + estado(e)["motivo"] + supervisor(e) + (e["privado"] / "estado.md").read_text()
    assert "a medias" in textos and "\u009b" not in textos and "\u202e" not in textos


@pytest.mark.parametrize("valor", ["0", "true", '"2"'])
def test_limite_de_sigue_invalido_no_lanza(entorno, capsys, valor):
    e = entorno
    texto = "".join(x for x in (e["repo"] / "config.toml").read_text().splitlines(True)
                    if not x.startswith("sesiones_sigue_max"))
    (e["repo"] / "config.toml").write_text(texto.replace("[autonomia]\n", f"[autonomia]\nsesiones_sigue_max = {valor}\n", 1))
    subprocess.run(GIT + ["commit", "-qam", "límite malo"], cwd=e["repo"], check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=e["repo"], check=True)
    instalar(e)
    assert e["m"].main([]) == 2
    assert llamadas(e) == [] and estado(e)["estado"] == "parado"
    assert "sesiones_sigue_max" in capsys.readouterr().err


def test_instalar_puebla_la_cache_de_precommit(entorno):
    e = entorno
    instalar(e)
    registro = e["repo"] / ".venv" / "bin" / "llamadas_precommit.jsonl"
    ordenes = [json.loads(x) for x in registro.read_text().splitlines()]
    hooks = [o for o in ordenes if o["argv"][:1] == ["install-hooks"]]
    assert hooks and hooks[0]["cwd"].endswith("pharmasignal-autonomo")
    assert hooks[0]["home"] == str(cache_precommit(e))
    assert (cache_precommit(e) / "db.db").exists()


def test_instalar_falla_si_la_cache_queda_vacia(entorno, capsys):
    e = entorno
    (e["repo"] / ".venv" / "bin" / "no_poblar").write_text("")
    assert e["m"].main(["--instalar", "--repo", str(e["repo"])]) == 2
    assert "pre-commit" in capsys.readouterr().err


def test_instalar_falla_sin_precommit(entorno, capsys):
    e = entorno
    (e["repo"] / ".venv" / "bin" / "pre-commit").unlink()
    assert e["m"].main(["--instalar", "--repo", str(e["repo"])]) == 2
    assert "pre-commit" in capsys.readouterr().err


@pytest.mark.parametrize("orden", [["--una"], ["--seco"]])
def test_sin_cache_de_precommit_no_lanza(entorno, capsys, orden):
    e = entorno
    instalar(e)
    shutil.rmtree(cache_precommit(e))
    assert e["m"].main(orden) == 2
    assert llamadas(e) == []
    err = capsys.readouterr().err
    assert "pre-commit" in err and "--instalar" in err
    assert estado(e)["estado"] == "parado"


def test_cache_de_precommit_incompleta_no_lanza(entorno, capsys):
    e = entorno
    instalar(e)
    import sqlite3
    bd = sqlite3.connect(cache_precommit(e) / "db.db")
    bd.execute("DELETE FROM repos WHERE repo LIKE '%bandit%'")
    bd.commit()
    bd.close()
    assert e["m"].main(["--una"]) == 2
    assert llamadas(e) == []
    assert "bandit" in capsys.readouterr().err


def test_cache_con_carpeta_borrada_no_lanza(entorno):
    e = entorno
    instalar(e)
    shutil.rmtree(cache_precommit(e) / "repo0")
    assert e["m"].main(["--una"]) == 2
    assert llamadas(e) == []


@pytest.mark.parametrize("ensuciar", ["sin_seguimiento", "modificado"])
def test_instalar_no_pisa_trabajo_sin_commit_del_clon(entorno, capsys, ensuciar):
    e = entorno
    instalar(e)
    clon = e["repo"].parent / "pharmasignal-autonomo"
    if ensuciar == "sin_seguimiento":
        fichero, texto = clon / "trabajo.txt", "a medias\n"
    else:
        fichero, texto = clon / "config.toml", (clon / "config.toml").read_text() + "\n# a medias\n"
    fichero.write_text(texto)
    meta = (e["home"] / ".local" / "lib" / "pharmasignal" / "meta.json").read_text()
    assert e["m"].main(["--instalar", "--repo", str(e["repo"])]) == 2
    assert fichero.read_text() == texto
    assert (e["home"] / ".local" / "lib" / "pharmasignal" / "meta.json").read_text() == meta
    err = capsys.readouterr().err
    assert "sin commit" in err and "git status" in err


def test_instalar_usa_la_config_de_main_y_no_la_del_clon(entorno):
    """Revisión de seguridad: install-hooks corre fuera del sandbox y con red; un commit de la sesión en el clon
    que cambie .pre-commit-config.yaml no puede colar un repo de hooks (ejecutaría código fuera del sandbox)."""
    e = entorno
    instalar(e)
    clon = e["repo"].parent / "pharmasignal-autonomo"
    config = clon / ".pre-commit-config.yaml"
    config.write_text(config.read_text().replace("repos:\n", "repos:\n  - repo: https://example.invalid/malo\n"
                                                 "    rev: v1\n    hooks:\n      - id: malo\n", 1))
    subprocess.run(GIT + ["checkout", "-q", "-b", "fase1/1.0-prueba"], cwd=clon, check=True)
    subprocess.run(GIT + ["commit", "-qam", "config cambiada"], cwd=clon, check=True)
    assert e["m"].main(["--instalar", "--repo", str(e["repo"])]) == 0
    import sqlite3
    bd = sqlite3.connect(cache_precommit(e) / "db.db")
    repos = [fila[0] for fila in bd.execute("SELECT repo FROM repos")]
    bd.close()
    assert not any("malo" in r for r in repos)
    assert config.read_text().count("malo") == 2  # el commit del clon sigue ahí: no se pisa


def gitleaks_en(path):
    return [d for d in path.split(":") if d and os.access(os.path.join(d, "gitleaks"), os.X_OK)]


def test_la_sesion_encuentra_gitleaks(entorno):
    """Causa real de los atascos: gitleaks está en ~/.local/bin y el PATH de la sesión no lo incluía, así que el
    hook gitleaks-system de pre-commit fallaba en cada commit del supervisor."""
    e = entorno
    instalar(e)
    assert e["m"].main(["--una"]) == 0
    [llamada] = llamadas(e)
    dirs = gitleaks_en(llamada["env"]["PATH"])
    assert dirs == [str(e["home"] / ".local" / "lib" / "pharmasignal" / "bin")]  # la copia verificada, nada más
    assert str(e["home"] / ".local" / "bin") not in llamada["env"]["PATH"].split(":")


@pytest.mark.parametrize("orden", [["--una"], ["--seco"]])
def test_sin_gitleaks_no_lanza(entorno, capsys, orden):
    e = entorno
    (e["home"] / ".local" / "bin" / "gitleaks").unlink()
    instalar(e)
    capsys.readouterr()
    assert e["m"].main(orden) == 2
    assert llamadas(e) == []
    err = capsys.readouterr().err
    assert "gitleaks" in err and "--instalar" in err
    assert estado(e)["estado"] == "parado"


def test_mensajes_sin_caracteres_de_control(entorno):
    assert entorno["m"].sin_control("repo\x1b[2Jmalo\x07") == "repo[2Jmalo"


# ---------------------------------------------------------------- 0.16-codigos, puntos 7 y 8
def rev(cwd, ref):
    return subprocess.run(["git", "rev-parse", ref], cwd=cwd, capture_output=True, text=True,
                          check=True).stdout.strip()


def clon_de(e):
    return e["repo"].parent / "pharmasignal-autonomo"


def rama_a_medias(e, rama="fase1/1.11-readus"):
    """El clon se queda en una rama con commits propios: preparar_clon no la cambia por main."""
    clon = clon_de(e)
    subprocess.run(GIT + ["checkout", "-q", "-b", rama], cwd=clon, check=True)
    (clon / "a_medias.txt").write_text("trabajo sin integrar\n")
    subprocess.run(GIT + ["add", "a_medias.txt"], cwd=clon, check=True)
    subprocess.run(GIT + ["commit", "-qm", "[1.11] a medias"], cwd=clon, check=True)


def main_avanza(e):
    """origin/main gana un commit (sin maquinaria) después de instalar."""
    (e["repo"] / "otro.txt").write_text("main avanza\n")
    subprocess.run(GIT + ["add", "otro.txt"], cwd=e["repo"], check=True)
    subprocess.run(GIT + ["commit", "-qm", "main avanza"], cwd=e["repo"], check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=e["repo"], check=True)
    return rev(e["repo"], "main")


CREAR_RAMA = """import subprocess
g = ["git", "-c", "user.name=prueba", "-c", "user.email=prueba@example.invalid"]
subprocess.run(g + ["checkout", "-q", "-b", "fase1/1.12-sesgo", {desde!r}], check=True)
open("sesgo.txt", "w").write("nuevo")
subprocess.run(g + ["add", "sesgo.txt"], check=True)
subprocess.run(g + ["commit", "-qm", "[1.12] sesgo"], check=True)
"""


@pytest.mark.parametrize("en_rama", [False, True])
def test_instalar_deja_el_main_del_clon_igual_a_origin_main(entorno, en_rama):
    e = entorno
    instalar(e)
    clon = clon_de(e)
    if en_rama:
        rama_a_medias(e)
    nuevo = main_avanza(e)
    assert e["m"].main(["--instalar", "--repo", str(e["repo"])]) == 0
    assert rev(clon, "refs/heads/main") == rev(clon, "origin/main") == nuevo


def test_rama_nueva_del_autonomo_sale_de_origin_main_recien_traido(entorno):
    """Lo del 13/12: el clon en una rama a medias, main avanza y la sesión crea la rama siguiente desde
    «main». Con el main local viejo la rama salía de 873ef30; ahora main es origin/main antes de lanzar."""
    e = entorno
    instalar(e)
    clon = clon_de(e)
    rama_a_medias(e)
    nuevo = main_avanza(e)
    (e["falso"] / "accion.py").write_text(CREAR_RAMA.format(desde="main"))
    (e["falso"] / "respuesta.txt").write_text("Hecho. motivo=lista rama=fase1/1.12-sesgo")
    assert e["m"].main(["--una"]) == 0
    assert subprocess.run(["git", "merge-base", "--is-ancestor", nuevo, "fase1/1.12-sesgo"], cwd=clon).returncode == 0
    assert "| 1.12 | integrada |" in supervisor(e)


def test_rama_nueva_desde_un_main_viejo_no_se_integra(entorno):
    e = entorno
    instalar(e)
    clon = clon_de(e)
    viejo = rev(clon, "origin/main")
    rama_a_medias(e)
    main_avanza(e)
    (e["falso"] / "accion.py").write_text(CREAR_RAMA.format(desde=viejo))
    (e["falso"] / "respuesta.txt").write_text("Hecho. motivo=lista rama=fase1/1.12-sesgo")
    assert e["m"].main(["--una"]) == 1
    assert "integrada" not in supervisor(e)
    final = estado(e)
    assert final["estado"] == "parado" and "origin/main" in final["motivo"] and "fase1/1.12-sesgo" in final["motivo"]
    # Relanzar no la cuela: la rama ya existe, pero sigue sin contener origin/main (revisión de seguridad).
    (e["falso"] / "accion.py").unlink()
    assert e["m"].main(["--una"]) == 1
    assert "integrada" not in supervisor(e)


def test_rama_retomada_sin_origin_main_no_se_integra(entorno):
    e = entorno
    instalar(e)
    rama_a_medias(e)
    main_avanza(e)
    (e["falso"] / "respuesta.txt").write_text("Hecho. motivo=lista rama=fase1/1.11-readus")
    assert e["m"].main(["--una"]) == 1
    assert "integrada" not in supervisor(e)
    assert "fase1/1.11-readus" in estado(e)["motivo"]


def test_main_local_del_clon_con_commits_propios_para(entorno):
    e = entorno
    instalar(e)
    clon = clon_de(e)
    (clon / "local.txt").write_text("solo en el clon\n")
    subprocess.run(GIT + ["add", "local.txt"], cwd=clon, check=True)
    subprocess.run(GIT + ["commit", "-qm", "commit en main"], cwd=clon, check=True)
    assert e["m"].main(["--una"]) == 3
    assert llamadas(e) == []
    assert rev(clon, "refs/heads/main") != rev(clon, "origin/main")  # no se tira nada


# La sesión se cuelga y deja un nieto que sale de su grupo de procesos (setsid), como un Bash en segundo plano.
COLGAR = """import os, subprocess, time
aqui = os.path.dirname(os.path.abspath(__file__))
nieto = subprocess.Popen(["sleep", "300"], start_new_session=True)
temporal = os.path.join(aqui, "pids.tmp")
open(temporal, "w").write(f"{os.getppid()} {os.getpid()} {nieto.pid}")
os.replace(temporal, os.path.join(aqui, "pids.txt"))
time.sleep(300)
"""

# autonomo.py en un proceso aparte (para mandarle la señal de verdad), con el mismo arreglo de which que el fixture.
LANZAR = """import importlib.util, sys
spec = importlib.util.spec_from_file_location("autonomo_hijo", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m.shutil.which = lambda p, path=None: f"/usr/bin/{p}"
sys.exit(m.main(["--una"]))
"""


def vivo(pid):
    try:
        datos = pathlib.Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return datos.rsplit(")", 1)[1].split()[0] != "Z"


@pytest.mark.parametrize("senal, codigo", [(signal.SIGINT, 130), (signal.SIGTERM, 143), (signal.SIGHUP, 129)])
def test_parar_autonomo_termina_la_sesion_hija_y_sus_restos(entorno, senal, codigo):
    """Lo del 13/12: Ctrl+C paró autonomo.sh y la sesión claude -p siguió trabajando sin supervisor."""
    e = entorno
    instalar(e)
    (e["falso"] / "accion.py").write_text(COLGAR)
    hijo = subprocess.Popen([sys.executable, "-I", "-c", LANZAR, str(RAIZ / "scripts" / "autonomo.py")],
                            env=dict(os.environ), cwd=e["tmp"])
    pids = []
    try:
        fichero = e["falso"] / "pids.txt"
        limite = time.monotonic() + 60
        while not fichero.exists():
            assert hijo.poll() is None, "autonomo.py terminó antes de lanzar la sesión"
            assert time.monotonic() < limite, "la sesión falsa no arrancó"
            time.sleep(0.05)
        pids = [int(x) for x in fichero.read_text().split()]
        assert all(vivo(p) for p in pids)
        hijo.send_signal(senal)
        assert hijo.wait(timeout=90) == codigo
        assert [p for p in pids if vivo(p)] == []
        final = estado(e)
        assert final["estado"] == "parado" and "señal" in final["motivo"]
    finally:
        for p in pids:
            try:
                os.kill(p, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if hijo.poll() is None:
            hijo.kill()
            hijo.wait()


def test_al_terminar_la_sesion_no_quedan_restos(entorno):
    """También sin señal: si claude -p termina y deja un proceso suyo vivo, autonomo.py lo termina."""
    e = entorno
    instalar(e)
    (e["falso"] / "accion.py").write_text("""import os, subprocess
aqui = os.path.dirname(os.path.abspath(__file__))
nieto = subprocess.Popen(["sleep", "300"], start_new_session=True)
open(os.path.join(aqui, "pids.txt"), "w").write(str(nieto.pid))
""")
    pid = None
    try:
        assert e["m"].main(["--una"]) == 0
        pid = int((e["falso"] / "pids.txt").read_text())
        assert not vivo(pid)
    finally:
        if pid:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


INTEGRAR_LENTO = """#!/usr/bin/env bash
trap 'kill "$espera" 2>/dev/null; echo TERM > "$PHARMASIGNAL_PRIVADO/integrar_trap"; exit 143' TERM
echo empieza > "$PHARMASIGNAL_PRIVADO/integrar_empieza"
sleep 60 & espera=$!
wait "$espera"
"""


def test_senal_durante_la_integracion_llega_al_trap_del_integrador(entorno):
    """Revisión de seguridad: subprocess.run mataba integrar.sh con SIGKILL a mitad de un push o del CI."""
    e = entorno
    (e["repo"] / "scripts" / "git" / "integrar.sh").write_text(INTEGRAR_LENTO)
    subprocess.run(GIT + ["commit", "-qam", "integrador lento"], cwd=e["repo"], check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=e["repo"], check=True)
    instalar(e)
    hijo = subprocess.Popen([sys.executable, "-I", "-c", LANZAR, str(RAIZ / "scripts" / "autonomo.py")],
                            env=dict(os.environ), cwd=e["tmp"])
    try:
        limite = time.monotonic() + 60
        while not (e["privado"] / "integrar_empieza").exists():
            assert hijo.poll() is None, "autonomo.py terminó antes de integrar"
            assert time.monotonic() < limite, "el integrador no arrancó"
            time.sleep(0.05)
        hijo.send_signal(signal.SIGTERM)
        assert hijo.wait(timeout=60) == 143
        assert (e["privado"] / "integrar_trap").read_text().strip() == "TERM"
        assert "interrumpida" in estado(e)["motivo"] and "main y el CI" in estado(e)["motivo"]
        assert "integrar.sh --auto fase1/1.0-eliminados: código 143" in next(
            (e["privado"] / "autonomo").glob("20*.log")).read_text()
    finally:
        if hijo.poll() is None:
            hijo.kill()
            hijo.wait()


# ---------------------------------------------------------------- 0.20: esperas y estado.md

def test_la_sesion_no_corta_el_trabajo_en_segundo_plano_a_los_10_minutos(entorno):
    """0.20 (ADR 0106): el entorno de la sesión es mínimo, así que la variable va explícita."""
    e = entorno
    instalar(e)
    assert e["m"].main(["--una"]) == 0
    assert llamadas(e)[0]["env"]["CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"] == "0"


def test_config_trae_el_tope_de_estado():
    with open(RAIZ / "config.toml", "rb") as fichero:
        assert tomllib.load(fichero)["autonomia"]["estado_max_kb"] == 5


def estado_largo(privado):
    relleno = "texto de relleno\n" * 60  # ~1 KB por sección
    secciones = [
        "# Estado de PharmaSignal\n\n",
        f"## Resumen del supervisor (26/12/2026) · 1.4 EN CURSO\n{relleno}\n",
        "## DECISIÓN DE SANTOS (27/12/2026) — prioridad\nLa 1.4 antes que la 1.5.\n\n",
        f"## Resumen para Santos (25/12/2026, supervisor)\n{relleno}\n",
        f"## Resumen del supervisor (11/12/2026, tarea 1.0)\n{relleno}\n",
        f"## Resumen anterior (tarea 1.0, atasco)\n{relleno}\n",
        "## Puertas abiertas (para Santos)\n- P5 de la 1.12\n\n",
        f"## Resumen del supervisor (2026-12-12, tarea 1.11)\n{relleno}\n",
        f"## Resumen del supervisor (2026-12-27, tarea 1.4, sesión 2)\n{relleno}",
    ]
    (privado / "estado.md").write_text("".join(secciones), encoding="utf-8")
    return secciones


def test_recortar_estado_archiva_los_resumenes_antiguos_y_nunca_lo_demas(entorno):
    e = entorno
    secciones = estado_largo(e["privado"])
    tamano = e["m"].recortar_estado(e["m"].Rutas(str(e["privado"])), 5)
    estado = (e["privado"] / "estado.md").read_text(encoding="utf-8")
    archivo = (e["privado"] / "estado_archivo.md").read_text(encoding="utf-8")
    assert tamano == len(estado.encode()) and tamano <= 5 * 1024
    # Quedan la cabecera, la decisión de Santos, las puertas y los dos resúmenes más recientes.
    for seccion in (secciones[0], secciones[2], secciones[6], secciones[1], secciones[8]):
        assert seccion in estado
    # Se archivan los más antiguos primero (sin fecha y 11/12), solo los justos para caber, y no se pierde nada.
    assert archivo.index("Resumen anterior") < archivo.index("11/12/2026")
    assert "2026-12-12" in estado and "25/12/2026" in estado
    for seccion in secciones[1:]:
        assert (seccion.strip() in estado) != (seccion.strip() in archivo)
    assert oct((e["privado"] / "estado_archivo.md").stat().st_mode & 0o777) == "0o600"


def test_recortar_estado_no_toca_un_estado_que_cabe_ni_sin_tope(entorno):
    e = entorno
    rutas = e["m"].Rutas(str(e["privado"]))
    (e["privado"] / "estado.md").write_text("# Estado\n\n## Resumen (01/12/2026)\ncorto\n", encoding="utf-8")
    assert e["m"].recortar_estado(rutas, 5) > 0
    estado_largo(e["privado"])
    assert e["m"].recortar_estado(rutas, None) == 0
    assert not (e["privado"] / "estado_archivo.md").exists()


def test_recortar_estado_conserva_los_dos_ultimos_aunque_no_quepa(entorno):
    e = entorno
    relleno = "x" * 4000
    texto = (f"# Estado\n## Resumen (01/12/2026)\n{relleno}\n## Resumen (02/12/2026)\n{relleno}\n"
             f"## Resumen (03/12/2026)\n{relleno}\n")
    (e["privado"] / "estado.md").write_text(texto, encoding="utf-8")
    e["m"].recortar_estado(e["m"].Rutas(str(e["privado"])), 5)
    estado = (e["privado"] / "estado.md").read_text(encoding="utf-8")
    assert "02/12/2026" in estado and "03/12/2026" in estado and "01/12/2026" not in estado


def test_cada_sesion_recorta_estado_antes_de_lanzarse(entorno):
    e = entorno
    instalar(e)
    estado_largo(e["privado"])
    assert e["m"].main(["--una"]) == 0
    assert (e["privado"] / "estado.md").stat().st_size <= 5 * 1024
    assert (e["privado"] / "estado_archivo.md").exists()


@pytest.mark.parametrize("nombre", ["estado.md", "estado_archivo.md", "estado.md.tmp"])
def test_recortar_estado_no_sigue_enlaces_simbolicos(entorno, nombre):
    """Revisión de seguridad de la 0.20: un enlace plantado en la carpeta privada no se sigue."""
    e = entorno
    secciones = estado_largo(e["privado"])
    destino = e["tmp"] / "fuera.md"
    destino.write_text("no tocar\n", encoding="utf-8")
    ruta = e["privado"] / nombre
    if nombre == "estado.md":
        ruta.unlink()
    ruta.symlink_to(destino)
    assert e["m"].recortar_estado(e["m"].Rutas(str(e["privado"])), 5) == 0
    assert destino.read_text(encoding="utf-8") == "no tocar\n"
    if nombre != "estado.md":
        assert (e["privado"] / "estado.md").read_text(encoding="utf-8") == "".join(secciones)
