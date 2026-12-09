"""Pruebas de la sala de control (0.17): lectores sin efectos, servidor, seguridad y órdenes.

Usan la carpeta privada ficticia de tests/sala/ejemplo copiada a una carpeta
temporal, un candado temporal y el puerto 0. No dependen de systemd, de la
carpeta privada de Santos ni de Windows: corren igual en el CI.
"""
import datetime
import fcntl
import http.client
import json
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import time

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
SALA = RAIZ / "herramientas" / "sala"
EJEMPLO = RAIZ / "tests" / "sala" / "ejemplo"
sys.path.insert(0, str(SALA))

import lectores  # noqa: E402
import ordenes  # noqa: E402
import cola as modulo_cola  # noqa: E402
import servidor  # noqa: E402
from lectores import config  # noqa: E402

CLAVE = b"0123456789abcdef" * 4


def eventos_a_ahora(carpeta):
    """Pone las fechas de los eventos de ejemplo en los últimos segundos."""
    ahora = datetime.datetime.now().astimezone()
    fichero = next((carpeta / "sala").glob("eventos-*.jsonl"))
    lineas = []
    crudas = fichero.read_text(encoding="utf-8").splitlines()
    for i, cruda in enumerate(crudas):
        try:
            evento = json.loads(cruda)
        except json.JSONDecodeError:
            lineas.append(cruda)
            continue
        evento["ts"] = (ahora - datetime.timedelta(seconds=len(crudas) - i)).isoformat(timespec="seconds")
        lineas.append(json.dumps(evento, ensure_ascii=False))
    fichero.unlink()
    (carpeta / "sala" / f"eventos-{ahora.date().isoformat()}.jsonl").write_text("\n".join(lineas) + "\n",
                                                                               encoding="utf-8")


@pytest.fixture
def privado(tmp_path):
    carpeta = tmp_path / "privado"
    shutil.copytree(EJEMPLO, carpeta)
    (carpeta / "sala").chmod(0o700)
    eventos_a_ahora(carpeta)
    # Señuelos: la sala no debe abrirlos nunca.
    (carpeta / "terminos_prohibidos.txt").write_text("Zarzaparrilla\n", encoding="utf-8")
    (carpeta / "horas.csv").write_text("x\n", encoding="utf-8")
    (carpeta / "horas_sesiones.csv").write_text("x\n", encoding="utf-8")
    (carpeta / "sala" / "clave").write_bytes(CLAVE)
    (carpeta / "sala" / "clave").chmod(0o600)
    return carpeta


@pytest.fixture
def huellas(privado):
    subprocess.run([sys.executable, str(SALA / "preparar_terminos.py")], check=True, capture_output=True,
                   env={**os.environ, "PHARMASIGNAL_PRIVADO": str(privado)})
    return privado


@pytest.fixture
def candado(tmp_path):
    ruta = tmp_path / "pipeline.lock"
    ruta.write_text("", encoding="utf-8")
    return ruta


# --- Lectores ------------------------------------------------------------------------------

def test_foto_con_los_ejemplos(huellas, candado):
    sala = lectores.Sala(huellas, candado=str(candado))
    nuevos = sala.sondear()
    assert len(nuevos) == 12  # la línea rota se salta
    foto = sala.foto()
    agentes = {a["nombre"]: a for a in foto["agentes"]}
    assert len(agentes) == len(lectores.definiciones_agentes()) + 1  # principal; supervisor ya es un agente (0.16)
    assert {"principal", "supervisor", "devops", "seguridad", "arquitecto"} <= set(agentes)
    assert agentes["devops"]["estado"] == "herramienta" and agentes["devops"]["herramienta"] == "Bash"
    assert agentes["devops"]["detalle"] == "pytest tests/ -q" and agentes["devops"]["modelo"] == "sonnet"
    assert agentes["seguridad"]["estado"] == "reposo"
    assert agentes["seguridad"]["acciones"][0]["evento"] == "SubagentStop"
    assert agentes["principal"]["estado"] == "esperando"
    assert agentes["supervisor"]["estado"] == "reposo" and agentes["supervisor"]["modelo"] == "sonnet"
    assert foto["delegaciones"] == [{"de": "principal", "a": "devops", "tarea": "9.1",
                                     "desde": foto["delegaciones"][0]["desde"]}]
    assert foto["huellas"] is True and foto["pausa"] is False
    [fase] = foto["hoja"]
    estados = {t["id"]: t["estado"] for t in fase["tareas"]}
    assert estados == {"9.1": "pendiente", "9.2": "hecha", "9.3": "bloqueada", "9.4": "pendiente"}
    assert fase["fin"] == "2026-12-31"
    assert "Fase 9" in foto["estado_md"]
    assert foto["recursos"]["memoria"]["umbral_gb"] == config.REFERENCIA_MEMORIA_MIN_GB
    assert foto["recursos"]["spark"]["en_curso"] is False
    json.dumps(foto)


