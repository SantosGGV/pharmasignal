"""Pruebas del hook rendimiento.py (0.20, ADR 0106): esperas a ciegas y encargos sin especialidad."""
import json
import os
import pathlib
import subprocess
import sys

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
HOOK = RAIZ / ".claude" / "hooks" / "rendimiento.py"


def decidir(herramienta, datos, **variables):
    entorno = {k: v for k, v in os.environ.items() if k != "PHARMASIGNAL_AUTONOMO"}
    entorno.update(variables)
    resultado = subprocess.run([sys.executable, "-I", str(HOOK)], capture_output=True, text=True, env=entorno,
                               input=json.dumps({"tool_name": herramienta, "tool_input": datos, "cwd": str(RAIZ)}))
    assert resultado.returncode == 0, resultado.stderr
    if not resultado.stdout.strip():
        return "ok"
    salida = json.loads(resultado.stdout)["hookSpecificOutput"]
    assert salida["hookEventName"] == "PreToolUse"
    return salida["permissionDecision"]


@pytest.mark.parametrize("orden", [
    "sleep 600; echo hecho",
    "sleep 300 && tail -5 outputs/logs/x.log",
    "echo a; sleep 10m",
    "sleep $ESPERA",
    "timeout 60 sleep 30",
    "until grep -q rc= x.log; do sleep 10; done",
    "while true; do sleep 60; done",
    "bash -c 'sleep 600; echo hecho'",
    "cd /tmp && sleep 120 && ls",
])
def test_deniega_las_esperas_a_ciegas(orden):
    assert decidir("Bash", {"command": orden}) == "deny"


@pytest.mark.parametrize("orden", [
    "sleep 2; ls",
    "timeout 900 bash -c 'until grep -q rc= x.log; do sleep 10; done'",
    "timeout 600 bash -c 'while kill -0 123; do sleep 5; done'; echo rc=$?",
    "for i in $(seq 30); do grep -q x f && break; sleep 10; done",
    "python -c 'import time; time.sleep(600)'",
    "echo sleep 600",
    "git log --grep 'sleep 600'",
    "cat <<FIN\nsleep 600\nFIN",
    "pytest tests/ -q  # sleep 600",
    "pytest tests/ -q",
])
def test_deja_las_esperas_con_tope_y_lo_que_no_es_esperar(orden):
    assert decidir("Bash", {"command": orden}) == "ok"


def test_el_motivo_explica_que_hacer():
    entorno = dict(os.environ)
    resultado = subprocess.run([sys.executable, "-I", str(HOOK)], capture_output=True, text=True, env=entorno,
                               input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "sleep 600"}}))
    motivo = json.loads(resultado.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    assert "run_in_background" in motivo and "timeout" in motivo


@pytest.mark.parametrize("herramienta", ["Agent", "Task"])
def test_deniega_el_encargo_sin_especialidad(herramienta):
    assert decidir(herramienta, {"prompt": "haz esto"}) == "deny"
    assert decidir(herramienta, {"prompt": "haz esto", "subagent_type": "  "}) == "deny"


def test_fuera_del_modo_autonomo_vale_cualquier_especialidad():
    assert decidir("Agent", {"prompt": "busca", "subagent_type": "Explore"}) == "ok"
    assert decidir("Agent", {"prompt": "x", "subagent_type": "calidad"}) == "ok"


def test_en_modo_autonomo_solo_agentes_del_equipo():
    variables = {"PHARMASIGNAL_AUTONOMO": "1", "CLAUDE_PROJECT_DIR": str(RAIZ)}
    assert decidir("Agent", {"prompt": "x", "subagent_type": "calidad"}, **variables) == "ok"
    assert decidir("Agent", {"prompt": "x", "subagent_type": "general-purpose"}, **variables) == "deny"
    assert decidir("Agent", {"prompt": "x", "subagent_type": "Explore"}, **variables) == "deny"


@pytest.mark.parametrize("entrada", ["", "no es json", "[]", json.dumps({"tool_name": "Bash", "tool_input": "x"}),
                                     json.dumps({"tool_name": "Read", "tool_input": {"file_path": "/x"}}),
                                     json.dumps({"tool_name": "Bash", "tool_input": {"command": "echo 'sin cerrar"}})])
def test_lo_que_no_entiende_lo_deja_pasar(entrada):
    resultado = subprocess.run([sys.executable, "-I", str(HOOK)], input=entrada, capture_output=True, text=True)
    assert resultado.returncode == 0 and resultado.stdout == ""


def test_esta_en_los_ajustes_para_bash_y_agent():
    ajustes = json.loads((RAIZ / ".claude" / "settings.json").read_text(encoding="utf-8"))
    bloques = [b for b in ajustes["hooks"]["PreToolUse"]
               if any("rendimiento.py" in h.get("command", "") for h in b["hooks"])]
    assert len(bloques) == 1 and set(bloques[0]["matcher"].split("|")) == {"Bash", "Agent", "Task"}


def test_el_supervisor_solo_puede_encargar_a_agentes_del_equipo():
    texto = (RAIZ / ".claude" / "agents" / "supervisor.md").read_text(encoding="utf-8")
    tools = next(l for l in texto.splitlines() if l.startswith("tools:"))
    permitidos = set(tools.split("Agent(")[1].split(")")[0].replace(" ", "").split(","))
    equipo = {p.stem for p in (RAIZ / ".claude" / "agents").glob("*.md")} - {"supervisor"}
    assert permitidos == equipo


def test_modelos_y_esfuerzos_de_la_0_20():
    def cabecera(nombre):
        texto = (RAIZ / ".claude" / "agents" / f"{nombre}.md").read_text(encoding="utf-8")
        return dict(l.split(": ", 1) for l in texto.split("---")[1].strip().splitlines() if ": " in l and
                    not l.startswith(" "))
    assert cabecera("estadistico")["model"] == "sonnet" and cabecera("estadistico")["effort"] == "high"
    for nombre in ("arquitecto", "cientifico"):
        assert cabecera(nombre)["model"] == "opus" and cabecera(nombre)["effort"] == "high"
    assert cabecera("metodo")["model"] == "opus"
