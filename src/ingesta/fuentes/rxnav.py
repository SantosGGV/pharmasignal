"""
rxnav.py

Cliente de la API REST de RxNav (NLM) para la normalización por principio activo
(tarea 1.1). Las respuestas son entrada externa: cada una se valida contra un
contrato antes de usarse, y lo que no encaja se rechaza (ErrorRxNav).

Reglas (dictamen previo de la 1.1, D3 y amenaza 6):
- Solo se usan búsquedas exactas (search=0) o normalizadas de cadena (search=1).
  Quedan prohibidos search=2 y la coincidencia aproximada (approximateTerm).
- La versión de RxNorm se fija al empezar (fijar_version) y se anota en cada
  entrada de la caché. Si cambia durante la descarga, comprobar_version falla.
- Ritmo máximo de config.RXNORM_PETICIONES_POR_SEGUNDO, reintentos con espera
  exponencial, tope de bytes por respuesta, sin redirecciones y solo contra
  config.RXNORM_URL_BASE.
- Caché en config.RXNORM_CACHE: un fichero por respuesta y un manifiesto
  (manifiesto.jsonl, solo se añade) con la URL, la fecha, el sha256 y la versión
  de cada descarga. Una respuesta en caché cuya suma no coincide se vuelve a pedir.

Esto no dice nada de causalidad: solo resuelve nombres de medicamentos.
"""

import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

import requests

import config

BUSQUEDA_EXACTA = 0
BUSQUEDA_NORMALIZADA = 1
BUSQUEDAS_PERMITIDAS = (BUSQUEDA_EXACTA, BUSQUEDA_NORMALIZADA)
ESTADOS_RECUPERABLES = (429, 500, 502, 503, 504)
BYTES_POR_BLOQUE = 65536
NOMBRE_MANIFIESTO = "manifiesto.jsonl"
AGENTE = "pharmasignal-rxnorm"

_RE_RXCUI = re.compile(r"^[0-9]+$")
_RE_TTY = re.compile(r"^[A-Za-z]{2,10}$")

# Contrato de las respuestas que se usan (claves obligatorias y su tipo). Si RxNav
# cambia alguna, test_rxnav.py y la propia descarga fallan en vez de seguir.
CONTRATO = {
    "version": {"ruta": "/version.json", "obligatorias": {"version": "str"}},
    "ids": {
        "ruta": "/rxcui.json",
        "obligatorias": {"idGroup": "dict"},
        "opcionales": {"idGroup.rxnormId": "list[str de cifras]"},
    },
    "propiedades": {
        "ruta": "/rxcui/{rxcui}/properties.json",
        "obligatorias": {},
        "opcionales": {"properties": "dict con rxcui, name, tty y suppress (N, O o Y)"},
    },
    "relacionados": {
        "ruta": "/rxcui/{rxcui}/related.json",
        "obligatorias": {"relatedGroup": "dict"},
        "opcionales": {"relatedGroup.conceptGroup": "list[{tty, conceptProperties[{rxcui, name, tty}]}]"},
    },
}


class ErrorRxNav(Exception):
    """Una petición fallida o una respuesta que no cumple el contrato."""


def _sin_control(texto):
    return not any(ord(c) < 32 or ord(c) == 127 for c in texto)


def _texto(valor, que):
    if not isinstance(valor, str) or not valor.strip() or not _sin_control(valor):
        raise ErrorRxNav(f"Respuesta no válida: «{que}» no es un texto utilizable")
    return valor


def _rxcui(valor, que):
    if not isinstance(valor, str) or not _RE_RXCUI.match(valor):
        raise ErrorRxNav(f"Respuesta no válida: «{que}» no es un RxCUI")
    return valor


def _dict(valor, que):
    if not isinstance(valor, dict):
        raise ErrorRxNav(f"Respuesta no válida: «{que}» no es un objeto")
    return valor


def validar_version(datos):
    """Devuelve la versión de RxNorm (texto) de /version.json."""
    return _texto(_dict(datos, "raíz").get("version"), "version")


def validar_ids(datos):
    """Lista de RxCUI de una búsqueda por cadena (vacía si no hay coincidencia)."""
    grupo = _dict(_dict(datos, "raíz").get("idGroup"), "idGroup")
    ids = grupo.get("rxnormId")
    if ids is None:
        return []
    if not isinstance(ids, list):
        raise ErrorRxNav("Respuesta no válida: «rxnormId» no es una lista")
    return [_rxcui(i, "rxnormId") for i in ids]


