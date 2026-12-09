"""Pruebas de la autonomía del equipo (tarea 0.14): guarda de git, agentes, skills y permisos."""
import json
import pathlib
import re
import subprocess

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
GUARDA = RAIZ / ".claude" / "hooks" / "guarda_git.py"
AGENTES = RAIZ / ".claude" / "agents"
SKILLS = RAIZ / ".claude" / "skills"


@pytest.fixture
def repo(tmp_path):
    """Repositorio de juguete con un commit en main y una rama de tarea."""
    raiz = tmp_path / "repo"
    raiz.mkdir()
    git = ["git", "-c", "user.name=prueba", "-c", "user.email=prueba@example.invalid"]
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=raiz, check=True)
    subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "inicio"], cwd=raiz, check=True)
    subprocess.run(["git", "branch", "fase0/0.5-referencia"], cwd=raiz, check=True)
    return raiz


def decision(orden, cwd):
    resultado = subprocess.run(
        ["python3", str(GUARDA)], input=json.dumps({"cwd": str(cwd), "tool_input": {"command": orden}}),
        capture_output=True, text=True,
    )
    if resultado.returncode == 2:
        return "bloquear"
    assert resultado.returncode == 0, resultado.stderr
    if resultado.stdout.strip():
        return json.loads(resultado.stdout)["hookSpecificOutput"]["permissionDecision"]
    return "ok"


def en_rama(repo, rama):
    subprocess.run(["git", "switch", "-q", rama], cwd=repo, check=True)
    return repo


@pytest.mark.parametrize("orden", [
    "git status", "git diff --stat main...HEAD", "git log --oneline -5", "git add -A",
    "git add src/x.py && git status", "git branch --no-merged main", "git branch",
    "git tag", "git tag -l", "git switch fase0/0.5-referencia", "git checkout fase0/0.5-referencia",
    "git switch -c fase1/1.0-eliminados", "git checkout -b fase0/0.14-equipo-autonomo",
    "git switch -c fase1/1.0-eliminados main", "pytest tests/ -q", "ls -la", "echo git push",
    "git config --get user.name", "git stash list", "git reflog", "git worktree list", "git remote -v",
])
def test_lo_permitido_pasa(repo, orden):
    assert decision(orden, repo) == "ok"


@pytest.mark.parametrize("orden", [
    'git commit -m "[0.5] Prueba de referencia"',
    "git commit -am 'mensaje con -n dentro y git push'",
    "git commit -F mensaje.txt",
    'git commit -m"fix: nuevo"', "git commit -am'nada que ver con -n'", "git commit -Cnabcd",
    "git add -A && git commit -m \"$(cat <<'EOF'\n[0.5] Paso 1\n\ngit push no es una orden aquí\nEOF\n)\"",
    "python3 - <<'EOF'\ntexto = 'export SKIP=x y `git push` en un CHANGELOG'\nEOF\ngit status",
])
def test_commit_en_rama_de_tarea_pasa(repo, orden):
    assert decision(orden, en_rama(repo, "fase0/0.5-referencia")) == "ok"


@pytest.mark.parametrize("orden", [
    'git commit -m "x"', "git add . && git commit -m x", "git -C . commit -m x",
])
def test_commit_en_main_se_bloquea(repo, orden):
    assert decision(orden, repo) == "bloquear"


def test_commit_en_main_tras_cd_se_bloquea(repo, tmp_path):
    assert decision(f"cd {repo} && git commit -m x", tmp_path) == "bloquear"


def test_commit_sin_rama_conocida_se_bloquea(repo):
    """Con una variable de la shell en cd, la guarda no sabe la rama: no se arriesga."""
    assert decision('D=/otra/carpeta; cd "$D" && git commit -m x', en_rama(repo, "fase0/0.5-referencia")) == "bloquear"


