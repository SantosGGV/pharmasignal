"""Pruebas estáticas de la web de la sala (0.17): CSP, sin código en línea, manifiesto, sw.js y demo."""
import json
import pathlib
import re
import sys

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
SALA = RAIZ / "herramientas" / "sala"
WEB = SALA / "web"
sys.path.insert(0, str(SALA))

import servidor  # noqa: E402

FICHEROS = sorted(p for p in WEB.rglob("*") if p.is_file())
TEXTO = [p for p in FICHEROS if p.suffix in (".html", ".css", ".js", ".svg", ".webmanifest", ".json")]
CLAVES_FOTO = {"generado", "tareas", "agentes", "delegaciones", "recursos", "puertas", "permisos", "eventos",
               "hoja", "historial", "sin_integrar", "estado_md", "pausa", "huellas", "ordenes", "autonomo"}


def sin_comentarios(p):
    t = p.read_text(encoding="utf-8")
    if p.suffix == ".js":
        t = re.sub(r"/\*.*?\*/", "", t, flags=re.S)
        t = re.sub(r"(?m)^\s*//.*$", "", t)
    elif p.suffix == ".css":
        t = re.sub(r"/\*.*?\*/", "", t, flags=re.S)
    elif p.suffix == ".html":
        t = re.sub(r"<!--.*?-->", "", t, flags=re.S)
    return t


def test_hay_web():
    nombres = {p.relative_to(WEB).as_posix() for p in FICHEROS}
    for esperado in ("index.html", "entrar.html", "app.css", "app.js", "entrar.js", "sw.js",
                     "manifest.webmanifest", "demo.json", "iconos/icono.svg"):
        assert esperado in nombres


@pytest.mark.parametrize("p", FICHEROS, ids=lambda p: p.relative_to(WEB).as_posix())
def test_lista_blanca_del_servidor(p):
    partes = p.relative_to(WEB).parts
    assert len(partes) == 1 or (len(partes) == 2 and partes[0] == "iconos")
    assert p.suffix in servidor.TIPOS
    assert not p.name.startswith(".")


@pytest.mark.parametrize("p", TEXTO, ids=lambda p: p.name)
def test_sin_urls_externas(p):
    t = sin_comentarios(p)
    if p.suffix == ".svg":  # el espacio de nombres de SVG no es un recurso
        t = t.replace("http://www.w3.org/2000/svg", "")
    assert not re.search(r"https?://", t)
    assert "//cdn" not in t and "@import" not in t


@pytest.mark.parametrize("p", [WEB / "index.html", WEB / "entrar.html"], ids=lambda p: p.name)
def test_html_sin_codigo_en_linea(p):
    t = sin_comentarios(p)
    for etiqueta in re.findall(r"<script\b[^>]*>", t):
        assert "src=" in etiqueta
    assert not re.search(r"<script\b[^>]*>\s*\S", re.sub(r"<script\b[^>]*src=[^>]*>\s*</script>", "", t))
    assert not re.search(r"<style\b", t)
    assert not re.search(r"\sstyle\s*=", t)
    assert not re.search(r"\son[a-z]+\s*=", t)
    assert "javascript:" not in t


@pytest.mark.parametrize("p", [WEB / "index.html", WEB / "entrar.html"], ids=lambda p: p.name)
def test_html_repite_la_csp(p):
    t = p.read_text(encoding="utf-8")
    m = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', t)
    assert m
    csp = m.group(1)
    for parte in ("script-src 'self'", "style-src 'self'", "img-src 'self' data:", "connect-src 'self'"):
        assert parte in csp
    assert "unsafe" not in csp


@pytest.mark.parametrize("p", sorted(WEB.glob("*.js")), ids=lambda p: p.name)
def test_js_sin_apis_peligrosas(p):
    t = sin_comentarios(p)
    for prohibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function",
                      "Function(", "setAttribute(\"style\"", "setAttribute('style'", "confirm(", "alert(",
                      "importScripts"):
        assert prohibido not in t, prohibido
    assert not re.search(r"set(Timeout|Interval)\(\s*[\"']", t)


def test_app_js_usa_credenciales_y_cabecera_json():
    t = (WEB / "app.js").read_text(encoding="utf-8")
    assert 'credentials: "same-origin"' in t
    assert "application/json" in t
    assert "EventSource" in t and "/api/eventos" in t