def validar_propiedades(datos):
    """
    Propiedades de un RxCUI como dict (rxcui, name, tty, suppress), o None si el
    RxCUI no tiene propiedades (no existe o no está vigente).
    """
    props = _dict(datos, "raíz").get("properties")
    if props is None or props == {}:
        return None
    props = _dict(props, "properties")
    tty = _texto(props.get("tty"), "tty")
    suppress = _texto(props.get("suppress"), "suppress")
    if not _RE_TTY.match(tty) or suppress not in ("N", "O", "Y"):
        raise ErrorRxNav("Respuesta no válida: «tty» o «suppress» fuera de contrato")
    return {
        "rxcui": _rxcui(props.get("rxcui"), "rxcui"),
        "name": _texto(props.get("name"), "name"),
        "tty": tty,
        "suppress": suppress,
    }


def validar_relacionados(datos):
    """Conceptos relacionados como {tty: [(rxcui, nombre), ...]} (sin grupos vacíos)."""
    grupo = _dict(_dict(datos, "raíz").get("relatedGroup"), "relatedGroup")
    conceptos = grupo.get("conceptGroup")
    if conceptos is None:
        return {}
    if not isinstance(conceptos, list):
        raise ErrorRxNav("Respuesta no válida: «conceptGroup» no es una lista")
    salida = {}
    for cg in conceptos:
        cg = _dict(cg, "conceptGroup[]")
        tty = _texto(cg.get("tty"), "tty")
        if not _RE_TTY.match(tty):
            raise ErrorRxNav("Respuesta no válida: «tty» fuera de contrato")
        props = cg.get("conceptProperties")
        if props is None:
            continue
        if not isinstance(props, list):
            raise ErrorRxNav("Respuesta no válida: «conceptProperties» no es una lista")
        for p in props:
            p = _dict(p, "conceptProperties[]")
            if p.get("tty") != tty:
                raise ErrorRxNav("Respuesta no válida: el tty de un concepto no coincide con su grupo")
            salida.setdefault(tty, []).append((_rxcui(p.get("rxcui"), "rxcui"), _texto(p.get("name"), "name")))
    return salida


def _sha256(datos):
    return hashlib.sha256(datos).hexdigest()