def test_sin_huellas_los_textos_privados_se_ocultan(privado, candado):
    foto = lectores.Sala(privado, candado=str(candado)).foto()
    assert foto["huellas"] is False
    assert foto["estado_md"] == lectores.OCULTO
    assert foto["hoja"][0]["titulo"] == lectores.OCULTO


def test_la_lista_privada_retira_lineas(huellas):
    saneador = lectores.Saneador(str(huellas))
    assert saneador.linea("algo de ZARZAPARRILLA aquí") == lectores.RETIRADA
    assert saneador.linea("texto normal") == "texto normal"


def test_hoja_con_git_manda_sobre_la_columna(huellas):
    fases = lectores.leer_hoja(str(huellas), lectores.Saneador(str(huellas)), hechas={"9.4"}, en_curso={"9.1"},
                               hoy=datetime.date(2027, 1, 5))
    estados = {t["id"]: t["estado"] for t in fases[0]["tareas"]}
    assert estados["9.4"] == "hecha" and estados["9.1"] == "en curso"
    assert fases[0]["retraso_dias"] == 5


def test_lo_prohibido_no_se_lee(huellas, candado, monkeypatch):
    abiertos = []
    original = open

    def espia(ruta, *a, **k):
        abiertos.append(os.path.basename(str(ruta)))
        return original(ruta, *a, **k)

    monkeypatch.setattr("builtins.open", espia)
    sala = lectores.Sala(huellas, candado=str(candado))
    sala.sondear()
    sala.foto()
    prohibidos = [n for n in abiertos if n in ("terminos_prohibidos.txt", "clave") or n.startswith("horas")]
    assert prohibidos == []
    with pytest.raises(lectores.LecturaProhibida):
        lectores.leer(huellas / "terminos_prohibidos.txt")
    with pytest.raises(lectores.LecturaProhibida):
        lectores.leer(huellas / "horas_sesiones.csv")


def test_candado_cogido_se_ve_sin_quitarlo(candado):
    recursos = lectores.Recursos(str(candado))
    assert recursos.spark()["en_curso"] is False
    with open(candado, "r+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        f.write("pid=1234 fase=ingesta")
        f.flush()
        spark = recursos.spark()
        assert spark["en_curso"] is True and spark["fase"] == "ingesta" and spark["minutos"] is not None
        # Sigue siendo nuestro: otro intento no bloqueante falla.
        with open(candado, encoding="utf-8") as otro:
            with pytest.raises(BlockingIOError):
                fcntl.flock(otro, fcntl.LOCK_EX | fcntl.LOCK_NB)
    assert recursos.spark()["en_curso"] is False


def test_los_lectores_no_cogen_candados_ni_escriben_en_git():
    codigo = (SALA / "lectores.py").read_text(encoding="utf-8")
    assert "fcntl" not in codigo and "flock" not in codigo.replace("nunca flock", "")
    assert '"status"' not in codigo and "shell=True" not in codigo
    assert "GIT_OPTIONAL_LOCKS" in codigo


def test_eventos_incrementales_y_cambio_de_dia(tmp_path):
    carpeta = tmp_path / "sala"
    carpeta.mkdir()
    dia1 = carpeta / "eventos-2026-12-07.jsonl"
    dia1.write_text('{"evento": "A"}\n{"evento": "B"', encoding="utf-8")
    eventos = lectores.Eventos(carpeta, maximo=3)
    assert [e["evento"] for e in eventos.sondear()] == ["A"]
    with open(dia1, "a", encoding="utf-8") as f:
        f.write('}\nbasura\n')
    assert [e["evento"] for e in eventos.sondear()] == ["B"]
    (carpeta / "eventos-2026-12-08.jsonl").write_text('{"evento": "C"}\n{"evento": "D"}\n', encoding="utf-8")
    nuevos = eventos.sondear()
    assert [e["evento"] for e in nuevos] == ["C", "D"]
    assert [e["id"] for e in eventos.lineas] == [2, 3, 4]
    assert eventos.sondear() == []


def test_retencion_solo_borra_lo_suyo(tmp_path):
    for nombre in ("eventos-2026-10-01.jsonl", "eventos-2026-11-20.jsonl", "cola_ordenes.jsonl",
                   "autorizaciones.jsonl", "eventos-raro.jsonl", "clave"):
        (tmp_path / nombre).write_text("x", encoding="utf-8")
    borrados = lectores.aplicar_retencion(tmp_path, dias=30, hoy=datetime.date(2026, 12, 7))
    assert borrados == ["eventos-2026-10-01.jsonl"]
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        ["eventos-2026-11-20.jsonl", "cola_ordenes.jsonl", "autorizaciones.jsonl", "eventos-raro.jsonl", "clave"])


