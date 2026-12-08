"""Pruebas del hook de la sala de control (0.17): saneado, lista privada por huellas, tiempo y fallos.

Cada prueba usa una carpeta privada temporal en PHARMASIGNAL_PRIVADO con una lista
de términos inventada: nunca se toca la carpeta privada de Santos ni su lista.
"""
import datetime
import importlib.util
import json
import os
import pathlib
import random
import shutil
import subprocess
import sys
import time

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
HOOK = RAIZ / ".claude" / "hooks" / "sala_evento.py"
PREPARAR = RAIZ / "herramientas" / "sala" / "preparar_terminos.py"
TERMINO = "Zarzaparrilla Ñandú"


def cargar(nombre, ruta):
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


hook = cargar("sala_evento", HOOK)
preparar = cargar("preparar_terminos", PREPARAR)


@pytest.fixture
def privado(tmp_path, monkeypatch):
    carpeta = tmp_path / "privado"
    carpeta.mkdir()
    (carpeta / "terminos_prohibidos.txt").write_text(f"# comentario\n\n{TERMINO}\notro-termino-falso\n", encoding="utf-8")
    monkeypatch.setenv("PHARMASIGNAL_PRIVADO", str(carpeta))
    subprocess.run([sys.executable, str(PREPARAR)], check=True, capture_output=True, env={**os.environ})
    return carpeta


def lanzar(datos, entorno=None, proyecto=None):
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    if proyecto:
        env["CLAUDE_PROJECT_DIR"] = str(proyecto)
    if entorno is not None:
        env.update(entorno)
    return subprocess.run(["python3", "-I", "-S", str(HOOK)], input=json.dumps(datos), text=True,
                          capture_output=True, env=env, timeout=30)


def lineas(privado):
    ficheros = sorted((privado / "sala").glob("eventos-*.jsonl"))
    return [json.loads(x) for f in ficheros for x in f.read_text(encoding="utf-8").splitlines()]


def evento_bash(orden, **extra):
    return {"hook_event_name": "PreToolUse", "session_id": "abcdef0123456789", "tool_name": "Bash",
            "tool_input": {"command": orden}, "tool_use_id": "toolu_0001", **extra}


# --- Saneado ---------------------------------------------------------------

@pytest.mark.parametrize("secreto", [
    "sk-" + "ant-api03-AbCdEfGhIjKlMnOpQrStUvWxYz012345",
    "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8",
    "github_pat_11ABCDEFG0123456789_abcdefghijklmnop",
    "xox" + "b-123456789012-abcdefghijkl",
    "AKIA" + "IOSFODNN7EXAMPLE",
    "AIza" + "SyA1234567890abcdefghijklmnopqrstuv",
    ".".join(["eyJ" + "hbGciOiJIUzI1NiJ9", "eyJ" + "zdWIiOiJwcnVlYmEifQ", "Ab" + "cdEfghIjklMnop"]),  # JWT falso, por trozos
    "Bearer abcdefghijklmnop0123456789",
    "0123456789abcdef0123456789abcdef0123",
    "QWxhZGRpbjpvcGVuIHNlc2FtZQ9xYzQ1Njc4OTBhYmNkZWZnaGlq",
])
def test_quita_secretos(secreto):
    saneado = hook.sanear(f"curl -H 'x: {secreto}' https://example.org", None)
    assert secreto not in saneado
    assert "<secreto>" in saneado


def test_quita_valores_de_variables_y_correos():
    saneado = hook.sanear("API_KEY=abc123 TOKEN='x y' python run.py --dir=/tmp; mail a@b.org", None)
    assert "abc123" not in saneado and "'x y'" not in saneado and "a@b.org" not in saneado
    assert "API_KEY=<valor>" in saneado and "<correo>" in saneado


def test_quita_rutas_personales(tmp_path):
    casa = os.path.expanduser("~")
    privado = str(tmp_path / "privado")
    # Las rutas se montan por trozos para no dejar rutas personales en lo versionado (0.9).
    otra = "/" + "home" + "/otra_persona/x"
    windows = "/" + "mnt/c/" + "Users" + "/Alguien/Desktop/a.txt"
    texto = f"cat {casa}/.bashrc {otra} {privado}/estado.md {windows} C:\\Users\\Alguien\\b"
    saneado = hook.sanear(texto, privado)
    assert casa not in saneado or casa == "/"
    assert "otra_persona" not in saneado and "Alguien" not in saneado and privado not in saneado
    assert "~/.bashrc" in saneado and "<privado>/estado.md" in saneado