def test_manifiesto():
    m = json.loads((WEB / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert m["name"] and m["start_url"] and m["icons"]
    for icono in m["icons"]:
        assert (WEB / icono["src"]).is_file(), icono["src"]


def test_pngs_validos():
    for n in (192, 512):
        datos = (WEB / "iconos" / f"icono-{n}.png").read_bytes()
        assert datos[:8] == b"\x89PNG\r\n\x1a\n"
        assert int.from_bytes(datos[16:20], "big") == n


def test_sw_no_cachea_la_api():
    t = (WEB / "sw.js").read_text(encoding="utf-8")
    assert '"/api/"' in t or "'/api/'" in t
    carcasa = re.search(r"CARCASA\s*=\s*\[(.*?)\]", t, re.S).group(1)
    assert "/api" not in carcasa
    assert "demo.json" not in carcasa
    assert "cache.addAll" not in t.replace("c.addAll", "")  # solo la carcasa fija


def test_pie_y_tema():
    for nombre in ("index.html", "entrar.html"):
        t = (WEB / nombre).read_text(encoding="utf-8")
        assert "Una señal no es causalidad y una tasa de notificación no es una incidencia." in t
        assert 'lang="es"' in t
    assert "tema" in (WEB / "app.js").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in (WEB / "app.css").read_text(encoding="utf-8")


def test_demo_tiene_la_forma_de_la_foto():
    d = json.loads((WEB / "demo.json").read_text(encoding="utf-8"))
    assert set(d) == CLAVES_FOTO
    nombres = [a["nombre"] for a in d["agentes"]]
    assert nombres[0] == "principal" and nombres[-1] == "supervisor" and len(nombres) == 15
    estados = {"reposo", "pensando", "herramienta", "esperando", "permiso", "sin_respuesta", "no_disponible"}
    assert {a["estado"] for a in d["agentes"]} <= estados
    assert d["tareas"][0]["tarea"] == "9.1"
    assert d["puertas"] and d["delegaciones"]
    assert d["recursos"]["spark"] == {"en_curso": True, "fase": "curacion", "minutos": 4.0}
    assert set(d["recursos"]["memoria"]) == {"total_gb", "disponible_gb", "umbral_gb"}
    assert {"fase", "titulo", "fin", "retraso_dias", "tareas"} <= set(d["hoja"][0])
    assert all(h["ci"] is None for h in d["historial"])


def test_rutas_publicas_del_servidor():
    # La demo se abre como /index.html?demo=1: es un estático, sin cookie. "/" sí la pide.
    assert servidor.PUBLICAS == {"/": "index.html", "/entrar": "entrar.html"}
    assert (WEB / "index.html").is_file() and (WEB / "sw.js").is_file()


def test_ordenes_activadas_y_alineadas_con_la_cola():
    import cola
    js = (WEB / "app.js").read_text(encoding="utf-8")
    assert "Llega con la 0.16" not in js and "llega016" not in js and "501" not in js
    assert "disabled: true" not in js
    for orden in ("responder_puerta", "reanudar", "siguiente_tarea", "orden_libre", "pausar", "anular_pausa"):
        assert orden in cola.ORDENES and '"%s"' % orden in js
    assert cola.TAREA.pattern in js.replace("\\\\", "\\")
    for o in ("recomendada", "A", "B", "C", "D", "E", "F"):
        assert cola.OPCION.match(o) and '"%s"' % o in js
    assert "MAX_TEXTO = 500" in js
    assert "CI en rojo" in js


def test_demo_trae_ordenes_y_autonomo():
    d = json.loads((WEB / "demo.json").read_text(encoding="utf-8"))
    assert d["ordenes"] and len(d["ordenes"]) <= 10
    for o in d["ordenes"]:
        assert set(o) == {"id", "ts", "orden", "estado", "detalle"}
        assert o["estado"] in {"pendiente", "entregada", "aplicada", "rechazada"}
    assert d["autonomo"]["estado"] in {"trabajando", "esperando_limite", "pausado", "integrando", "parado",
                                       "puerta", "ci_rojo"}
    assert isinstance(d["autonomo"]["ci_rojo"], bool)