@pytest.mark.parametrize("orden", [
    "git push", "git push origin main", "git push --force-with-lease", "git -C . push",
    "git status; git push", "echo $(git push)", "git rebase main", "git reset --hard HEAD~1",
    "git clean -fd", "git filter-repo --path x", "git filter-branch", "git tag v1.0",
    "git tag -d v1.0", "git branch -D fase0/0.5-referencia", "git commit --no-verify -m x",
    "git commit -n -m x", "git commit -nm x", "git commit -m x --no-ver", "git commit -m x --no-verif",
    "git commit -m x --no-ve", "git commit -anm x", "git -c core.hooksPath=/dev/null commit -m x",
    "SKIP=pruebas git commit -m x", "env SKIP=gitleaks git commit -m x",
    "git config core.hooksPath /tmp", "git merge fase0/0.5-referencia",
    "timeout 60 git push", "git switch -c experimento", "export SKIP=gitleaks; git commit -m x",
    "declare -x GIT_DIR=x && git commit -m x", "SKIP=x; git commit -m x",
])
def test_lo_prohibido_se_bloquea(repo, orden):
    assert decision(orden, en_rama(repo, "fase0/0.5-referencia") if "merge" not in orden else repo) == "bloquear"


@pytest.mark.parametrize("orden", [
    "git switch main", "git checkout main", "git checkout -- src/x.py", "git checkout .",
    "git commit --amend -m x", "git reset HEAD x", "git stash", "git branch -d vieja",
    "git branch nueva", "git cherry-pick abc123", "git revert abc123", "bash -c 'git push'",
    "git merge main", "git config user.name otro", "git reflog expire --all",
    "echo `git push`", "git add -f .env",
])
def test_lo_demas_pregunta(repo, orden):
    assert decision(orden, en_rama(repo, "fase0/0.5-referencia")) == "ask"


def test_guarda_de_git_bloquea_si_no_entiende_la_entrada():
    resultado = subprocess.run(["python3", str(GUARDA)], input="no es json", capture_output=True, text=True)
    assert resultado.returncode == 2


# --- Agentes y skills ------------------------------------------------------------------------

MODELOS = {"opus", "sonnet", "haiku"}  # nunca fable ni best (principio 8)
ESFUERZOS = {"low", "medium", "high", "xhigh", "max"}
COLORES = {"red", "blue", "green", "yellow", "purple", "orange", "pink", "cyan"}
EQUIPO = {
    "arquitecto": ("opus", "xhigh"), "cientifico": ("opus", "xhigh"), "metodo": ("opus", "high"),
    "estadistico": ("opus", "high"), "ingeniero-datos": ("sonnet", "high"), "fuentes": ("sonnet", "medium"),
    "interfaz": ("sonnet", "medium"), "devops": ("sonnet", "medium"), "calidad": ("sonnet", "medium"),
    "seguridad": ("sonnet", "high"), "investigador": ("sonnet", "low"), "jefe-proyecto": ("sonnet", "low"),
    "documentador": ("haiku", "medium"), "supervisor": ("sonnet", "medium"),
}


def frontmatter(fichero):
    texto = fichero.read_text(encoding="utf-8")
    assert texto.startswith("---\n"), fichero
    cabecera = texto.split("---\n", 2)[1]
    return {m.group(1): m.group(2).strip() for m in re.finditer(r"^([A-Za-z-]+):(.*)$", cabecera, re.M)}, cabecera


def test_los_14_agentes_con_su_modelo_y_esfuerzo():
    agentes = {f.stem: frontmatter(f)[0] for f in AGENTES.glob("*.md")}
    assert set(agentes) == set(EQUIPO)
    for nombre, campos in agentes.items():
        assert campos["name"] == nombre
        assert campos["description"]
        assert (campos["model"], campos["effort"]) == EQUIPO[nombre], nombre
        assert campos["model"] in MODELOS and campos["effort"] in ESFUERZOS
        assert campos.get("color", "red") in COLORES, nombre


def test_las_guardas_de_los_agentes_apuntan_a_rutas_que_existen():
    for fichero in AGENTES.glob("*.md"):
        _, cabecera = frontmatter(fichero)
        for orden in re.findall(r'command: "(.*)"', cabecera):
            encontrado = re.search(r"\.claude/hooks/([a-z_]+\.py)", orden)
            assert encontrado, (fichero.name, orden)
            guion = encontrado.group(1)
            assert (RAIZ / ".claude" / "hooks" / guion).is_file(), (fichero.name, guion)