def test_bitacora_plan_y_puertas(tmp_path):
    ruta = tmp_path / "2026-12-07_9.1-ejemplo.md"
    ruta.write_text("# Título\n\n## Plan (arquitecto)\n1. Primero\n2. Segundo\n\n### Detalle\nx\n\n"
                    "## Estado para retomar\nSeguir por el 2.\n\n## Puertas duras\n- P1 · publicar: opción A\n"
                    "\n## Otra\n- nada\n", encoding="utf-8")
    datos = lectores.leer_bitacora(ruta, lectores.Saneador(None))
    assert datos["pasos"] == ["Primero", "Segundo"] and "### Detalle" in datos["plan"]
    assert datos["retomar"] == "Seguir por el 2." and datos["puertas"] == ["P1 · publicar: opción A"]
    ruta.write_text("## Puertas duras\nNinguna.\n", encoding="utf-8")
    assert lectores.leer_bitacora(ruta, lectores.Saneador(None))["puertas"] == []


def test_informe_estado_corto(huellas, candado):
    foto = lectores.Sala(huellas, candado=str(candado)).foto()
    informe = ordenes.informe_estado(foto)
    assert 3 <= len(informe) <= 15
    assert informe[0].startswith("Fase 9")


# --- Servidor ------------------------------------------------------------------------------------

@pytest.fixture
def sala(huellas, candado):
    srv = servidor.crear(str(huellas), CLAVE, puerto=0, sondeo_s=0.2, candado=str(candado))
    hilo = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
    hilo.start()
    yield srv, huellas
    srv.shutdown()
    srv.server_close()


def pedir(srv, metodo, ruta, cuerpo=None, cookie=True, host=None, origen=True, cabeceras=None):
    puerto = srv.server_address[1]
    conexion = http.client.HTTPConnection("127.0.0.1", puerto, timeout=10)
    host = host or f"127.0.0.1:{puerto}"
    h = {"Host": host}
    if cookie:
        h["Cookie"] = f"sala={servidor.valor_cookie(CLAVE)}" if cookie is True else cookie
    if origen and metodo == "POST":
        h["Origin"] = f"http://{host}" if origen is True else origen
    datos = None
    if cuerpo is not None:
        datos = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode()
        h["Content-Type"] = "application/json"
    h.update(cabeceras or {})
    conexion.request(metodo, ruta, body=datos, headers=h)
    respuesta = conexion.getresponse()
    contenido = respuesta.read()
    conexion.close()
    return respuesta, contenido


def test_api_estado_con_cookie(sala):
    srv, _ = sala
    respuesta, contenido = pedir(srv, "GET", "/api/estado")
    assert respuesta.status == 200
    foto = json.loads(contenido)
    assert {a["nombre"] for a in foto["agentes"]} >= {"principal", "devops"}
    assert respuesta.getheader("Cache-Control") == "no-store"


@pytest.mark.parametrize("cookie", [False, "sala=falsa", "otra=" + "0" * 64])
def test_rechazo_sin_clave(sala, cookie):
    srv, _ = sala
    for ruta in ("/api/estado", "/api/eventos"):
        respuesta, _ = pedir(srv, "GET", ruta, cookie=cookie)
        assert respuesta.status == 401
    respuesta, _ = pedir(srv, "POST", "/api/orden", {"orden": "estado"}, cookie=cookie)
    assert respuesta.status == 401
    respuesta, _ = pedir(srv, "GET", "/", cookie=cookie)
    assert respuesta.status == 303 and respuesta.getheader("Location") == "/entrar"


def test_csp_y_cabeceras_en_todas_las_respuestas(sala):
    srv, _ = sala
    casos = [("GET", "/api/estado", True), ("GET", "/api/estado", False), ("GET", "/no-existe", True),
             ("GET", "/", False), ("POST", "/api/orden", True), ("PUT", "/api/orden", True)]
    for metodo, ruta, cookie in casos:
        respuesta, _ = pedir(srv, metodo, ruta, {"orden": "x"} if metodo != "GET" else None, cookie=cookie)
        assert respuesta.getheader("Content-Security-Policy") == servidor.CSP, (metodo, ruta)
        assert respuesta.getheader("X-Content-Type-Options") == "nosniff"
        assert respuesta.getheader("Referrer-Policy") == "no-referrer"
        assert respuesta.getheader("Server") == "sala"


