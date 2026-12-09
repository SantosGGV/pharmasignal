#!/usr/bin/env python3
"""Servidor de la sala de control (0.17, ADR 0060): biblioteca estándar, solo en 127.0.0.1.

Uso: /usr/bin/python3 -I herramientas/sala/servidor.py [--puerto N] [--privado RUTA]
Lo arranca herramientas/sala/arrancar.sh como servicio de usuario de systemd con
límites (MemoryMax, Nice 19, IO idle). Tailscale lo publica dentro de la tailnet.

Rutas: GET / y /entrar (la web), estáticos de web/ con lista blanca,
POST /api/entrar, GET /api/estado (foto JSON), GET /api/eventos (SSE) y
POST /api/orden. Todo /api/* salvo /api/entrar pide la cookie de sesión:
HMAC-SHA256 de la clave de sala/clave (0600), que nunca se imprime ni se registra.

Defensas: Host en lista blanca (127.0.0.1, localhost o *.ts.net) contra el
cambio de DNS; Origin obligatorio e igual al Host en los POST; cuerpos JSON de
4 KB como mucho; límite de intentos de entrada; CSP estricta y cabeceras de
seguridad en todas las respuestas; tope de clientes SSE; vigilante de memoria.

Códigos de salida: 2 (uso: host que no es 127.0.0.1, falta la clave o la carpeta
privada) y 3 (memoria por encima de [sala] memoria_max_mb).
"""
import argparse
import collections
import hashlib
import hmac
import http.server
import json
import os
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lectores  # noqa: E402
import ordenes  # noqa: E402
from lectores import config  # noqa: E402

WEB = Path(__file__).resolve().parent / "web"
COOKIE = "sala"
CUERPO_MAX = 4096
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; manifest-src 'self'; worker-src 'self'; base-uri 'none'; "
       "form-action 'self'; frame-ancestors 'none'")
TIPOS = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
         ".webmanifest": "application/manifest+json", ".json": "application/json", ".ico": "image/x-icon"}
PUBLICAS = {"/": "index.html", "/entrar": "entrar.html"}


def valor_cookie(clave):
    return hmac.new(clave, b"sala-sesion-v1", hashlib.sha256).hexdigest()


def memoria_mb():
    try:
        with open("/proc/self/status", encoding="ascii") as f:
            for linea in f:
                if linea.startswith("VmRSS:"):
                    return int(linea.split()[1]) / 1024
    except (OSError, ValueError):
        pass
    return 0.0


class Estado:
    """Estado compartido: la sala, la última foto, los eventos y los clientes SSE."""

    def __init__(self, privado, clave, sondeo_s=None, raiz=lectores.RAIZ_REPO, candado=None):
        self.sala = lectores.Sala(privado, raiz=raiz, candado=candado)
        self.clave = clave
        self.cookie = valor_cookie(clave)
        self.sondeo_s = sondeo_s or config.SALA_SONDEO_S
        self.condicion = threading.Condition()
        self.version = 0
        self.foto = None
        self.firma_foto = None
        self.clientes = 0
        self.intentos = collections.deque()
        self.cerrojo = threading.Lock()
        self.ordenes = ordenes.Ordenes(self.sala.carpeta, lambda: ordenes.informe_estado(self.foto_actual()),
                                       clave=clave, foto=self.foto_actual, saneador=self.sala.saneador)
        self._ultima_retencion = 0.0
        self.vigilar_memoria = False  # solo en el proceso de la sala (main), no en las pruebas
        self.parar = threading.Event()
        self.actualizar()

    def foto_actual(self):
        with self.condicion:
            return self.foto

    def actualizar(self):
        nuevos = self.sala.sondear()
        foto = self.sala.foto()
        firma = hashlib.sha256(json.dumps({k: v for k, v in foto.items() if k not in ("generado", "recursos")},
                                          sort_keys=True, default=str).encode()).hexdigest()
        with self.condicion:
            self.foto = foto
            if nuevos or firma != self.firma_foto:
                self.firma_foto = firma
                self.version += 1
                self.condicion.notify_all()
        if time.monotonic() - self._ultima_retencion > 3600 and self.sala.carpeta:
            lectores.aplicar_retencion(self.sala.carpeta)
            self._ultima_retencion = time.monotonic()
        return nuevos

    def bucle(self):
        while not self.parar.wait(self.sondeo_s):
            if self.vigilar_memoria and memoria_mb() > config.SALA_MEMORIA_MAX_MB:
                print("Memoria por encima del límite de la sala; salgo.", file=sys.stderr)
                os._exit(3)
            try:
                self.actualizar()
            except Exception as error:  # el bucle no debe morir por un fichero raro
                print(f"Error al sondear: {type(error).__name__}", file=sys.stderr)


