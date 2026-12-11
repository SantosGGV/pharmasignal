"""Visor web del autónomo (0.18): el parche de agents-observe y scripts/visor.sh
mantienen las garantías de la revisión de seguridad (ADR 0086)."""
import re
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PARCHE = RAIZ / "docs" / "visor" / "agents-observe-b3a7238.patch"
VISOR = RAIZ / "scripts" / "visor.sh"
COMMIT = "b3a7238b3913976c10da052f75c73e29ad084c61"


def _bloques(texto):
    """Fichero → líneas añadidas y quitadas del parche."""
    bloques, actual = {}, None
    for linea in texto.splitlines():
        if linea.startswith("diff --git a/"):
            actual = linea.split(" b/")[-1]
            bloques[actual] = {"+": [], "-": []}
        elif actual and linea[:1] in "+-" and not linea.startswith(("+++", "---")):
            bloques[actual][linea[0]].append(linea[1:])
    return bloques


def test_parche_toca_solo_lo_revisado():
    bloques = _bloques(PARCHE.read_text(encoding="utf-8"))
    assert set(bloques) == {
        "Dockerfile", "app/client/vite.config.ts", "app/server/src/transcript-parser/models-pricing.ts",
        "hooks/hooks.json", "hooks/scripts/hook.sh", ".mcp.json",
    }


def test_parche_quita_autoarranque_mcp_y_red():
    texto = PARCHE.read_text(encoding="utf-8")
    bloques = _bloques(texto)
    assert any("hook-autostart" in l for l in bloques["hooks/hooks.json"]["-"])
    assert not any("hook-autostart" in l for l in bloques["hooks/hooks.json"]["+"])
    assert "deleted file mode" in texto.split("diff --git a/.mcp.json")[1]
    assert any("AGENTS_OBSERVE_OFFLINE" in l for l in bloques["app/server/src/transcript-parser/models-pricing.ts"]["+"])
    assert any("__GITHUB_REPO_URL__: JSON.stringify('')" in l for l in bloques["app/client/vite.config.ts"]["+"])
    assert all("npm ci" in l for l in bloques["Dockerfile"]["+"])


def test_hook_local_sin_callbacks_y_datos_privados():
    anadido = "\n".join(_bloques(PARCHE.read_text(encoding="utf-8"))["hooks/scripts/hook.sh"]["+"])
    assert "http://127.0.0.1:4981/api" in anadido
    assert 'AGENTS_OBSERVE_ALLOW_LOCAL_CALLBACKS:-none' in anadido
    assert "$PHARMASIGNAL_PRIVADO/visor" in anadido


def test_parche_sin_rutas_personales():
    texto = PARCHE.read_text(encoding="utf-8") + VISOR.read_text(encoding="utf-8")
    assert not re.search(r"/home/[a-z]|/Users/|/mnt/c/Users", texto)


def test_visor_solo_en_loopback_y_sin_root():
    texto = VISOR.read_text(encoding="utf-8")
    publicaciones = re.findall(r'\s-p\s+"([^"]*:[^"]*)"', texto)
    assert publicaciones and all(p.startswith("127.0.0.1:") for p in publicaciones)
    assert "--network host" not in texto and "--privileged" not in texto
    for opcion in ('--user "$(id -u):$(id -g)"', "--cap-drop ALL", "no-new-privileges",
                   "AGENTS_OBSERVE_SHUTDOWN_DELAY_MS=0", "AGENTS_OBSERVE_ALLOW_DB_RESET=deny",
                   '"$HOME/.claude/projects:/host/.claude/projects:ro"', 'DATOS="$PHARMASIGNAL_PRIVADO/visor"'):
        assert opcion in texto
    assert f'COMMIT="{COMMIT}"' in texto
    assert "docker pull" not in texto


def test_visor_sintaxis_y_uso():
    assert subprocess.run(["bash", "-n", str(VISOR)], check=False).returncode == 0
    salida = subprocess.run(["bash", str(VISOR)], capture_output=True, text=True, check=False,
                            env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "PHARMASIGNAL_PRIVADO": "/nonexistent"})
    assert salida.returncode == 2 and "Uso:" in salida.stderr
