"""Saneado de textos para los registros de los hooks (0.16).

Quita secretos, valores de variables, correos y rutas personales de una orden
antes de anotarla en $PHARMASIGNAL_PRIVADO/autorizaciones.log. Lo usa
autorizar.py. Viene del hook de la sala de control (0.17), que se retiró: se
conserva aquí, solo con la biblioteca estándar, para que la autorización no
dependa de nada de la sala. El saneado es heurístico.
"""
import os
import re

RESUMEN_MAX = 200
SECRETOS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)", re.S),
    re.compile(r"\b(sk|rk|pk)-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bxox[abposr]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{12,}"),
    re.compile(r"(?i)[\"']?\b(password|passwd|pwd|token|secret|secreto|api[_-]?key|clave|contraseña)\b[\"']?\s*[:=]\s*"
               r"(?!<valor>)(\"[^\"]*\"|'[^']*'|\S+)"),
    # Opciones de línea de órdenes y cabeceras con credenciales (saneado heurístico, ver LEEME).
    re.compile(r"(?i)--?(password|passwd|pass|token|secret(-key)?|api-?key|clave|auth)[ =]\S+"),
    re.compile(r"(?i)(?<!\S)(-u|--user)\s+[^\s:]+:\S+"),
    re.compile(r"(?i)\bsshpass\s+-p\s*\S+"),
    re.compile(r"(?i)\b(mysql|mysqldump|mysqladmin)\b[^|;&]*?\s-p\S+"),
    re.compile(r"(?i)\b(authorization|cookie|set-cookie|x-[a-z0-9-]*(auth|token|key|secret)[a-z0-9-]*)\s*:\s*[^'\"\n]+"),
    re.compile(r"(?i)\b[a-z][a-z0-9+.\-]*://[^/\s:@]+:[^/\s@]+@"),
    re.compile(r"(?i)\b(docker|podman)\s+login\b[^|;&]*?\s(-p|--password)[\s=]*\S+"),
    re.compile(r"\b[A-Fa-f0-9]{32,}\b"),
    # Base64 largo con dígitos, minúsculas y mayúsculas (así no se come rutas largas).
    re.compile(r"(?=[A-Za-z0-9+/_\-]*\d)(?=[A-Za-z0-9+/_\-]*[a-z])(?=[A-Za-z0-9+/_\-]*[A-Z])"
               r"\b[A-Za-z0-9+/_\-]{40,}={0,2}"),
]
ASIGNACION = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)=(\"[^\"]*\"|'[^']*'|\S+)")
CORREO = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
WINDOWS = re.compile(r"(?i)(/mnt/[a-z]/Users/|[A-Z]:\\Users\\)[^/\\\s]+")
HOME = re.compile(r"/home/[^/\s]+")
CONTROL = re.compile(r"[\x00-\x1f\x7f]+")


def privada():
    valor = os.environ.get("PHARMASIGNAL_PRIVADO", "")
    if not valor or not os.path.isabs(valor) or not os.path.isdir(valor):
        return None
    return os.path.realpath(valor)


def sanear(texto, privado, maximo=RESUMEN_MAX):
    """Quita secretos, valores de variables, correos y rutas personales; recorta a «maximo».

    Sanea la línea entera antes de recortar, para que ningún secreto quede partido."""
    if not texto:
        return ""
    texto = str(texto)[: max(maximo * 4, 4000)]
    texto = CONTROL.sub(" ", texto)
    texto = ASIGNACION.sub(lambda m: f"{m.group(1)}=<valor>", texto)
    for patron in SECRETOS:
        texto = patron.sub("<secreto>", texto)
    texto = CORREO.sub("<correo>", texto)
    if privado:
        texto = texto.replace(privado, "<privado>")
    casa = os.path.expanduser("~")
    if casa and casa != "/":
        texto = texto.replace(casa + "/pharmasignal_privado", "<privado>")
        texto = texto.replace(casa, "~")
    texto = texto.replace("~/pharmasignal_privado", "<privado>")
    texto = WINDOWS.sub(lambda m: m.group(1) + "<usuario>", texto)
    texto = HOME.sub("~", texto)
    texto = " ".join(texto.split())
    if len(texto) > maximo:
        texto = texto[: maximo - 1] + "…"
    return texto
