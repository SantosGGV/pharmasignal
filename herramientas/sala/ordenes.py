"""Órdenes de la sala de control (0.17, ADR 0062; contrato v2 en la 0.16, ADR 0078).

Las órdenes nunca se inyectan en la sesión interactiva. Se escriben firmadas en
sala/cola_ordenes.jsonl (contrato v2 de cola.py, solo añadir) y en
sala/autorizaciones.jsonl, el registro de lo que se pidió desde la web. Las
procesa código, no un modelo: scripts/autonomo.sh y los hooks ordenes_sala.py y
pausa.py, que verifican la firma y marcan cada una en sala/ordenes_hechas.jsonl.

- «estado» se responde aquí mismo con un informe determinista, sin IA.
- Las demás cambian algo y se confirman en dos pasos. El primero valida los
  argumentos y los guarda con el token (de un solo uso, 60 s); el segundo solo
  manda el token y la orden: los argumentos del cliente se ignoran.
- «pausar» crea sala/pausa y «anular_pausa» y «reanudar» la borran.
- «responder_puerta» solo vale para una puerta abierta de esa tarea; la opción
  es un id (A–F o «recomendada»), no texto libre.
- «orden_libre» es una línea de 500 caracteres como mucho, sin secretos ni
  términos de la lista privada.
- Como mucho [sala].ordenes_hora_max órdenes confirmadas por hora (429).
"""
import collections
import datetime
import hashlib
import json
import os
import re
import secrets
import threading
import time
import uuid
from pathlib import Path

import cola
import lectores

VERSION_COLA = cola.VERSION
CADUCIDAD_TOKEN_S = 60
PENDIENTES_MAX = 32
CON_CONFIRMACION = cola.ORDENES
TEXTOS = {
    "pausar": "El equipo parará al terminar el paso en curso: commit, «Estado para retomar» y fin.",
    "anular_pausa": "Se quita la pausa pendiente.",
    "reanudar": "Se quita la pausa y autonomo.sh vuelve a lanzar al supervisor si estaba esperando. "
                "No se salta el límite de uso.",
    "siguiente_tarea": "Al terminar el paso en curso, el supervisor aparca la tarea y pasa a la indicada "
                       "(o a la siguiente desbloqueada). Debe estar en la hoja.",
    "orden_libre": "El supervisor la recibirá como dato entre pasos, con las mismas guardas y puertas: "
                   "no puede abrir una puerta ni aflojar ninguna regla.",
    "responder_puerta": "Se anota como decidida por Santos (sala). Lo que siga vetado (releases, etiquetas, "
                        "historial, data/raw) queda escrito como orden exacta para que lo lances tú.",
}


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


def _limites():
    config = lectores.config
    return {"orden_libre_max": config.SALA_ORDEN_LIBRE_MAX, "opcion_puerta_max": config.SALA_OPCION_PUERTA_MAX,
            "nota_puerta_max": config.SALA_NOTA_PUERTA_MAX, "hora_max": config.SALA_ORDENES_HORA_MAX}


