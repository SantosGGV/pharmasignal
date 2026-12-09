#!/usr/bin/env python3
"""Hook del modo autónomo (0.16, ADR 0078): entrega a la sesión las órdenes de la sala.

Solo actúa con PHARMASIGNAL_AUTONOMO=1 (lo pone scripts/autonomo.sh, que lo
registra en sus ajustes; las sesiones interactivas no lo cargan). En SessionStart
y en PostToolUse de Agent, es decir, al arrancar y entre pasos, lee las órdenes
pendientes de sala/cola_ordenes.jsonl con herramientas/sala/cola.py (firma HMAC,
esquema y marcas idempotentes), entrega como contexto las de la sesión
(orden_libre, responder_puerta y siguiente_tarea) y las marca «entregada».
pausar, anular_pausa y reanudar las aplica autonomo.sh y las lleva pausa.py.

El texto entregado no lleva id ni hora, va entre delimitadores y como dato: no
amplía permisos, porque todas las guardas son deterministas y no consultan la
cola. Ante cualquier error no entrega nada y sale con 0 (la orden sigue
pendiente para la siguiente vez).
"""
import json
import os
import sys
import tomllib
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parents[1] / "herramientas" / "sala"))
import cola  # noqa: E402

DE_LA_SESION = ("orden_libre", "responder_puerta", "siguiente_tarea")


def limites():
    with open(AQUI.parents[1] / "config.toml", "rb") as fichero:
        sala = tomllib.load(fichero)["sala"]
    return {k: sala[k] for k in ("orden_libre_max", "opcion_puerta_max", "nota_puerta_max")}


def carpeta_sala():
    privado = os.environ.get("PHARMASIGNAL_PRIVADO", "")
    if not privado or not os.path.isabs(privado) or not os.path.isdir(privado):
        return None
    with open(AQUI.parents[1] / "config.toml", "rb") as fichero:
        return Path(privado, tomllib.load(fichero)["sala"]["carpeta"])


def entregar(carpeta):
    textos = []
    for orden in cola.pendientes(carpeta, limites()):
        if orden["orden"] not in DE_LA_SESION:
            continue
        if cola.marcar(carpeta, orden["id"], "entregada", "Entregada al supervisor como dato"):
            textos.append(cola.para_la_sesion(orden))
    return textos


def main():
    if os.environ.get("PHARMASIGNAL_AUTONOMO") != "1":
        return 0
    try:
        datos = json.loads(sys.stdin.read(1_000_000) or "{}")
        evento = datos.get("hook_event_name", "") if isinstance(datos, dict) else ""
        carpeta = carpeta_sala()
        if carpeta is None or not carpeta.is_dir():
            return 0
        textos = entregar(carpeta)
    except (OSError, ValueError, KeyError, tomllib.TOMLDecodeError):
        return 0
    if not textos:
        return 0
    contexto = "\n\n".join(textos)
    if evento == "SessionStart":
        print(contexto)
    else:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": evento or "PostToolUse",
                                                 "additionalContext": contexto}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
