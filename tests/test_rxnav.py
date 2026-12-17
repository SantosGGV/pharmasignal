"""
Pruebas del cliente de RxNav (1.1). Sin red: una sesión falsa responde por ruta.
"""

import json
import sys
from pathlib import Path

import pytest
import requests

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

import config  # noqa: E402
from ingesta.fuentes import rxnav  # noqa: E402


class Resp:
    def __init__(self, cuerpo, estado=200, tipo="application/json"):
        self.status_code = estado
        self.headers = {"Content-Type": tipo}
        self._cuerpo = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode("utf-8")
        self.cerrada = False

    def iter_content(self, n):
        for i in range(0, len(self._cuerpo), n):
            yield self._cuerpo[i : i + n]

    def close(self):
        self.cerrada = True


class Sesion:
    """Responde con una lista de respuestas por llamada, o con una función."""

    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []

    def get(self, url, **kw):
        self.llamadas.append((url, kw))
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def cliente(tmp_path, respuestas, **kw):
    dormidas = []
    c = rxnav.Cliente(sesion=Sesion(respuestas), carpeta_cache=tmp_path / "cache",
                      reloj=lambda: 0.0, dormir=dormidas.append, **kw)
    c.dormidas = dormidas
    return c


VERSION = {"version": "01-Dec-2026", "apiVersion": "3.1"}


def con_version(tmp_path, respuestas):
    return cliente(tmp_path, [Resp(VERSION)] + list(respuestas))


def test_hay_que_fijar_la_version_antes_de_pedir_datos(tmp_path):
    c = cliente(tmp_path, [Resp({"idGroup": {}})])
    with pytest.raises(rxnav.ErrorRxNav, match="fijar la versión"):
        c.rxcui_por_cadena("aspirin")
    assert c._sesion.llamadas == []


def test_fijar_version_y_version_esperada(tmp_path):
    c = cliente(tmp_path, [Resp(VERSION)])
    assert c.fijar_version("01-Dec-2026") == "01-Dec-2026"
    c = cliente(tmp_path, [Resp(VERSION)])
    with pytest.raises(rxnav.ErrorRxNav, match="se esperaba"):
        c.fijar_version("01-Nov-2026")


def test_cambio_de_version_durante_la_descarga(tmp_path):
    c = cliente(tmp_path, [Resp(VERSION), Resp({"version": "01-Jan-2027"})])
    c.fijar_version()
    with pytest.raises(rxnav.ErrorRxNav, match="cambió de versión"):
        c.comprobar_version()


@pytest.mark.parametrize("busqueda", [2, 3, -1, "2", None])
def test_busqueda_aproximada_prohibida(tmp_path, busqueda):
    c = con_version(tmp_path, [])
    c.fijar_version()
    with pytest.raises(ValueError):
        c.rxcui_por_cadena("aspirin", busqueda)
    assert len(c._sesion.llamadas) == 1  # solo la de la versión


def test_no_hay_metodo_aproximado():
    assert not [n for n in dir(rxnav.Cliente) if "aprox" in n.lower() or "approx" in n.lower()]
    assert rxnav.BUSQUEDAS_PERMITIDAS == (0, 1)


def test_busqueda_envia_search_y_url_base(tmp_path):
    c = con_version(tmp_path, [Resp({"idGroup": {"name": "x", "rxnormId": ["1191"]}})])
    c.fijar_version()
    assert c.rxcui_por_cadena("aspirin", 1) == ["1191"]
    url, kw = c._sesion.llamadas[1]
    assert url == config.RXNORM_URL_BASE + "/rxcui.json"
    assert kw["params"] == {"name": "aspirin", "search": "1"}
    assert kw["allow_redirects"] is False
    assert kw["timeout"] == config.RXNORM_TIMEOUT_S


def test_sin_coincidencia_devuelve_lista_vacia(tmp_path):
    c = con_version(tmp_path, [Resp({"idGroup": {"name": "x"}})])
    c.fijar_version()
    assert c.rxcui_por_cadena("nadie") == []


@pytest.mark.parametrize("nombre", ["", "   ", "a\nb", "x" * 10_000, None, 5])
def test_nombres_no_validos_no_llegan_a_la_red(tmp_path, nombre):
    c = con_version(tmp_path, [])
    c.fijar_version()
    with pytest.raises(ValueError):
        c.rxcui_por_cadena(nombre)
    assert len(c._sesion.llamadas) == 1