def test_recorta_y_quita_control():
    saneado = hook.sanear("a\x00b\x1bc\n" + "x" * 1000, None)
    assert len(saneado) <= hook.RESUMEN_MAX
    assert not any(ord(c) < 32 for c in saneado)


def test_rutas_largas_no_son_secretos():
    ruta = "herramientas/sala/web/iconos/agentes/ingeniero-datos/estado-pensando.svg"
    assert hook.sanear(ruta, None) == ruta


# --- Lista privada por huellas ---------------------------------------------

def test_termino_descarta_la_linea(privado):
    resultado = lanzar({"hook_event_name": "UserPromptSubmit", "session_id": "s1",
                        "prompt": f"habla de {TERMINO.upper()} ya"})
    assert resultado.returncode == 0 and resultado.stdout == "" and resultado.stderr == ""
    [linea] = lineas(privado)
    assert linea == {"ts": linea["ts"], "evento": "UserPromptSubmit", "resultado": "descartado"}
    contenido = (privado / "sala" / "terminos.sha256").read_text(encoding="ascii")
    assert TERMINO.lower() not in contenido and "zarzaparrilla" not in contenido
    assert oct(os.stat(privado / "sala" / "terminos.sha256").st_mode & 0o777) == "0o600"


def test_misma_semantica_que_grep(privado, tmp_path):
    huellas = hook.cargar_huellas(str(privado))
    azar = random.Random(17)
    trozos = ["zarza", "parrilla", "ñandú", "ÑANDÚ", "Zarzaparrilla ", "otro-termino", "-falso",
              "OTRO-TERMINO-FALSO", "texto", " ", "ñ", "nandu", "Zarzaparrilla Ñandu"]
    cadenas = ["".join(azar.choice(trozos) for _ in range(azar.randint(1, 6))) for _ in range(300)]
    cadenas += [TERMINO, TERMINO.lower(), TERMINO.upper(), f"xx{TERMINO}yy"]
    patrones = tmp_path / "patrones.txt"
    patrones.write_text(f"{TERMINO}\notro-termino-falso\n", encoding="utf-8")
    entrada = tmp_path / "cadenas.txt"
    entrada.write_text("\n".join(cadenas) + "\n", encoding="utf-8")
    grep = subprocess.run(["grep", "-inF", "-f", str(patrones), str(entrada)], capture_output=True, text=True,
                          env={**os.environ, "LC_ALL": "C.UTF-8"})
    por_grep = {int(x.split(":", 1)[0]) - 1 for x in grep.stdout.splitlines()}
    por_hook = {i for i, c in enumerate(cadenas) if hook.contiene_termino(c, huellas)}
    assert por_hook == por_grep
    assert len(por_grep) > 20


def test_sin_huellas_falla_cerrado(tmp_path, monkeypatch):
    carpeta = tmp_path / "privado"
    carpeta.mkdir()
    monkeypatch.setenv("PHARMASIGNAL_PRIVADO", str(carpeta))
    lanzar(evento_bash("ls -la"))
    [linea] = lineas(carpeta)
    assert linea["resumen"] == "" and linea["rama"] == "" and linea["evento"] == "PreToolUse"


def test_huellas_viejas_fallan_cerrado(privado):
    lista = privado / "terminos_prohibidos.txt"
    futuro = time.time() + 60
    os.utime(lista, (futuro, futuro))
    lanzar(evento_bash("ls -la"))
    [linea] = lineas(privado)
    assert linea["resumen"] == ""


# --- Contenido de la línea -------------------------------------------------

def test_linea_completa_de_una_herramienta(privado, tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / ".git" / "HEAD").write_text("ref: refs/heads/fase0/0.17-sala-de-control\n", encoding="utf-8")
    lanzar(evento_bash("pytest tests/ -q", agent_type="calidad", agent_id="a1b2"), proyecto=repo)
    [linea] = lineas(privado)
    assert set(linea) == {"ts", "sesion", "evento", "agente", "agente_id", "herramienta", "resumen",
                          "rama", "tarea", "resultado", "uso_id"}
    assert linea["agente"] == "calidad" and linea["herramienta"] == "Bash"
    assert linea["resumen"] == "pytest tests/ -q" and linea["tarea"] == "0.17"
    assert linea["rama"] == "fase0/0.17-sala-de-control" and linea["resultado"] == "inicio"
    assert linea["sesion"] == "abcdef01" and linea["uso_id"] == "toolu_0001"
    datetime.datetime.fromisoformat(linea["ts"])
    fichero = next((privado / "sala").glob("eventos-*.jsonl"))
    assert oct(os.stat(fichero).st_mode & 0o777) == "0o600"
    assert oct(os.stat(privado / "sala").st_mode & 0o777) == "0o700"