class Manejador(http.server.BaseHTTPRequestHandler):
    server_version = "sala"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    estado: Estado = None  # type: ignore[assignment]
    puerto = 0
    timeout = 10  # conexiones a medias: fuera a los 10 s (el SSE no lee del socket)

    def version_string(self):  # «Server: sala», sin versiones de Python
        return self.server_version

    def log_message(self, formato, *args):  # sin cabeceras, cookies ni rutas con datos
        pass

    # --- utilidades ---
    def _cabeceras_comunes(self, api):
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store" if api else "no-cache")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        if (self.headers.get("Host") or "").lower().rsplit(":", 1)[0].endswith(".ts.net"):
            self.send_header("Strict-Transport-Security", "max-age=31536000")

    def _responder(self, codigo, cuerpo=b"", tipo="application/json; charset=utf-8", extra=None):
        if isinstance(cuerpo, (dict, list)):
            cuerpo = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
        elif isinstance(cuerpo, str):
            cuerpo = cuerpo.encode("utf-8")
        self.send_response(codigo)
        self._cabeceras_comunes(self.path.startswith("/api/"))
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        for clave, valor in (extra or {}).items():
            self.send_header(clave, valor)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(cuerpo)

    def _error(self, codigo, mensaje):
        self._responder(codigo, {"error": mensaje})

    def _host_valido(self):
        host = (self.headers.get("Host") or "").strip().lower()
        if host in (f"127.0.0.1:{self.puerto}", f"localhost:{self.puerto}"):
            return host
        nombre = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
        if nombre.endswith(".ts.net") and all(c.isalnum() or c in "-." for c in nombre):
            return host
        return None

    def _autenticado(self):
        for trozo in (self.headers.get("Cookie") or "").split(";"):
            nombre, _, valor = trozo.strip().partition("=")
            if nombre == COOKIE and hmac.compare_digest(valor.encode(), self.estado.cookie.encode()):
                return True
        return False

    def _origen_valido(self, host):
        origen = self.headers.get("Origin")
        if not origen:
            return False
        partes = urlsplit(origen)
        return partes.scheme in ("http", "https") and partes.netloc.lower() == host and not partes.path

    def _leer_json(self):
        try:
            largo = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            largo = -1
        if largo < 0 or largo > CUERPO_MAX:
            return None, 413
        if "json" not in (self.headers.get("Content-Type") or ""):
            return None, 415
        try:
            return json.loads(self.rfile.read(largo) or b"null"), None
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None, 400

    # --- rutas ---
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if self._host_valido() is None:
            return self._error(400, "Host no permitido")
        ruta = urlsplit(self.path).path
        if ruta == "/api/estado":
            if not self._autenticado():
                return self._error(401, "Falta la sesión")
            return self._responder(200, self.estado.foto_actual())
        if ruta == "/api/eventos":
            if not self._autenticado():
                return self._error(401, "Falta la sesión")
            if self.command == "HEAD":
                return self._responder(200, b"", "text/event-stream; charset=utf-8")
            return self._sse()
        if ruta.startswith("/api/"):
            return self._error(404 if ruta not in ("/api/entrar", "/api/orden") else 405, "No existe")
        if ruta == "/" and not self._autenticado():
            return self._responder(303, b"", "text/plain", {"Location": "/entrar"})
        return self._estatico(ruta)

    def do_POST(self):
        host = self._host_valido()
        if host is None:
            return self._error(400, "Host no permitido")
        if not self._origen_valido(host):
            return self._error(403, "Origen no permitido")
        ruta = urlsplit(self.path).path
        if ruta not in ("/api/entrar", "/api/orden"):
            return self._error(404 if ruta.startswith("/api/") else 405, "No existe")
        if ruta == "/api/orden" and not self._autenticado():
            return self._error(401, "Falta la sesión")
        cuerpo, fallo = self._leer_json()
        if fallo:
            return self._error(fallo, "Cuerpo no válido")
        if ruta == "/api/entrar":
            return self._entrar(cuerpo)
        try:
            codigo, respuesta = self.estado.ordenes.atender(cuerpo)
        except ordenes.ErrorOrden as error:
            return self._error(error.codigo, error.mensaje)
        return self._responder(codigo, respuesta)

    def do_PUT(self):
        self._error(405, "Método no permitido")

    do_DELETE = do_PATCH = do_OPTIONS = do_PUT

    def _entrar(self, cuerpo):
        # Solo cuentan los fallos: los aciertos no gastan intentos.
        with self.estado.cerrojo:
            ahora = time.monotonic()
            while self.estado.intentos and self.estado.intentos[0] < ahora - 60:
                self.estado.intentos.popleft()
            if len(self.estado.intentos) >= config.SALA_INTENTOS_ENTRADA_MIN:
                return self._error(429, "Demasiados intentos; espera un minuto")
        dada = cuerpo.get("clave") if isinstance(cuerpo, dict) else None
        if not isinstance(dada, str) or not hmac.compare_digest(dada.strip().encode(), self.estado.clave):
            with self.estado.cerrojo:
                self.estado.intentos.append(time.monotonic())
            return self._error(401, "Clave incorrecta")
        cookie = f"{COOKIE}={self.estado.cookie}; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=2592000"
        return self._responder(200, {"ok": True}, extra={"Set-Cookie": cookie})

    def _estatico(self, ruta):
        nombre = PUBLICAS.get(ruta, ruta.lstrip("/"))
        partes = nombre.split("/")
        if (len(partes) > 2 or (len(partes) == 2 and partes[0] != "iconos") or any(
                not p or p.startswith(".") for p in partes) or Path(nombre).suffix not in TIPOS):
            return self._error(404, "No existe")
        try:
            fichero = (WEB / nombre).resolve()
            existe = fichero.is_relative_to(WEB.resolve()) and fichero.is_file()
        except (ValueError, OSError):
            existe = False
        if not existe:
            return self._error(404, "No existe")
        extra = {"Service-Worker-Allowed": "/"} if nombre == "sw.js" else None
        return self._responder(200, fichero.read_bytes(), TIPOS[fichero.suffix], extra)

    def _sse(self):
        with self.estado.cerrojo:
            if self.estado.clientes >= config.SALA_CLIENTES_SSE_MAX:
                return self._error(503, "Demasiadas conexiones abiertas")
            self.estado.clientes += 1
        try:
            self.send_response(200)
            self._cabeceras_comunes(True)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.close_connection = True
            try:
                ultimo = int(self.headers.get("Last-Event-ID") or 0)
            except ValueError:
                ultimo = 0
            version_enviada = -1
            while not self.estado.parar.is_set():
                with self.estado.condicion:
                    if self.estado.version == version_enviada:
                        self.estado.condicion.wait(timeout=config.SALA_LATIDO_S)
                    version = self.estado.version
                    foto = self.estado.foto
                if version == version_enviada:
                    self.wfile.write(b": latido\n\n")
                else:
                    trozos = []
                    for evento in foto.get("eventos", []):
                        if evento.get("id", 0) > ultimo:
                            trozos.append(f"id: {evento['id']}\nevent: evento\ndata: "
                                          f"{json.dumps(evento, ensure_ascii=False)}\n\n")
                            ultimo = evento["id"]
                    trozos.append(f"event: foto\ndata: {json.dumps(foto, ensure_ascii=False)}\n\n")
                    self.wfile.write("".join(trozos).encode("utf-8"))
                    version_enviada = version
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
            pass
        finally:
            with self.estado.cerrojo:
                self.estado.clientes -= 1


class Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 16
    conexiones_max = 32
    estado = None

    def __init__(self, *args, **kwargs):
        self._hueco = threading.BoundedSemaphore(self.conexiones_max)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        """Como mucho conexiones_max hilos a la vez; lo que sobra se cierra sin atender."""
        if not self._hueco.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._hueco.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._hueco.release()

    def handle_error(self, request, client_address):  # sin trazas ni direcciones en el log
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError, TimeoutError)):
            return
        print(f"Error al atender: {sys.exc_info()[0].__name__}", file=sys.stderr)

    def server_close(self):
        if self.estado is not None:
            self.estado.parar.set()
            with self.estado.condicion:
                self.estado.condicion.notify_all()
        super().server_close()


def crear(privado, clave, host="127.0.0.1", puerto=None, sondeo_s=None, raiz=lectores.RAIZ_REPO, candado=None):
    """Crea el servidor sin arrancarlo. Solo 127.0.0.1: cualquier otro host es un error."""
    if host != "127.0.0.1":
        raise ValueError("La sala solo escucha en 127.0.0.1")
    estado = Estado(privado, clave, sondeo_s, raiz=raiz, candado=candado)
    manejador = type("ManejadorSala", (Manejador,), {"estado": estado})
    servidor = Servidor((host, config.SALA_PUERTO if puerto is None else puerto), manejador)
    manejador.puerto = servidor.server_address[1]
    servidor.estado = estado
    hilo = threading.Thread(target=estado.bucle, daemon=True, name="sondeo")
    hilo.start()
    return servidor


