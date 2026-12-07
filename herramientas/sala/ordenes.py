"""Órdenes de la sala de control (0.17, ADR 0062): cola v1 para el supervisor de la 0.16.

Las órdenes nunca se inyectan en la sesión interactiva. Se escriben en
sala/cola_ordenes.jsonl (contrato v1, solo añadir) y en sala/autorizaciones.jsonl,
el registro de lo que se pidió desde la web. Contrato v1 de cada línea de la cola:

    {"v": 1, "id": "<uuid>", "ts": "<ISO con zona>", "origen": "web",
     "orden": "pausar" | "anular_pausa" | ..., "args": {...}}

El supervisor (0.16) la lee en orden y escribe lo hecho en sala/ordenes_hechas.jsonl
({"v": 1, "id": ..., "ts": ..., "resultado": ...}); la sala nunca borra ni reescribe
la cola. Mientras no exista el supervisor:
- «estado» se responde aquí mismo con un informe determinista, sin IA.
- «pausar» y «anular_pausa» van a la cola y crean o borran sala/pausa, que
  respetarán el supervisor y quien lleve la tarea.
- Las demás órdenes del kit responden 501: llegan con la 0.16.
Las órdenes que cambian algo se confirman en dos pasos: el primero devuelve un
token de un solo uso que caduca a los 60 s.
"""
import datetime
import json
import re
import os
import secrets
import threading
import time
import uuid
from pathlib import Path

VERSION_COLA = 1
CADUCIDAD_TOKEN_S = 60
CON_CONFIRMACION = ("pausar", "anular_pausa")
DE_LA_016 = ("responder_puerta", "reanudar", "siguiente_tarea", "orden_libre")


class ErrorOrden(Exception):
    def __init__(self, codigo, mensaje):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje


def _anadir(ruta, datos):
    fd = os.open(ruta, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, (json.dumps(datos, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    finally:
        os.close(fd)


class Ordenes:
    def __init__(self, carpeta, informe_estado):
        self.carpeta = Path(carpeta)
        self.informe_estado = informe_estado
        self._pendientes = {}
        self._cerrojo = threading.Lock()

    def _ahora(self):
        return datetime.datetime.now().astimezone().isoformat(timespec="seconds")

    def atender(self, cuerpo):
        """Devuelve (código HTTP, respuesta JSON)."""
        if not isinstance(cuerpo, dict):
            raise ErrorOrden(400, "Cuerpo no válido")
        orden = cuerpo.get("orden")
        if not isinstance(orden, str):
            raise ErrorOrden(400, "Falta la orden")
        if orden == "estado":
            lineas = self.informe_estado()
            self._registrar("estado", {}, confirmada=True)
            return 200, {"orden": "estado", "informe": lineas}
        if orden in DE_LA_016:
            raise ErrorOrden(501, "Llega con la 0.16 (supervisor)")
        if orden not in CON_CONFIRMACION:
            raise ErrorOrden(400, "Orden desconocida")
        token = cuerpo.get("token")
        if token is None:
            return 200, self._pedir_confirmacion(orden)
        return 200, self._confirmar(orden, token)

    def _pedir_confirmacion(self, orden):
        token = secrets.token_urlsafe(24)
        with self._cerrojo:
            ahora = time.monotonic()
            self._pendientes = {t: v for t, v in self._pendientes.items() if v[1] > ahora}
            self._pendientes[token] = (orden, ahora + CADUCIDAD_TOKEN_S)
        texto = {"pausar": "La pausa se aplicará al terminar el paso en curso, cuando exista el supervisor (0.16).",
                 "anular_pausa": "Se quita la pausa pendiente."}[orden]
        return {"orden": orden, "confirmar": True, "token": token, "caduca_s": CADUCIDAD_TOKEN_S, "texto": texto}

    def _confirmar(self, orden, token):
        if not isinstance(token, str):
            raise ErrorOrden(400, "Token no válido")
        with self._cerrojo:
            pendiente = self._pendientes.pop(token, None)
        if pendiente is None or pendiente[0] != orden or pendiente[1] < time.monotonic():
            raise ErrorOrden(409, "La confirmación caducó o ya se usó; vuelve a pedirla")
        entrada = self._registrar(orden, {}, confirmada=True)
        _anadir(self.carpeta / "cola_ordenes.jsonl", entrada)
        pausa = self.carpeta / "pausa"
        if orden == "pausar":
            fd = os.open(pausa, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                os.write(fd, (json.dumps({"id": entrada["id"], "ts": entrada["ts"], "origen": "web"}) + "\n").encode())
            finally:
                os.close(fd)
        else:
            pausa.unlink(missing_ok=True)
        return {"orden": orden, "hecha": True, "id": entrada["id"],
                "texto": "En la cola. La aplicará el supervisor cuando exista (0.16)."}

    def _registrar(self, orden, args, confirmada):
        self.carpeta.mkdir(mode=0o700, parents=True, exist_ok=True)
        entrada = {"v": VERSION_COLA, "id": str(uuid.uuid4()), "ts": self._ahora(), "origen": "web",
                   "orden": orden, "args": args}
        _anadir(self.carpeta / "autorizaciones.jsonl", dict(entrada, confirmada=confirmada))
        return entrada


def informe_estado(foto, hoy=None):
    """Informe corto como el de /estado (15 líneas como mucho), sin IA, desde la foto de la sala."""
    hoy = hoy or datetime.date.today()
    lineas = []
    fases = [f for f in foto.get("hoja", []) if f.get("tareas")]
    actual = next((f for f in fases if any(t["estado"] != "hecha" for t in f["tareas"])), None)
    if actual:
        cuenta = {e: sum(1 for t in actual["tareas"] if t["estado"] == e)
                  for e in ("hecha", "en curso", "pendiente", "bloqueada")}
        fecha = f", fin {actual['fin']}" if actual.get("fin") else ""
        lineas.append(f"Fase {actual['fase']} · {actual['titulo']}{fecha}")
        lineas.append(f"Tareas: {cuenta['hecha']} hechas, {cuenta['en curso']} en curso, "
                      f"{cuenta['pendiente']} pendientes, {cuenta['bloqueada']} bloqueadas")
        if actual.get("retraso_dias"):
            lineas.append(f"Fuera de fecha: {actual['retraso_dias']} días de retraso")
        else:
            lineas.append("En fecha")
    else:
        lineas.append("Hoja de ruta no disponible")
    for tarea in foto.get("tareas", [])[:3]:
        progreso = tarea.get("progreso") or {}
        paso = f" · paso {progreso.get('paso_actual')}" if progreso.get("paso_actual") else ""
        lineas.append(f"En curso: {tarea['tarea']} ({tarea['rama']}){paso}")
    puertas = foto.get("puertas", [])
    if puertas:
        for puerta in puertas[:3]:
            lineas.append(f"Puerta ({puerta['tarea']}): {puerta['texto'][:140]}")
    else:
        lineas.append("Sin puertas duras abiertas")
    # Solo ramas con nombre seguro: el informe se copia a la terminal.
    ramas = [r for r in foto.get("sin_integrar", []) if re.fullmatch(r"[A-Za-z0-9._/-]+", r)]
    if ramas:
        lineas.append("Sin integrar: " + ", ".join(ramas[:4]) + (" …" if len(ramas) > 4 else ""))
        lineas.append(f"Integrar: scripts/git/integrar.sh {ramas[0]}")
    if foto.get("pausa"):
        lineas.append("Pausa pedida desde la web (pendiente del supervisor)")
    return lineas[:15]