def test_host_ajeno(sala):
    srv, _ = sala
    for host in ("evil.example", "127.0.0.1.nip.io:80", "sala.ts.net.evil.example", "localhost:1"):
        respuesta, _ = pedir(srv, "GET", "/api/estado", host=host)
        assert respuesta.status == 400, host
    respuesta, _ = pedir(srv, "GET", "/api/estado", host="pc.tail1234.ts.net")
    assert respuesta.status == 200


def test_post_sin_origen_o_ajeno(sala):
    srv, _ = sala
    respuesta, _ = pedir(srv, "POST", "/api/orden", {"orden": "estado"}, origen=False)
    assert respuesta.status == 403
    respuesta, _ = pedir(srv, "POST", "/api/orden", {"orden": "estado"}, origen="https://evil.example")
    assert respuesta.status == 403


def test_cuerpo_grande_y_tipo(sala):
    srv, _ = sala
    respuesta, _ = pedir(srv, "POST", "/api/orden", b'{"orden": "' + b"x" * 5000 + b'"}')
    assert respuesta.status == 413
    respuesta, _ = pedir(srv, "POST", "/api/orden", b"orden=estado",
                         cabeceras={"Content-Type": "application/x-www-form-urlencoded"})
    assert respuesta.status == 415


def test_entrar_y_limite_de_intentos(sala):
    srv, _ = sala
    respuesta, _ = pedir(srv, "POST", "/api/entrar", {"clave": "mala"}, cookie=False)
    assert respuesta.status == 401 and respuesta.getheader("Set-Cookie") is None
    respuesta, _ = pedir(srv, "POST", "/api/entrar", {"clave": CLAVE.decode()}, cookie=False)
    assert respuesta.status == 200
    cookie = respuesta.getheader("Set-Cookie")
    assert cookie.startswith(f"sala={servidor.valor_cookie(CLAVE)};")
    for atributo in ("HttpOnly", "Secure", "SameSite=Strict", "Path=/"):
        assert atributo in cookie
    for _ in range(config.SALA_INTENTOS_ENTRADA_MIN):
        respuesta, _ = pedir(srv, "POST", "/api/entrar", {"clave": "mala"}, cookie=False)
    assert respuesta.status == 429
    # Ni la buena entra mientras dura el bloqueo.
    respuesta, _ = pedir(srv, "POST", "/api/entrar", {"clave": CLAVE.decode()}, cookie=False)
    assert respuesta.status == 429


def test_estaticos_sin_salir_de_web(sala):
    srv, _ = sala
    for ruta in ("/../servidor.py", "/servidor.py", "/iconos/../../lectores.py", "/.oculto.js",
                 "/web/index.html", "/%2e%2e/servidor.py", "/a/b/c.js"):
        respuesta, contenido = pedir(srv, "GET", ruta)
        assert respuesta.status == 404, ruta
        assert b"import" not in contenido


def test_orden_estado(sala):
    srv, privado = sala
    respuesta, contenido = pedir(srv, "POST", "/api/orden", {"orden": "estado"})
    assert respuesta.status == 200
    informe = json.loads(contenido)["informe"]
    assert 1 <= len(informe) <= 15
    [registro] = [json.loads(x) for x in (privado / "sala" / "autorizaciones.jsonl").read_text().splitlines()]
    assert registro["orden"] == "estado" and registro["origen"] == "web" and registro["v"] == 2
    assert not (privado / "sala" / "cola_ordenes.jsonl").exists()