def test_rama_en_un_worktree(tmp_path):
    gitdir = tmp_path / "principal" / ".git" / "worktrees" / "x"
    gitdir.mkdir(parents=True)
    (gitdir / "HEAD").write_text("ref: refs/heads/fase1/1.0-eliminados\n", encoding="utf-8")
    worktree = tmp_path / "wt" / "sub"
    worktree.mkdir(parents=True)
    (tmp_path / "wt" / ".git").write_text(f"gitdir: {gitdir}\n", encoding="utf-8")
    assert hook.rama_de(str(worktree)) == "fase1/1.0-eliminados"


def test_nunca_guarda_contenido_ni_respuesta(privado, tmp_path):
    secreto_contenido = "CONTENIDO-PRIVADO-QUE-NO-SE-GUARDA"
    for evento in ("PreToolUse", "PostToolUse"):
        lanzar({"hook_event_name": evento, "tool_name": "Write", "tool_use_id": "t",
                "tool_input": {"file_path": str(tmp_path / "a.txt"), "content": secreto_contenido},
                "tool_response": {"filePath": "a", "content": secreto_contenido}}, proyecto=tmp_path)
    texto = "".join((privado / "sala").glob("eventos-*.jsonl").__next__().read_text(encoding="utf-8"))
    assert secreto_contenido not in texto
    assert [x["resumen"] for x in lineas(privado)] == ["a.txt", "a.txt"]


@pytest.mark.parametrize("datos, esperado", [
    ({"hook_event_name": "PostToolUse", "tool_response": "Error: no existe"}, "error"),
    ({"hook_event_name": "PostToolUse", "tool_response": {"stdout": "x"}}, "ok"),
    ({"hook_event_name": "PostToolUseFailure"}, "error"),
    ({"hook_event_name": "Notification", "notification_type": "permission_prompt"}, "permiso"),
    ({"hook_event_name": "Stop", "last_assistant_message": "## Cierre de la tarea 0.17\n..."}, "cierre"),
    ({"hook_event_name": "SubagentStop", "last_assistant_message": "hecho"}, "fin"),
    ({"hook_event_name": "PreCompact", "trigger": "auto"}, "auto"),
])
def test_resultados(datos, esperado):
    assert hook.resultado_de(datos["hook_event_name"], datos) == esperado


def test_webfetch_solo_dominio():
    resumen = hook.resumen_herramienta("WebFetch", {"url": "https://user:pw@api.fda.gov/x?q=secreto"}, "")
    assert resumen == "api.fda.gov"


# --- Fallos y tiempo ---------------------------------------------------------

def test_sin_variable_sale_con_cero():
    resultado = lanzar(evento_bash("ls"), entorno={"PHARMASIGNAL_PRIVADO": ""})
    assert resultado.returncode == 0 and resultado.stdout == "" and resultado.stderr == ""


def test_fallo_de_escritura_no_bloquea(privado):
    sala = privado / "sala"
    for f in sala.glob("eventos-*"):
        f.unlink()
    os.chmod(sala, 0o500)
    try:
        resultado = lanzar(evento_bash("ls"))
    finally:
        os.chmod(sala, 0o700)
    assert resultado.returncode == 0 and resultado.stdout == "" and resultado.stderr == ""


def test_entrada_rota_no_bloquea(privado):
    resultado = subprocess.run(["python3", "-I", "-S", str(HOOK)], input="{no es json", text=True,
                               capture_output=True, timeout=30)
    assert resultado.returncode == 0 and resultado.stderr == ""


def test_menos_de_10_ms_por_evento(privado):
    huellas_cargadas = None
    tiempos = []
    orden = "python src/lanzador.py --solo ingesta --confirmar && git log --oneline -5 | head " * 3
    for i in range(200):
        inicio = time.perf_counter()
        huellas_cargadas = hook.cargar_huellas(str(privado))
        ahora = datetime.datetime.now().astimezone()
        linea = hook.construir(evento_bash(orden[:400] + str(i)), str(privado), huellas_cargadas, ahora)
        hook.escribir(str(privado), linea, ahora)
        tiempos.append(time.perf_counter() - inicio)
    tiempos.sort()
    p95 = tiempos[int(len(tiempos) * 0.95)]
    assert huellas_cargadas is not None
    assert p95 < 0.010, f"p95 {p95 * 1000:.2f} ms"