def leer_clave(privado):
    ruta = Path(privado, config.SALA_CARPETA, "clave")
    st = os.stat(ruta)
    if st.st_mode & 0o077:
        raise PermissionError("La clave de la sala tiene permisos abiertos (debe ser 0600)")
    with open(ruta, "rb") as f:
        clave = f.read().strip()
    if len(clave) < 32:
        raise ValueError("Clave demasiado corta")
    return clave


def main(argv=None):
    parser = argparse.ArgumentParser(description="Servidor de la sala de control de PharmaSignal")
    parser.add_argument("--host", default=config.SALA_HOST)
    parser.add_argument("--puerto", type=int, default=config.SALA_PUERTO)
    parser.add_argument("--privado", default=os.environ.get("PHARMASIGNAL_PRIVADO", ""))
    args = parser.parse_args(argv)
    if args.host != "127.0.0.1":
        print("La sala solo escucha en 127.0.0.1; Tailscale la publica en la tailnet.", file=sys.stderr)
        return 2
    if not args.privado or not os.path.isabs(args.privado) or not os.path.isdir(args.privado):
        print("Falta PHARMASIGNAL_PRIVADO (ruta absoluta).", file=sys.stderr)
        return 2
    try:
        clave = leer_clave(args.privado)
    except (OSError, ValueError) as error:
        print(f"Sin clave válida de la sala: {type(error).__name__}. Arranca con arrancar.sh.", file=sys.stderr)
        return 2
    servidor = crear(args.privado, clave, args.host, args.puerto)
    servidor.estado.vigilar_memoria = True
    print(f"Sala en http://127.0.0.1:{servidor.server_address[1]}/ (pid {os.getpid()})", flush=True)
    try:
        servidor.serve_forever(poll_interval=1.0)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