def test_pausar_en_dos_pasos(sala):
    srv, privado = sala
    respuesta, contenido = pedir(srv, "POST", "/api/orden", {"orden": "pausar"})
    paso1 = json.loads(contenido)
    assert respuesta.status == 200 and paso1["confirmar"] is True and paso1["token"]
    assert not (privado / "sala" / "pausa").exists()
    respuesta, contenido = pedir(srv, "POST", "/api/orden", {"orden": "pausar", "token": paso1["token"]})
    assert respuesta.status == 200 and json.loads(contenido)["hecha"] is True
    assert (privado / "sala" / "pausa").exists()
    assert oct((privado / "sala" / "pausa").stat().st_mode & 0o777) == "0o600"
    [cola] = [json.loads(x) for x in (privado / "sala" / "cola_ordenes.jsonl").read_text().splitlines()]
    assert set(cola) == {"v", "id", "ts", "origen", "orden", "args", "firma"}
    assert cola["v"] == 2 and cola["origen"] == "web" and cola["orden"] == "pausar"
    assert modulo_cola.firma_valida(cola, CLAVE)
    # El token no se reutiliza.
    respuesta, _ = pedir(srv, "POST", "/api/orden", {"orden": "pausar", "token": paso1["token"]})
    assert respuesta.status == 409
    # Un token de otra orden tampoco vale.
    _, contenido = pedir(srv, "POST", "/api/orden", {"orden": "pausar"})
    respuesta, _ = pedir(srv, "POST", "/api/orden", {"orden": "anular_pausa", "token": json.loads(contenido)["token"]})
    assert respuesta.status == 409
    _, contenido = pedir(srv, "POST", "/api/orden", {"orden": "anular_pausa"})
    pedir(srv, "POST", "/api/orden", {"orden": "anular_pausa", "token": json.loads(contenido)["token"]})
    assert not (privado / "sala" / "pausa").exists()
    assert len((privado / "sala" / "cola_ordenes.jsonl").read_text().splitlines()) == 2


def test_token_caducado(sala, monkeypatch):
    srv, _ = sala
    _, contenido = pedir(srv, "POST", "/api/orden", {"orden": "pausar"})
    token = json.loads(contenido)["token"]
    reloj = time.monotonic() + ordenes.CADUCIDAD_TOKEN_S + 1
    monkeypatch.setattr(ordenes.time, "monotonic", lambda: reloj)
    respuesta, _ = pedir(srv, "POST", "/api/orden", {"orden": "pausar", "token": token})
    assert respuesta.status == 409


def confirmar(srv, orden, args=None):
    _, contenido = pedir(srv, "POST", "/api/orden", {"orden": orden, "args": args or {}})
    paso1 = json.loads(contenido)
    assert paso1.get("confirmar") is True, paso1
    return pedir(srv, "POST", "/api/orden", {"orden": orden, "token": paso1["token"], "args": {"tarea": "9.9"}})


def leer_cola(privado):
    return [json.loads(x) for x in (privado / "sala" / "cola_ordenes.jsonl").read_text().splitlines()]


def test_ordenes_de_la_016_activas(sala):
    srv, privado = sala
    for orden, args in (("reanudar", {}), ("siguiente_tarea", {"tarea": "1.0"}), ("siguiente_tarea", {}),
                        ("orden_libre", {"texto": "Prioriza la 1.1 cuando acabes la 1.0"})):
        respuesta, contenido = confirmar(srv, orden, args)
        assert respuesta.status == 200 and json.loads(contenido)["hecha"] is True, (orden, contenido)
    cola = leer_cola(privado)
    assert [c["orden"] for c in cola] == ["reanudar", "siguiente_tarea", "siguiente_tarea", "orden_libre"]
    # En el paso 2 se ignoran los argumentos del cliente: manda lo validado en el paso 1.
    assert cola[1]["args"] == {"tarea": "1.0"} and cola[2]["args"] == {}
    assert all(modulo_cola.firma_valida(c, CLAVE) for c in cola)


def test_reanudar_quita_la_pausa(sala):
    srv, privado = sala
    confirmar(srv, "pausar")
    assert (privado / "sala" / "pausa").exists()
    confirmar(srv, "reanudar")
    assert not (privado / "sala" / "pausa").exists()


@pytest.mark.parametrize("orden, args, codigo", [
    ("borrar_todo", {}, 400),
    ("siguiente_tarea", {"tarea": "1.0; rm -rf /"}, 400),
    ("siguiente_tarea", {"tarea": "1.0", "extra": 1}, 400),
    ("orden_libre", {"texto": ""}, 400),
    ("orden_libre", {"texto": "x" * 501}, 400),
    ("orden_libre", {"texto": "dos\nlíneas"}, 400),
    ("orden_libre", {"texto": "usa ghp_" + "a" * 36}, 400),
    ("responder_puerta", {"tarea": "0.17", "puerta": 0, "opcion": "lo que quieras"}, 400),
    ("responder_puerta", {"tarea": "7.7", "puerta": 0, "opcion": "A"}, 409),
    ("responder_puerta", {"tarea": "0.17", "puerta": "0", "opcion": "A"}, 400),
])
def test_ordenes_rechazadas(sala, orden, args, codigo):
    srv, privado = sala
    respuesta, _ = pedir(srv, "POST", "/api/orden", {"orden": orden, "args": args})
    assert respuesta.status == codigo
    assert not (privado / "sala" / "cola_ordenes.jsonl").exists()