def test_el_hook_solo_importa_la_biblioteca_estandar():
    texto = HOOK.read_text(encoding="utf-8")
    importados = {linea.split()[1].split(".")[0] for linea in texto.splitlines()
                  if linea.startswith(("import ", "from "))}
    assert importados <= {"datetime", "hashlib", "json", "os", "re", "sys", "unicodedata"}
    assert shutil.which("python3")


# --- Declaración en .claude/settings.json ------------------------------------

EVENTOS_SALA = ["PreToolUse", "PostToolUse", "PostToolUseFailure", "SessionStart", "SessionEnd", "Stop",
                "UserPromptSubmit", "SubagentStart", "SubagentStop", "Notification", "PreCompact", "PostCompact"]


def test_settings_declara_la_sala_en_todos_los_eventos():
    ajustes = json.loads((RAIZ / ".claude" / "settings.json").read_text(encoding="utf-8"))
    for evento in EVENTOS_SALA:
        bloques = [b for b in ajustes["hooks"][evento]
                   if any("sala_evento.py" in h["command"] for h in b["hooks"])]
        assert len(bloques) == 1, evento
        [manejador] = bloques[0]["hooks"]
        assert manejador["async"] is True and manejador["command"].startswith("python3 -I -S ")
        if evento.endswith(("ToolUse", "ToolUseFailure")):
            assert bloques[0]["matcher"] == "*"
        # Bloque nuevo al final: los que ya existían siguen delante.
        assert ajustes["hooks"][evento][-1] is bloques[0]


def test_settings_niega_la_clave_y_las_huellas():
    deny = json.loads((RAIZ / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]["deny"]
    for fichero in ("clave", "terminos.sha256"):
        for operacion in ("Read", "Edit", "Write"):
            assert f"{operacion}(~/pharmasignal_privado/sala/{fichero})" in deny


def test_constantes_espejo_de_config():
    sys.path.insert(0, str(RAIZ))
    from src import config
    assert hook.CARPETA == config.SALA_CARPETA
    assert hook.RESUMEN_MAX == config.SALA_RESUMEN_MAX
    assert config.SALA_HOST == "127.0.0.1"



# --- Revisión de seguridad intermedia (0.17) -----------------------------------

# Credenciales falsas montadas por trozos para que gitleaks no las tome por reales.
FALSA = "hun" + "ter2x"
FALSA_LARGA = "abcd1234" + "efgh5678"


@pytest.mark.parametrize("orden, secreto", [
    ("curl -d '{\"tok" + f"en\":\"{FALSA_LARGA}\"}}' https://example.org", FALSA_LARGA),
    ("echo '{\"pass" + f"word\": \"{FALSA}\"}}'", FALSA),
    ("curl --us" + f"er bob:{FALSA} https://example.org", FALSA),
    (f"sshpass -p {FALSA} ssh maquina", FALSA),
    (f"mysql -u root -p{FALSA} base", FALSA),
    (f"aws configure --secret-key {FALSA}", FALSA),
    ("curl -H 'X-Auth-To" + f"ken: {FALSA}' https://example.org", FALSA),
    ("curl -H 'Authori" + f"zation: {FALSA}' https://example.org", FALSA),
    ("curl -H 'Authori" + f"zation: Token {FALSA}' https://example.org", FALSA),
    ("psql postgres://u:" + f"{FALSA}@host/db", FALSA),
    (f"docker login -u yo -p {FALSA} registro", FALSA),
])
def test_quita_credenciales_en_ordenes(orden, secreto):
    assert secreto not in hook.sanear(orden, None)


def test_secreto_largo_no_se_parte():
    token = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    for relleno in (140, 150, 158, 300):
        saneado = hook.sanear("x" * relleno + " " + token + " tok" + f"en={FALSA_LARGA}", None, 1000)
        assert token not in saneado and FALSA_LARGA not in saneado
        assert token[:12] not in saneado


def test_termino_en_el_corte_no_deja_su_comienzo(privado):
    resultado = lanzar({"hook_event_name": "UserPromptSubmit", "prompt": "a" * 155 + " " + TERMINO})
    assert resultado.returncode == 0
    [linea] = lineas(privado)
    assert linea["resultado"] == "descartado"
