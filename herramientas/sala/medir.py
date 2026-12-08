#!/usr/bin/env python3
"""Mide el consumo de la sala de control (0.17, ADR 0070): CPU media y pico de memoria.

Uso: /usr/bin/python3 -I herramientas/sala/medir.py [--segundos 60] [--intervalo 2] [--pid N]
Sin --pid toma el de sala/servidor.pid (modo de respaldo) o el MainPID de la unidad. Mientras mide, deja
abierto un cliente SSE (como el móvil), con la cookie derivada de la clave, que
nunca se imprime. Muestrea /proc/<pid>/stat y /proc/<pid>/status y guarda el
resultado en $PHARMASIGNAL_PRIVADO/sala/medidas/medida-AAAAMMDD-HHMMSS.json.

CPU en % de un núcleo (la lectura estricta del presupuesto de [sala]).
Sale con 0 si cumple el presupuesto, 1 si no y 2 si no puede medir.
"""
import argparse
import datetime
import http.client
import json
import os
import subprocess  # nosec B404
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import servidor  # noqa: E402
from lectores import config  # noqa: E402

TICKS = os.sysconf("SC_CLK_TCK")


def pid_de_la_unidad(privado=""):
    """MainPID de la unidad de systemd o, en el modo de respaldo, el de sala/servidor.pid."""
    try:
        pid = int(Path(privado, config.SALA_CARPETA, "servidor.pid").read_text().strip())
        if "sala/servidor.py" in Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace"):
            return pid
    except (OSError, ValueError):
        pass
    r = subprocess.run(["systemctl", "--user", "show", "-p", "MainPID", "--value", "pharmasignal-sala"],  # nosec B603 B607
                       capture_output=True, text=True, timeout=5, check=False)
    try:
        return int(r.stdout.strip())
    except ValueError:
        return 0


def cpu_ticks(pid):
    with open(f"/proc/{pid}/stat", encoding="ascii") as f:
        campos = f.read().rsplit(")", 1)[1].split()
    return int(campos[11]) + int(campos[12])  # utime + stime


def memoria(pid):
    datos = {}
    with open(f"/proc/{pid}/status", encoding="ascii") as f:
        for linea in f:
            clave, _, valor = linea.partition(":")
            if clave in ("VmRSS", "VmHWM"):
                datos[clave] = int(valor.split()[0]) / 1024
    return datos


def cliente_sse(puerto, cookie, parar):
    """Un cliente SSE abierto todo el rato, leyendo y descartando."""
    while not parar.is_set():
        try:
            conexion = http.client.HTTPConnection("127.0.0.1", puerto, timeout=30)
            conexion.request("GET", "/api/eventos", headers={"Host": f"127.0.0.1:{puerto}", "Cookie": f"sala={cookie}"})
            respuesta = conexion.getresponse()
            while not parar.is_set() and respuesta.fp.readline():
                pass
        except OSError:
            time.sleep(1)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Mide la CPU y la memoria de la sala")
    parser.add_argument("--segundos", type=int, default=60)
    parser.add_argument("--intervalo", type=float, default=2.0)
    parser.add_argument("--pid", type=int, default=0)
    parser.add_argument("--etiqueta", default="")
    args = parser.parse_args(argv)
    privado = os.environ.get("PHARMASIGNAL_PRIVADO", "")
    pid = args.pid or pid_de_la_unidad(privado)
    if not pid or not privado:
        print("No encuentro la sala en marcha o falta PHARMASIGNAL_PRIVADO.", file=sys.stderr)
        return 2
    cookie = servidor.valor_cookie(servidor.leer_clave(privado))
    parar = threading.Event()
    hilo = threading.Thread(target=cliente_sse, args=(config.SALA_PUERTO, cookie, parar), daemon=True)
    hilo.start()
    time.sleep(1)
    inicio, ticks0 = time.monotonic(), cpu_ticks(pid)
    rss_max = 0.0
    while time.monotonic() - inicio < args.segundos:
        time.sleep(args.intervalo)
        rss_max = max(rss_max, memoria(pid).get("VmRSS", 0.0))
    segundos = time.monotonic() - inicio
    cpu_pct = 100 * (cpu_ticks(pid) - ticks0) / TICKS / segundos
    pico = memoria(pid).get("VmHWM", rss_max)
    parar.set()
    resultado = {
        "fecha": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "etiqueta": args.etiqueta, "segundos": round(segundos, 1),
        "cpu_media_pct_nucleo": round(cpu_pct, 3), "vmhwm_mb": round(pico, 1), "vmrss_max_mb": round(rss_max, 1),
        "presupuesto_cpu_pct": config.SALA_PRESUPUESTO_CPU_PCT,
        "presupuesto_memoria_mb": config.SALA_PRESUPUESTO_MEMORIA_MB,
    }
    resultado["cumple"] = (resultado["cpu_media_pct_nucleo"] <= config.SALA_PRESUPUESTO_CPU_PCT
                           and resultado["vmhwm_mb"] <= config.SALA_PRESUPUESTO_MEMORIA_MB)
    carpeta = Path(privado, config.SALA_CARPETA, "medidas")
    carpeta.mkdir(mode=0o700, parents=True, exist_ok=True)
    nombre = f"medida-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    (carpeta / nombre).write_text(json.dumps(resultado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: resultado[k] for k in ("segundos", "cpu_media_pct_nucleo", "vmhwm_mb", "cumple")}))
    return 0 if resultado["cumple"] else 1


if __name__ == "__main__":
    sys.exit(main())