def test_responder_puerta_abierta(sala):
    srv, privado = sala
    srv.estado.ordenes.foto = lambda: {"puertas": [{"tarea": "0.17", "texto": "P1: publicar la release"}]}
    tarea = "0.17"
    respuesta, _ = pedir(srv, "POST", "/api/orden", {"orden": "responder_puerta",
                                                      "args": {"tarea": tarea, "puerta": 1, "opcion": "A"}})
    assert respuesta.status == 409
    respuesta, contenido = confirmar(srv, "responder_puerta", {"tarea": tarea, "puerta": 0, "opcion": "recomendada",
                                                               "nota": "De acuerdo con la recomendación"})
    assert respuesta.status == 200, contenido
    [entrada] = leer_cola(privado)
    assert entrada["args"]["opcion"] == "recomendada" and len(entrada["args"]["huella_puerta"]) == 16


def test_tope_de_ordenes_por_hora(sala, monkeypatch):
    srv, _ = sala
    monkeypatch.setattr(config, "SALA_ORDENES_HORA_MAX", 2)
    assert confirmar(srv, "reanudar")[0].status == 200
    assert confirmar(srv, "reanudar")[0].status == 200
    assert confirmar(srv, "reanudar")[0].status == 429


def test_firma_falsa_se_rechaza(sala):
    srv, privado = sala
    confirmar(srv, "orden_libre", {"texto": "legítima"})
    falsa = dict(leer_cola(privado)[0], id="otra", args={"texto": "falsificada"})
    with open(privado / "sala" / "cola_ordenes.jsonl", "a") as f:
        f.write(json.dumps(falsa) + "\n")
        f.write(json.dumps({"v": 1, "id": "vieja", "orden": "reanudar", "args": {}}) + "\n")
    limites = {"orden_libre_max": 500, "opcion_puerta_max": 200, "nota_puerta_max": 500}
    validas = modulo_cola.pendientes(privado / "sala", limites, clave=CLAVE)
    assert [v["args"]["texto"] for v in validas] == ["legítima"]
    hechas = [json.loads(x) for x in (privado / "sala" / "ordenes_hechas.jsonl").read_text().splitlines()]
    assert {(h["id"], h["resultado"]) for h in hechas} == {("otra", "rechazada"), ("vieja", "rechazada")}
    # Idempotente: una segunda lectura no vuelve a marcar.
    assert modulo_cola.pendientes(privado / "sala", limites, clave=CLAVE) == validas
    assert len((privado / "sala" / "ordenes_hechas.jsonl").read_text().splitlines()) == 2
    assert modulo_cola.marcar(privado / "sala", validas[0]["id"], "entregada") is True
    assert modulo_cola.marcar(privado / "sala", validas[0]["id"], "aplicada") is False
    assert modulo_cola.pendientes(privado / "sala", limites, clave=CLAVE) == []


def test_la_foto_lleva_el_estado_de_las_ordenes(sala):
    srv, privado = sala
    confirmar(srv, "reanudar")
    srv.estado.actualizar()
    filas = srv.estado.foto_actual()["ordenes"]
    assert filas and filas[0]["orden"] == "reanudar" and filas[0]["estado"] == "pendiente"


def test_para_la_sesion_sin_id_ni_hora():
    orden = {"id": "abc-123", "ts": "2026-12-08T03:14:00+01:00", "orden": "orden_libre", "args": {"texto": "hola"}}
    texto = modulo_cola.para_la_sesion(orden)
    assert "abc-123" not in texto and "03:14" not in texto and "<<<ORDEN\nhola\nORDEN>>>" in texto


def leer_sse(respuesta, hasta, limite_s):
    """Lee la respuesta SSE hasta que «hasta(evento, datos)» sea cierto o pase el límite."""
    fin = time.monotonic() + limite_s
    evento, datos = None, []
    while time.monotonic() < fin:
        linea = respuesta.fp.readline().decode("utf-8")
        if not linea:
            break
        linea = linea.rstrip("\n")
        if linea.startswith("event: "):
            evento = linea[7:]
        elif linea.startswith("data: "):
            datos.append(linea[6:])
        elif linea == "" and evento:
            if hasta(evento, json.loads("\n".join(datos))):
                return True
            evento, datos = None, []
    return False