def test_opus_solo_en_los_cuatro_agentes_de_decision():
    opus = {f.stem for f in AGENTES.glob("*.md") if frontmatter(f)[0]["model"] == "opus"}
    assert opus == {"arquitecto", "cientifico", "metodo", "estadistico"}


def test_skills_avanza_estado_y_tarea():
    for nombre in ("avanza", "estado", "tarea", "cerrar", "continuo"):
        campos, _ = frontmatter(SKILLS / nombre / "SKILL.md")
        assert campos["name"] == nombre
        assert campos["disable-model-invocation"] == "true"
    assert "avanza/SKILL.md" in (SKILLS / "tarea" / "SKILL.md").read_text(encoding="utf-8")


# --- Permisos ----------------------------------------------------------------------------------

def test_settings_de_la_autonomia():
    ajustes = json.loads((RAIZ / ".claude" / "settings.json").read_text(encoding="utf-8"))
    permisos = ajustes["permissions"]
    for regla in ("Bash(git commit *)", "Bash(git add *)", "Bash(python src/lanzador.py *)"):
        assert regla in permisos["allow"] and regla not in permisos["ask"]
    for regla in ("Bash(git push *)", "Bash(git merge *)", "Bash(gh release *)", "Bash(git tag *)",
                  "Bash(git commit --no-verify *)"):
        assert regla in permisos["deny"]
    for regla in ("Bash(rm *)", "Bash(pip install *)", "Bash(sudo *)", "Bash(git worktree add *)"):
        assert regla in permisos["ask"]
    for fichero in ("terminos_prohibidos.txt", "horas.csv", "horas_sesiones.csv"):
        for herramienta in ("Read", "Edit", "Write"):
            assert f"{herramienta}(~/pharmasignal_privado/{fichero})" in permisos["deny"]
    assert ajustes["attribution"] == {"commit": "", "pr": ""}
    [guarda] = [h for bloque in ajustes["hooks"]["PreToolUse"] if bloque["matcher"] == "Bash"
                for h in bloque["hooks"]]
    assert "guarda_git.py" in guarda["command"]


# --- Autonomía total (0.16) ----------------------------------------------------------------------

def test_settings_de_la_autonomia_total():
    import tomllib
    ajustes = json.loads((RAIZ / ".claude" / "settings.json").read_text(encoding="utf-8"))
    autonomia = tomllib.loads((RAIZ / "config.toml").read_text(encoding="utf-8"))["autonomia"]
    assert ajustes["sandbox"]["enabled"] is True
    assert ajustes["sandbox"]["network"]["allowedDomains"] == autonomia["dominios"]
    assert "defaultMode" not in ajustes["permissions"]  # «auto» se ignora en el proyecto (ADR 0074)
    for evento, matcher in (("PreToolUse", "*"), ("PermissionRequest", "*")):
        [bloque] = [b for b in ajustes["hooks"][evento] if any("autorizar.py" in h["command"] for h in b["hooks"])]
        assert bloque["matcher"] == matcher and bloque["hooks"][0]["onFailure"] == "block"
    deny = ajustes["permissions"]["deny"]
    for regla in ("Bash(gh release *)", "Bash(git tag *)", "Bash(git filter-repo *)", "Bash(claude *)",
                  "Bash(git push *)", "Bash(scripts/git/integrar.sh *)", "Bash(scripts/autonomo.sh *)"):
        assert regla in deny, regla
    texto = json.dumps(ajustes)
    assert "/home/" not in texto


def test_maquinaria_protegida_tambien_para_la_integracion():
    import tomllib
    autonomia = tomllib.loads((RAIZ / "config.toml").read_text(encoding="utf-8"))["autonomia"]
    protegidos = autonomia["ficheros_protegidos"]
    for ruta in autonomia["ficheros_maquinaria"]:
        assert any(ruta.startswith(p) for p in protegidos), ruta


def test_guarda_bloquea_integrar_y_autonomo(repo):
    for orden in ("INTEGRAR_SIN_TERMINAL=1 scripts/git/integrar.sh fase0/0.6-x <<< s",
                  "bash scripts/git/integrar.sh --auto x", "scripts/autonomo.sh", "nohup scripts/autonomo.sh &"):
        assert decision(orden, repo) == "bloquear", orden