@pytest.mark.parametrize("malo", [
    [],
    {"idGroup": []},
    {"idGroup": {"rxnormId": "161"}},
    {"idGroup": {"rxnormId": [161]}},
    {"idGroup": {"rxnormId": ["16a"]}},
])
def test_respuesta_de_ids_fuera_de_contrato(tmp_path, malo):
    c = con_version(tmp_path, [Resp(malo)])
    c.fijar_version()
    with pytest.raises(rxnav.ErrorRxNav):
        c.rxcui_por_cadena("aspirin")


def test_propiedades_validas_y_vacias(tmp_path):
    props = {"properties": {"rxcui": "1191", "name": "aspirin", "tty": "IN", "suppress": "N"}}
    c = con_version(tmp_path, [Resp(props), Resp({})])
    c.fijar_version()
    assert c.propiedades("1191") == {"rxcui": "1191", "name": "aspirin", "tty": "IN", "suppress": "N"}
    assert c.propiedades("999") is None


@pytest.mark.parametrize("props", [
    {"rxcui": "1", "name": "x", "tty": "IN", "suppress": "Q"},
    {"rxcui": "uno", "name": "x", "tty": "IN", "suppress": "N"},
    {"rxcui": "1", "name": "", "tty": "IN", "suppress": "N"},
    {"rxcui": "1", "name": "x", "tty": "i n", "suppress": "N"},
    "texto",
])
def test_propiedades_fuera_de_contrato(props):
    with pytest.raises(rxnav.ErrorRxNav):
        rxnav.validar_propiedades({"properties": props})


def test_relacionados_y_su_validacion():
    datos = {"relatedGroup": {"conceptGroup": [
        {"tty": "IN", "conceptProperties": [{"rxcui": "1", "name": "a", "tty": "IN"}]},
        {"tty": "MIN"},
    ]}}
    assert rxnav.validar_relacionados(datos) == {"IN": [("1", "a")]}
    assert rxnav.validar_relacionados({"relatedGroup": {}}) == {}
    for malo in (
        {"relatedGroup": {"conceptGroup": "x"}},
        {"relatedGroup": {"conceptGroup": [{"tty": "IN", "conceptProperties": [{"rxcui": "1", "name": "a", "tty": "MIN"}]}]}},
        {"relatedGroup": {"conceptGroup": [{"tty": "IN", "conceptProperties": [{"rxcui": "x", "name": "a", "tty": "IN"}]}]}},
        {"otra": 1},
    ):
        with pytest.raises(rxnav.ErrorRxNav):
            rxnav.validar_relacionados(malo)


def test_relacionados_pide_los_tty_ordenados(tmp_path):
    c = con_version(tmp_path, [Resp({"relatedGroup": {}})])
    c.fijar_version()
    c.relacionados("1", ("MIN", "IN"))
    assert c._sesion.llamadas[1][1]["params"] == {"tty": "IN MIN"}
    with pytest.raises(ValueError):
        c.relacionados("1", ())
    with pytest.raises(rxnav.ErrorRxNav):
        c.relacionados("uno", ("IN",))


def test_respuesta_que_no_es_json(tmp_path):
    c = con_version(tmp_path, [Resp(b"<html>", tipo="text/html")])
    c.fijar_version()
    with pytest.raises(rxnav.ErrorRxNav, match="JSON"):
        c.rxcui_por_cadena("aspirin")
    c = con_version(tmp_path / "otro", [Resp(b"no es json")])
    c.fijar_version()
    with pytest.raises(rxnav.ErrorRxNav, match="JSON"):
        c.rxcui_por_cadena("aspirin")
    assert not list((tmp_path / "otro" / "cache").glob("*.json"))  # lo roto no se cachea


def test_tope_de_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RXNORM_MAX_BYTES_RESPUESTA", 50)
    c = con_version(tmp_path, [Resp(b'{"idGroup": {"rxnormId": ["1"]}, "x": "' + b"a" * 200 + b'"}')])
    c.fijar_version()
    with pytest.raises(rxnav.ErrorRxNav, match="max_bytes"):
        c.rxcui_por_cadena("aspirin")


