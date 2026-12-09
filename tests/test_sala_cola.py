"""Pruebas de los hooks del modo autónomo que leen la cola de la sala (0.16): ordenes_sala.py y pausa.py."""
import json
import os
import pathlib
import subprocess
import sys

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
HOOKS = RAIZ / ".claude" / "hooks"
sys.path.insert(0, str(RAIZ / "herramientas" / "sala"))
import cola  # noqa: E402

CLAVE = b"c" * 40


@pytest.fixture
def privado(tmp_path):
    (tmp_path / "sala").mkdir()
    (tmp_path / "sala" / "clave").write_bytes(CLAVE)
    return tmp_path


def poner(privado, orden, args=None, ident=None, clave=CLAVE):
    entrada = {"v": 2, "id": ident or f"id-{orden}", "ts": "2026-12-08T03:00:00+01:00", "origen": "web",
               "orden": orden, "args": args or {}}
    entrada = cola.firmar(entrada, clave)
    with open(privado / "sala" / "cola_ordenes.jsonl", "a") as f:
        f.write(json.dumps(entrada) + "\n")


def hook(nombre, privado, evento, autonomo=True):
    entorno = {k: v for k, v in os.environ.items() if k != "PHARMASIGNAL_AUTONOMO"}
    entorno["PHARMASIGNAL_PRIVADO"] = str(privado)
    if autonomo:
        entorno["PHARMASIGNAL_AUTONOMO"] = "1"
    r = subprocess.run(["python3", "-I", str(HOOKS / nombre)], input=json.dumps({"hook_event_name": evento}),
                       capture_output=True, text=True, env=entorno)
    assert r.returncode == 0, r.stderr
    return r.stdout


def marcas(privado):
    ruta = privado / "sala" / "ordenes_hechas.jsonl"
    return [json.loads(x) for x in ruta.read_text().splitlines()] if ruta.exists() else []


def test_entrega_entre_pasos_y_una_sola_vez(privado):
    poner(privado, "orden_libre", {"texto": "Prioriza la 1.1"})
    poner(privado, "reanudar")
    salida = json.loads(hook("ordenes_sala.py", privado, "PostToolUse"))["hookSpecificOutput"]
    assert salida["hookEventName"] == "PostToolUse"
    assert "<<<ORDEN\nPrioriza la 1.1\nORDEN>>>" in salida["additionalContext"]
    assert "id-orden_libre" not in salida["additionalContext"] and "03:00" not in salida["additionalContext"]
    assert [(m["id"], m["resultado"]) for m in marcas(privado)] == [("id-orden_libre", "entregada")]
    assert hook("ordenes_sala.py", privado, "PostToolUse") == ""  # idempotente; reanudar es de autonomo.sh


def test_al_arrancar_es_texto_plano(privado):
    poner(privado, "siguiente_tarea", {"tarea": "1.1"})
    salida = hook("ordenes_sala.py", privado, "SessionStart")
    assert salida.startswith("Santos pide pasar a la tarea 1.1")


def test_sin_modo_autonomo_no_hace_nada(privado):
    poner(privado, "orden_libre", {"texto": "x"})
    assert hook("ordenes_sala.py", privado, "PostToolUse", autonomo=False) == ""
    assert marcas(privado) == []


def test_firma_falsa_no_se_entrega(privado):
    poner(privado, "orden_libre", {"texto": "falsa"}, clave=b"otra" * 10)
    assert hook("ordenes_sala.py", privado, "PostToolUse") == ""
    assert marcas(privado)[0]["resultado"] == "rechazada"


def test_esquema_invalido_se_rechaza(privado):
    poner(privado, "orden_libre", {"texto": "dos\nlíneas"})
    poner(privado, "siguiente_tarea", {"tarea": "x; rm"}, ident="mala")
    assert hook("ordenes_sala.py", privado, "PostToolUse") == ""
    assert {m["resultado"] for m in marcas(privado)} == {"rechazada"}


def test_cola_corrupta(privado):
    (privado / "sala" / "cola_ordenes.jsonl").write_text("no json\n[1]\n" + "x" * 10000 + "\n")
    poner(privado, "orden_libre", {"texto": "buena"})
    assert "buena" in hook("ordenes_sala.py", privado, "PostToolUse")


def test_pausa_deniega_delegar(privado):
    assert hook("pausa.py", privado, "PreToolUse") == ""
    (privado / "sala" / "pausa").write_text("{}")
    salida = json.loads(hook("pausa.py", privado, "PreToolUse"))["hookSpecificOutput"]
    assert salida["permissionDecision"] == "deny" and "motivo=pausa" in salida["permissionDecisionReason"]
    assert hook("pausa.py", privado, "PreToolUse", autonomo=False) == ""