def test_sse_entrega_un_evento_nuevo(sala):
    srv, privado = sala
    puerto = srv.server_address[1]
    conexion = http.client.HTTPConnection("127.0.0.1", puerto, timeout=5)
    conexion.request("GET", "/api/eventos", headers={"Host": f"127.0.0.1:{puerto}",
                                                     "Cookie": f"sala={servidor.valor_cookie(CLAVE)}"})
    respuesta = conexion.getresponse()
    assert respuesta.status == 200
    assert respuesta.getheader("Content-Type").startswith("text/event-stream")
    assert leer_sse(respuesta, lambda e, d: e == "foto", 3)
    fichero = next((privado / "sala").glob("eventos-*.jsonl"))
    nuevo = {"ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "evento": "PreToolUse",
             "agente": "calidad", "herramienta": "Bash", "resumen": "evento-nuevo-de-prueba", "uso_id": "zz"}
    inicio = time.monotonic()
    with open(fichero, "a", encoding="utf-8") as f:
        f.write(json.dumps(nuevo) + "\n")
    assert leer_sse(respuesta, lambda e, d: e == "evento" and d.get("resumen") == "evento-nuevo-de-prueba", 5)
    assert time.monotonic() - inicio < 2 * 0.2 + 1.0
    conexion.close()


def test_tope_de_clientes_sse(sala, monkeypatch):
    srv, _ = sala
    monkeypatch.setattr(config, "SALA_CLIENTES_SSE_MAX", 1)
    puerto = srv.server_address[1]
    cabeceras = {"Host": f"127.0.0.1:{puerto}", "Cookie": f"sala={servidor.valor_cookie(CLAVE)}"}
    primera = http.client.HTTPConnection("127.0.0.1", puerto, timeout=5)
    primera.request("GET", "/api/eventos", headers=cabeceras)
    assert primera.getresponse().status == 200
    respuesta, _ = pedir(srv, "GET", "/api/eventos")
    assert respuesta.status == 503
    primera.close()


def test_solo_escucha_en_127_0_0_1(sala):
    srv, _ = sala
    puerto = srv.server_address[1]
    escuchando = []
    for fichero in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            lineas = pathlib.Path(fichero).read_text().splitlines()[1:]
        except OSError:
            continue
        for linea in lineas:
            partes = linea.split()
            direccion, puerto_hex = partes[1].split(":")
            if int(puerto_hex, 16) == puerto and partes[3] == "0A":  # LISTEN
                escuchando.append(direccion)
    assert escuchando == ["0100007F"]


def test_rechaza_otros_hosts():
    with pytest.raises(ValueError):
        servidor.crear("/tmp", CLAVE, host="0.0.0.0", puerto=0)  # nosec B104 - se comprueba que se rechaza
    assert servidor.main(["--host", "0.0.0.0", "--puerto", "0"]) == 2  # nosec B104


def test_sin_clave_no_arranca(tmp_path):
    (tmp_path / "sala").mkdir()
    assert servidor.main(["--puerto", "0", "--privado", str(tmp_path)]) == 2
    (tmp_path / "sala" / "clave").write_bytes(CLAVE)
    (tmp_path / "sala" / "clave").chmod(0o644)
    assert servidor.main(["--puerto", "0", "--privado", str(tmp_path)]) == 2


def test_servidor_solo_biblioteca_estandar():
    estandar = set(sys.stdlib_module_names) | {"lectores", "ordenes", "cola", "src"}
    for nombre in ("servidor.py", "lectores.py", "ordenes.py", "preparar_terminos.py", "cola.py"):
        for linea in (SALA / nombre).read_text(encoding="utf-8").splitlines():
            if linea.startswith(("import ", "from ")):
                modulo = linea.split()[1].split(".")[0]
                assert modulo in estandar, (nombre, modulo)


def test_vigilante_de_memoria_solo_en_el_proceso_real(sala):
    srv, _ = sala
    assert srv.estado.vigilar_memoria is False
    srv.server_close()
    assert srv.estado.parar.is_set()


def test_scripts_de_arranque():
    for nombre in ("arrancar.sh", "parar.sh"):
        ruta = SALA / nombre
        assert os.access(ruta, os.X_OK)
        subprocess.run(["bash", "-n", str(ruta)], check=True)
    arrancar = (SALA / "arrancar.sh").read_text(encoding="utf-8")
    for limite in ("MemoryMax=", "CPUWeight=idle", "Nice=19", "IOSchedulingClass=idle", "nice -n 19", "ionice -c3"):
        assert limite in arrancar
    assert "funnel" not in arrancar and "0.0.0.0" not in arrancar


def test_arrancar_sin_carpeta_privada_sale_con_2(tmp_path):
    r = subprocess.run(["bash", str(SALA / "arrancar.sh")], capture_output=True, text=True,
                       env={**os.environ, "PHARMASIGNAL_PRIVADO": str(tmp_path / "no-existe")})
    assert r.returncode == 2