class Cliente:
    """
    Cliente con ritmo, reintentos, validación y caché. Para las pruebas se le
    inyectan la sesión HTTP, el reloj, la espera y la carpeta de la caché.
    """

    def __init__(self, sesion=None, carpeta_cache=None, reloj=time.monotonic, dormir=time.sleep):
        self._sesion = sesion if sesion is not None else requests.Session()
        self._cache = Path(carpeta_cache if carpeta_cache is not None else config.RXNORM_CACHE)
        self._reloj = reloj
        self._dormir = dormir
        self._intervalo = 1.0 / config.RXNORM_PETICIONES_POR_SEGUNDO
        self._ultima = None
        self.version = None
        self.peticiones = 0
        self.aciertos_cache = 0
        self._manifiesto = {}
        self._cargar_manifiesto()

    # --- caché -----------------------------------------------------------
    def _cargar_manifiesto(self):
        ruta = self._cache / NOMBRE_MANIFIESTO
        if not ruta.is_file():
            return
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            try:
                entrada = json.loads(linea)
                self._manifiesto[entrada["clave"]] = entrada
            except (ValueError, KeyError, TypeError):
                continue  # una línea rota del manifiesto no invalida las demás

    def _leer_cache(self, clave):
        entrada = self._manifiesto.get(clave)
        if not entrada or entrada.get("version") != self.version:
            return None
        ruta = self._cache / f"{clave}.json"
        try:
            datos = ruta.read_bytes()
        except OSError:
            return None
        if _sha256(datos) != entrada.get("sha256"):
            return None
        return datos

    def _guardar_cache(self, clave, url, datos):
        self._cache.mkdir(parents=True, exist_ok=True)
        (self._cache / f"{clave}.json").write_bytes(datos)
        entrada = {
            "clave": clave,
            "url": url,
            "fecha": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "sha256": _sha256(datos),
            "bytes": len(datos),
            "version": self.version,
        }
        with open(self._cache / NOMBRE_MANIFIESTO, "a", encoding="utf-8") as f:
            f.write(json.dumps(entrada, sort_keys=True, ensure_ascii=False) + "\n")
        self._manifiesto[clave] = entrada

    # --- red -------------------------------------------------------------
    def _esperar_turno(self):
        if self._ultima is not None:
            falta = self._intervalo - (self._reloj() - self._ultima)
            if falta > 0:
                self._dormir(falta)
        self._ultima = self._reloj()

    def _descargar(self, url, params):
        """GET con ritmo y reintentos. Devuelve los bytes del cuerpo (ya acotados)."""
        ultimo = "sin intentos"
        for intento in range(config.RXNORM_REINTENTOS + 1):
            if intento:
                self._dormir(config.RXNORM_ESPERA_REINTENTO_S * 2 ** (intento - 1))
            self._esperar_turno()
            self.peticiones += 1
            try:
                r = self._sesion.get(
                    url,
                    params=params,
                    timeout=config.RXNORM_TIMEOUT_S,
                    allow_redirects=False,
                    stream=True,
                    headers={"Accept": "application/json", "User-Agent": AGENTE},
                )
            except requests.RequestException as e:
                ultimo = f"error de red ({type(e).__name__})"
                continue
            try:
                if r.status_code in ESTADOS_RECUPERABLES:
                    ultimo = f"estado {r.status_code}"
                    continue
                if r.status_code != 200:
                    raise ErrorRxNav(f"RxNav respondió con el estado {r.status_code}")
                if "json" not in str(r.headers.get("Content-Type", "")).lower():
                    raise ErrorRxNav("RxNav no devolvió JSON")
                cuerpo = bytearray()
                for bloque in r.iter_content(BYTES_POR_BLOQUE):
                    cuerpo.extend(bloque)
                    if len(cuerpo) > config.RXNORM_MAX_BYTES_RESPUESTA:
                        raise ErrorRxNav("La respuesta de RxNav supera max_bytes_respuesta")
                return bytes(cuerpo)
            finally:
                r.close()
        raise ErrorRxNav(f"RxNav no responde tras {config.RXNORM_REINTENTOS + 1} intentos ({ultimo})")

    @staticmethod
    def _interpretar(datos):
        try:
            return json.loads(datos.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as e:
            raise ErrorRxNav("La respuesta de RxNav no es JSON válido") from e

    def _get(self, ruta, params, usar_cache=True):
        if self.version is None and ruta != CONTRATO["version"]["ruta"]:
            raise ErrorRxNav("Falta fijar la versión de RxNorm (fijar_version) antes de pedir datos")
        url = config.RXNORM_URL_BASE + ruta
        if not url.startswith(config.RXNORM_URL_BASE + "/"):
            raise ErrorRxNav("Ruta fuera de la URL base")
        params = dict(sorted(params.items()))
        clave = _sha256(f"{url}?{urlencode(params)}".encode("utf-8"))
        if usar_cache:
            en_cache = self._leer_cache(clave)
            if en_cache is not None:
                self.aciertos_cache += 1
                return self._interpretar(en_cache)
        datos = self._descargar(url, params)
        resultado = self._interpretar(datos)  # solo se guarda lo que es JSON
        if usar_cache:
            self._guardar_cache(clave, url + ("?" + urlencode(params) if params else ""), datos)
        return resultado

    # --- versión ---------------------------------------------------------
    def leer_version(self):
        return validar_version(self._get(CONTRATO["version"]["ruta"], {}, usar_cache=False))

    def fijar_version(self, esperada=None):
        """Fija la versión de RxNorm de esta sesión; si se da `esperada`, tiene que coincidir."""
        actual = self.leer_version()
        if esperada is not None and actual != esperada:
            raise ErrorRxNav(f"RxNav sirve la versión {actual} y se esperaba {esperada}")
        self.version = actual
        return actual

    def comprobar_version(self):
        """Falla si RxNorm ha cambiado de versión desde fijar_version."""
        actual = self.leer_version()
        if actual != self.version:
            raise ErrorRxNav(f"RxNorm cambió de versión durante la descarga ({self.version} a {actual})")

    # --- consultas -------------------------------------------------------
    def rxcui_por_cadena(self, nombre, busqueda=BUSQUEDA_EXACTA):
        """RxCUI de un nombre. Solo búsqueda exacta (0) o normalizada de cadena (1)."""
        if busqueda not in BUSQUEDAS_PERMITIDAS:
            raise ValueError("Solo se permite la búsqueda exacta (0) o normalizada (1)")
        if not isinstance(nombre, str) or not nombre.strip() or not _sin_control(nombre):
            raise ValueError("El nombre tiene que ser un texto no vacío y sin caracteres de control")
        if len(nombre) > config.RXNORM_CLAVE_MAX_CARACTERES:
            raise ValueError("El nombre supera clave_max_caracteres")
        datos = self._get(CONTRATO["ids"]["ruta"], {"name": nombre, "search": str(busqueda)})
        return validar_ids(datos)

    def propiedades(self, rxcui):
        _rxcui(rxcui, "rxcui")
        ruta = CONTRATO["propiedades"]["ruta"].format(rxcui=rxcui)
        return validar_propiedades(self._get(ruta, {}))

    def relacionados(self, rxcui, ttys):
        _rxcui(rxcui, "rxcui")
        ttys = sorted(set(ttys))
        if not ttys or not all(_RE_TTY.match(t) for t in ttys):
            raise ValueError("Tipos de término no válidos")
        ruta = CONTRATO["relacionados"]["ruta"].format(rxcui=rxcui)
        return validar_relacionados(self._get(ruta, {"tty": " ".join(ttys)}))