class Ordenes:
    def __init__(self, carpeta, informe_estado, clave=None, foto=None, saneador=None):
        """clave: la de la sala (bytes), para firmar. foto: función que da la foto actual (puertas
        abiertas). saneador: el de lectores, para rechazar secretos y términos de la lista privada."""
        self.carpeta = Path(carpeta)
        self.informe_estado = informe_estado
        self.clave = clave
        self.foto = foto or (lambda: {})
        self.saneador = saneador
        self._pendientes = {}
        self._confirmadas = collections.deque()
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
        if orden not in CON_CONFIRMACION:
            raise ErrorOrden(400, "Orden desconocida")
        token = cuerpo.get("token")
        if token is None:
            return 200, self._pedir_confirmacion(orden, cuerpo.get("args"))
        return 200, self._confirmar(orden, token)

    def _validar(self, orden, args):
        limites = _limites()
        try:
            limpio = cola.validar_args(orden, args, limites)
        except cola.ErrorEsquema as error:
            raise ErrorOrden(400, str(error)) from None
        if orden == "orden_libre":
            self._comprobar_texto(limpio["texto"])
        if orden == "responder_puerta":
            if limpio.get("nota"):
                self._comprobar_texto(limpio["nota"])
            puertas = [p for p in (self.foto() or {}).get("puertas", []) if p.get("tarea") == limpio["tarea"]]
            if int(limpio["puerta"]) >= len(puertas):
                raise ErrorOrden(409, "Esa tarea no tiene esa puerta abierta")
            texto = puertas[int(limpio["puerta"])].get("texto", "")
            limpio["huella_puerta"] = hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]
        return limpio

    def _comprobar_texto(self, texto):
        sala_evento = lectores.hook
        if any(p.search(texto) for p in sala_evento.SECRETOS):
            raise ErrorOrden(400, "El texto parece llevar un secreto: no se envía")
        if self.saneador is not None:
            huellas = self.saneador.huellas()
            if huellas is None:
                raise ErrorOrden(409, "Sin las huellas de la lista privada no se aceptan textos libres")
            if sala_evento.contiene_termino(texto, huellas):
                raise ErrorOrden(400, "El texto lleva un término de la lista privada: no se envía")

    def _pedir_confirmacion(self, orden, args):
        limpio = self._validar(orden, args)
        token = secrets.token_urlsafe(24)
        with self._cerrojo:
            ahora = time.monotonic()
            self._pendientes = {t: v for t, v in self._pendientes.items() if v[2] > ahora}
            if len(self._pendientes) >= PENDIENTES_MAX:
                raise ErrorOrden(429, "Demasiadas confirmaciones pendientes; espera un minuto")
            self._pendientes[token] = (orden, limpio, ahora + CADUCIDAD_TOKEN_S)
        return {"orden": orden, "confirmar": True, "token": token, "caduca_s": CADUCIDAD_TOKEN_S,
                "texto": TEXTOS[orden], "args": {k: v for k, v in limpio.items() if k != "huella_puerta"}}

    def _confirmar(self, orden, token):
        if not isinstance(token, str):
            raise ErrorOrden(400, "Token no válido")
        if self.clave is None:
            raise ErrorOrden(503, "La sala no tiene clave para firmar la orden")
        with self._cerrojo:
            pendiente = self._pendientes.pop(token, None)
            ahora = time.monotonic()
            if pendiente is None or pendiente[0] != orden or pendiente[2] < ahora:
                raise ErrorOrden(409, "La confirmación caducó o ya se usó; vuelve a pedirla")
            while self._confirmadas and self._confirmadas[0] < ahora - 3600:
                self._confirmadas.popleft()
            if len(self._confirmadas) >= _limites()["hora_max"]:
                raise ErrorOrden(429, "Demasiadas órdenes en la última hora")
            self._confirmadas.append(ahora)
        entrada = self._registrar(orden, pendiente[1], confirmada=True)
        _anadir(self.carpeta / cola.COLA, cola.firmar(entrada, self.clave))
        pausa = self.carpeta / cola.PAUSA
        if orden == "pausar":
            fd = os.open(pausa, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                os.write(fd, (json.dumps({"id": entrada["id"], "ts": entrada["ts"], "origen": "web"}) + "\n").encode())
            finally:
                os.close(fd)
        elif orden in ("anular_pausa", "reanudar"):
            pausa.unlink(missing_ok=True)
        return {"orden": orden, "hecha": True, "id": entrada["id"],
                "texto": "En la cola. La aplicará el supervisor entre pasos; su estado sale en «Órdenes»."}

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
    autonomo = foto.get("autonomo") or {}
    if autonomo.get("estado"):
        lineas.append(f"Supervisor: {autonomo['estado']}" + (f" · {autonomo['motivo']}" if autonomo.get("motivo") else ""))
    if foto.get("pausa"):
        lineas.append("Pausa pedida desde la web: el supervisor para al terminar el paso")
    return lineas[:15]