def test_herramientas_fuera_de_la_imagen_docker():
    assert "herramientas" in (RAIZ / ".dockerignore").read_text(encoding="utf-8").split()



# --- Revisión de seguridad intermedia (0.17) -----------------------------------

@pytest.mark.parametrize("contenido", ['{"pasos": "muchos"}', '{"pasos": null, "hechos": [1]}', "[1, 2]", "no es json"])
def test_progreso_malformado_no_rompe_la_foto(huellas, candado, contenido):
    (huellas / "progreso.json").write_text(contenido, encoding="utf-8")
    assert lectores.leer_progreso(str(huellas), "pharmasignal") is None
    lectores.Sala(huellas, candado=str(candado)).foto()


def test_eventos_con_campos_raros(tmp_path):
    (tmp_path / "eventos-2026-12-07.jsonl").write_text(
        '{"evento": "PreToolUse", "agente": ["x"], "uso_id": {"a": 1}, "ts": 5}\n', encoding="utf-8")
    eventos = lectores.Eventos(tmp_path)
    [evento] = eventos.sondear()
    assert all(isinstance(evento[k], str) for k in ("agente", "uso_id", "ts"))
    lectores.estado_agentes(list(eventos.lineas), lectores.definiciones_agentes())


def test_lineas_largas_con_secretos_y_tope(huellas):
    saneador = lectores.Saneador(str(huellas))
    token = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    assert token not in saneador.linea("x" * 140 + " " + token, 400)
    inicio = time.monotonic()
    saneador.linea("b" * 500_000, 400)
    assert time.monotonic() - inicio < 0.5


def test_acertar_no_gasta_intentos(sala):
    srv, _ = sala
    for _ in range(config.SALA_INTENTOS_ENTRADA_MIN - 1):
        pedir(srv, "POST", "/api/entrar", {"clave": "mala"}, cookie=False)
    respuesta, _ = pedir(srv, "POST", "/api/entrar", {"clave": CLAVE.decode()}, cookie=False)
    assert respuesta.status == 200
    respuesta, _ = pedir(srv, "POST", "/api/entrar", {"clave": CLAVE.decode()}, cookie=False)
    assert respuesta.status == 200


def test_ruta_con_nul_da_404(sala):
    srv, _ = sala
    import socket
    puerto = srv.server_address[1]
    with socket.create_connection(("127.0.0.1", puerto), timeout=5) as s:
        s.sendall(b"GET /a\x00b.js HTTP/1.1\r\nHost: 127.0.0.1:" + str(puerto).encode() + b"\r\nConnection: close\r\n\r\n")
        primera = s.makefile("rb").readline()
    assert primera.split()[1] in (b"400", b"404")


def test_conexiones_a_medias_tienen_tope(sala):
    import socket
    srv, _ = sala
    puerto = srv.server_address[1]
    antes = threading.active_count()
    zocalos = []
    for _ in range(srv.conexiones_max + 10):
        s = socket.create_connection(("127.0.0.1", puerto), timeout=2)
        s.sendall(b"GET /api/estado HTTP/1.1\r\n")
        zocalos.append(s)
    time.sleep(0.5)
    assert threading.active_count() - antes <= srv.conexiones_max
    for s in zocalos:
        s.close()
    assert srv.RequestHandlerClass.timeout == 10


def test_head_de_eventos_no_abre_el_flujo(sala):
    srv, _ = sala
    respuesta, contenido = pedir(srv, "HEAD", "/api/eventos")
    assert respuesta.status == 200 and contenido == b""


def test_informe_no_pinta_ramas_con_caracteres_raros():
    foto = {"hoja": [], "tareas": [], "puertas": [], "sin_integrar": ["fase0/0.1-x;rm -rf ~", "fase0/0.2-bien"]}
    informe = "\n".join(ordenes.informe_estado(foto))
    assert "rm -rf" not in informe and "fase0/0.2-bien" in informe


def test_hsts_y_permissions_policy(sala):
    srv, _ = sala
    respuesta, _ = pedir(srv, "GET", "/api/estado", host="sala.ejemplo.ts.net")
    assert "max-age=" in (respuesta.getheader("Strict-Transport-Security") or "")
    assert respuesta.getheader("Permissions-Policy")
    respuesta, _ = pedir(srv, "GET", "/api/estado")
    assert respuesta.getheader("Strict-Transport-Security") is None
    assert respuesta.getheader("Permissions-Policy")