def test_redireccion_y_errores_no_se_reintentan(tmp_path):
    for estado in (301, 400, 404):
        c = con_version(tmp_path / str(estado), [Resp({}, estado=estado)])
        c.fijar_version()
        with pytest.raises(rxnav.ErrorRxNav, match=str(estado)):
            c.rxcui_por_cadena("aspirin")
        assert len(c._sesion.llamadas) == 2


def test_reintentos_con_espera_exponencial(tmp_path):
    ok = Resp({"idGroup": {"rxnormId": ["1"]}})
    c = con_version(tmp_path, [Resp({}, estado=503), requests.ConnectionError("x"), Resp({}, estado=429), ok])
    c.fijar_version()
    assert c.rxcui_por_cadena("aspirin") == ["1"]
    espera = config.RXNORM_ESPERA_REINTENTO_S
    assert [d for d in c.dormidas if d >= espera] == [espera, 2 * espera, 4 * espera]


def test_se_rinde_tras_los_reintentos(tmp_path):
    n = config.RXNORM_REINTENTOS + 1
    c = con_version(tmp_path, [Resp({}, estado=500) for _ in range(n)])
    c.fijar_version()
    with pytest.raises(rxnav.ErrorRxNav, match="no responde"):
        c.rxcui_por_cadena("aspirin")
    assert len(c._sesion.llamadas) == 1 + n


def test_ritmo_maximo(tmp_path):
    ahora = [0.0]
    dormidas = []

    def dormir(s):
        dormidas.append(s)
        ahora[0] += s

    c = rxnav.Cliente(
        sesion=Sesion([Resp(VERSION)] + [Resp({"idGroup": {}}) for _ in range(3)]),
        carpeta_cache=tmp_path / "c", reloj=lambda: ahora[0], dormir=dormir,
    )
    c.fijar_version()
    for i in range(3):
        c.rxcui_por_cadena(f"n{i}")
    # 4 peticiones al ritmo configurado: ni una por debajo del intervalo mínimo.
    assert sum(dormidas) == pytest.approx(3 / config.RXNORM_PETICIONES_POR_SEGUNDO)
    assert config.RXNORM_PETICIONES_POR_SEGUNDO <= 10


def test_cache_y_manifiesto(tmp_path):
    c = con_version(tmp_path, [Resp({"idGroup": {"rxnormId": ["1"]}})])
    c.fijar_version()
    assert c.rxcui_por_cadena("aspirin") == ["1"]
    assert c.rxcui_por_cadena("aspirin") == ["1"]  # sale de la caché
    assert c.peticiones == 2 and c.aciertos_cache == 1
    lineas = (tmp_path / "cache" / "manifiesto.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lineas) == 1
    e = json.loads(lineas[0])
    assert set(e) == {"bytes", "clave", "fecha", "sha256", "url", "version"}
    assert e["url"].startswith(config.RXNORM_URL_BASE) and e["version"] == "01-Dec-2026"
    assert len(e["sha256"]) == 64 and len(e["fecha"]) == 10
    # Un cliente nuevo reutiliza la caché con la misma versión...
    c2 = cliente(tmp_path, [Resp(VERSION)])
    c2.fijar_version()
    assert c2.rxcui_por_cadena("aspirin") == ["1"] and c2.peticiones == 1


def test_cache_corrupta_o_de_otra_version_se_vuelve_a_pedir(tmp_path):
    c = con_version(tmp_path, [Resp({"idGroup": {"rxnormId": ["1"]}})])
    c.fijar_version()
    c.rxcui_por_cadena("aspirin")
    fichero = next((tmp_path / "cache").glob("*.json"))
    fichero.write_bytes(b'{"idGroup": {"rxnormId": ["666"]}}')  # suma distinta
    c2 = cliente(tmp_path, [Resp(VERSION), Resp({"idGroup": {"rxnormId": ["1"]}})])
    c2.fijar_version()
    assert c2.rxcui_por_cadena("aspirin") == ["1"]
    # Otra versión de RxNorm: la entrada no vale.
    c3 = cliente(tmp_path, [Resp({"version": "01-Jan-2027"}), Resp({"idGroup": {"rxnormId": ["2"]}})])
    c3.fijar_version()
    assert c3.rxcui_por_cadena("aspirin") == ["2"]


def test_contrato_describe_las_cuatro_respuestas():
    assert set(rxnav.CONTRATO) == {"version", "ids", "propiedades", "relacionados"}
    assert all(v["ruta"].startswith("/") for v in rxnav.CONTRATO.values())
