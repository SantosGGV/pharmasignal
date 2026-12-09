#!/usr/bin/env python3
"""Hook del modo autónomo (0.16, ADR 0078): respeta la pausa pedida desde la sala.

Con PHARMASIGNAL_AUTONOMO=1 y sala/pausa presente, deniega delegar en otro
agente (PreToolUse de Agent): el supervisor termina el paso en curso, hace
commit, deja el «Estado para retomar» y sale con «motivo=pausa». autonomo.sh
espera entonces a anular_pausa o reanudar. Sin modo autónomo no hace nada.
"""
import json
import os
import sys
import tomllib
from pathlib import Path

AQUI = Path(__file__).resolve().parent


def main():
    if os.environ.get("PHARMASIGNAL_AUTONOMO") != "1":
        return 0
    privado = os.environ.get("PHARMASIGNAL_PRIVADO", "")
    try:
        sys.stdin.read(1_000_000)
        with open(AQUI.parents[1] / "config.toml", "rb") as fichero:
            carpeta = tomllib.load(fichero)["sala"]["carpeta"]
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        carpeta = "sala"
    if not privado or not Path(privado, carpeta, "pausa").exists():
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": ("Pausa pedida desde la sala: no delegues más. Termina el paso en curso, haz "
                                     "commit, deja el «Estado para retomar» y termina con la línea "
                                     "«motivo=pausa»."),
    }}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
