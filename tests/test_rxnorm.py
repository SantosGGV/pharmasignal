"""
Pruebas de la normalización por principio activo (1.1). Sin red: un RxNav falso
con un pequeño catálogo de conceptos.
"""

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

import config  # noqa: E402
from ingesta.fuentes import equivalencias, rxnav, rxnorm  # noqa: E402


class RxNavFalso:
    """Catalogo: concepts {rxcui: (nombre, tty, suppress)}, nombres {(texto, busqueda): [rxcui]},
    rel {(rxcui, tty): [rxcui]}."""

    def __init__(self, conceptos, nombres, rel, version="v1"):
        self.c, self.n, self.r, self._v = conceptos, nombres, rel, version
        self.version = None
        self.consultas = []
        self.version_final = version

    def fijar_version(self, esperada=None):
        if esperada is not None and esperada != self._v:
            raise rxnav.ErrorRxNav("versión")
        self.version = self._v
        return self._v

    def comprobar_version(self):
        if self.version_final != self.version:
            raise rxnav.ErrorRxNav("cambió de versión")

    def rxcui_por_cadena(self, nombre, busqueda=0):
        assert busqueda in rxnav.BUSQUEDAS_PERMITIDAS
        self.consultas.append((nombre, busqueda))
        return list(self.n.get((nombre, busqueda), []))

    def propiedades(self, rxcui):
        if rxcui not in self.c:
            return None
        nombre, tty, sup = self.c[rxcui]
        return {"rxcui": rxcui, "name": nombre, "tty": tty, "suppress": sup}

    def relacionados(self, rxcui, ttys):
        salida = {}
        for tty in sorted(ttys):
            ids = self.r.get((rxcui, tty), [])
            if ids:
                salida[tty] = [(i, self.c[i][0]) for i in ids]
        return salida


def catalogo():
    c = {
        "1": ("aspirin", "IN", "N"),
        "2": ("caffeine", "IN", "N"),
        "3": ("acetaminophen", "IN", "N"),
        "4": ("aspirin / caffeine", "MIN", "N"),
        "5": ("aspirin 100 MG Oral Tablet", "SCD", "N"),
        "6": ("Bayer", "BN", "N"),
        "7": ("aspirin 5 MG", "SCD", "O"),
        "8": ("aspirin / caffeine 100 MG", "SCD", "N"),
        "9": ("Mixto", "BN", "N"),
        "10": ("caffeine 10 MG", "SCD", "N"),
        "11": ("Mal", "SCD", "N"),
    }
    n = {
        ("aspirin", 0): ["1"], ("caffeine", 0): ["2"], ("acetaminophen", 0): ["3"],
        ("aspirin / caffeine", 0): ["4"],
        ("aspirin 100 mg oral tablet", 0): ["5"],
        ("bayer", 1): ["6"],               # solo la búsqueda normalizada lo encuentra
        ("viejo", 0): ["7"],               # no vigente
        ("mixto", 0): ["9"],
        ("dos", 0): ["1", "3"],            # dos principios activos
        ("combo", 0): ["8"],
        ("aspirin tablet", 0): [],
        ("tablet aspirin", 0): ["3"],      # primera palabra: no se quita
        ("mal", 0): ["11"],
    }
    r = {
        ("5", "IN"): ["1"],
        ("6", "IN"): ["1"],
        ("8", "IN"): ["1", "2"], ("8", "MIN"): ["4"],
        ("4", "IN"): ["1", "2"],
        ("9", "IN"): ["1", "3"], ("9", "MIN"): [],
        ("10", "IN"): ["2"],
        ("11", "IN"): ["1", "2"], ("11", "MIN"): [],   # varios IN sin MIN
    }
    return c, n, r


@pytest.fixture
def rx():
    return RxNavFalso(*catalogo())


def res(rx, clave, campo):
    return rxnorm.Resolutor(rx).resolver(clave, campo)


# --- claves ---------------------------------------------------------------
def test_normalizar_clave():
    assert rxnorm.normalizar_clave('  "Aspirin   ACID" ') == "aspirin acid"
    assert rxnorm.normalizar_clave("") is None
    assert rxnorm.normalizar_clave("   ") is None
    assert rxnorm.normalizar_clave(None) is None
    assert rxnorm.normalizar_clave("a\x00b") is None
    assert rxnorm.normalizar_clave("x" * (config.RXNORM_CLAVE_MAX_CARACTERES + 1)) is None


def test_clave_prod_ai_es_independiente_del_orden():
    assert rxnorm.clave_prod_ai("CAFFEINE\\ASPIRIN") == rxnorm.clave_prod_ai("aspirin \\ caffeine \\ aspirin")
    assert rxnorm.clave_prod_ai("aspirin\\") == "aspirin"
    assert rxnorm.clave_prod_ai("\\ \\") is None


def test_quitar_formas():
    assert rxnorm.quitar_formas("aspirin tablet") == "aspirin"
    assert rxnorm.quitar_formas("aspirin 100 mg tablets") == "aspirin 100 mg"
    assert rxnorm.quitar_formas("aspirin") is None
    assert rxnorm.quitar_formas("tablet aspirin") is None  # la primera palabra no se quita
    assert rxnorm.quitar_formas("tablet") is None
    assert rxnorm.quitar_formas("tablet tablet") == "tablet"
    assert rxnorm.quitar_formas("aspirin tabletas") is None  # solo palabra completa
    assert rxnorm.quitar_formas("aspirin sodium") is None  # las sales no son forma


def test_candidatos_ordenados_por_volumen():
    filas = [("aspirin", "ASPIRIN", 5), ("caffeine", None, 10), ("aspirin", "", 2), ("", "x", 1)]
    assert rxnorm.candidatos(filas) == [
        ("caffeine", "drugname_norm", 10),
        ("aspirin", "drugname_norm", 7),
        ("aspirin", "prod_ai", 5),
        ("x", "prod_ai", 1),
    ]
    with pytest.raises(ValueError):
        rxnorm.candidatos([("a", None, -1)])


# --- cascada ----------------------------------------------------------------
def test_in_exacto(rx):
    r = res(rx, "aspirin", "drugname_norm")
    assert (r["estado"], r["rxcui_pa"], r["metodo"]) == ("ok", "1", "nombre")
    assert r["ingredientes"] == {"1": "aspirin"}


def test_prod_ai_exacto(rx):
    r = res(rx, "aspirin", "prod_ai")
    assert (r["estado"], r["rxcui_pa"], r["metodo"]) == ("ok", "1", "prod_ai")


def test_producto_se_resuelve_a_su_in(rx):
    r = res(rx, "aspirin 100 mg oral tablet", "drugname_norm")
    assert (r["estado"], r["rxcui_pa"]) == ("ok", "1")


def test_marca_por_busqueda_normalizada(rx):
    r = res(rx, "bayer", "drugname_norm")
    assert (r["estado"], r["rxcui_pa"], r["metodo"]) == ("ok", "1", "nombre_norm")
    assert ("bayer", 0) in rx.consultas and ("bayer", 1) in rx.consultas
    assert all(b in (0, 1) for _, b in rx.consultas)


def test_no_vigente_queda_sin_mapear(rx):
    assert res(rx, "viejo", "drugname_norm")["estado"] == "sin_pa"


def test_dos_principios_activos_es_ambiguo(rx):
    assert res(rx, "dos", "drugname_norm")["estado"] == "ambiguo"
    assert res(rx, "mixto", "drugname_norm")["estado"] == "ambiguo"  # varios IN sin MIN en la marca


def test_varios_in_sin_min_es_ambiguo(rx):
    assert res(rx, "mal", "drugname_norm")["estado"] == "ambiguo"


def test_producto_combinado_se_resuelve_a_su_min(rx):
    r = res(rx, "combo", "drugname_norm")
    assert (r["estado"], r["rxcui_pa"]) == ("ok", "4")
    assert r["ingredientes"] == {"1": "aspirin", "2": "caffeine"}


# --- PIN y MIN (dictamen final de la 1.1, 4.1 y C2) -----------------------------
def _con_pin(rx, n_min):
    """Un PIN («aspirin sodium») con un IN y `n_min` combinaciones MIN relacionadas, más una marca."""
    rx.c["20"] = ("aspirin sodium", "PIN", "N")
    rx.n[("aspirin sodium", 0)] = ["20"]
    rx.r[("20", "IN")] = ["1"]
    ids = []
    for i in range(n_min):
        id_min = str(100 + i)
        rx.c[id_min] = (f"aspirin / otro{i}", "MIN", "N")
        rx.r[(id_min, "IN")] = ["1", "2"]
        ids.append(id_min)
    rx.r[("20", "MIN")] = ids


def test_pin_con_catorce_min_se_resuelve_a_su_in(rx):
    _con_pin(rx, 14)
    for campo in ("drugname_norm", "prod_ai"):
        r = res(rx, "aspirin sodium", campo)
        assert (r["estado"], r["rxcui_pa"]) == ("ok", "1")
        assert r["ingredientes"] == {"1": "aspirin"}
    # Pide lo mismo que antes (IN y MIN en una petición): la caché de RxNav sirve para regenerar sin red.
    assert rxnorm.Resolutor(rx)._principio("20") == ("ok", "1", {"1": "aspirin"})


def test_pin_sin_min_y_con_un_min_da_su_in(rx):
    for n_min in (0, 1):
        rx2 = RxNavFalso(*catalogo())
        _con_pin(rx2, n_min)
        assert res(rx2, "aspirin sodium", "drugname_norm")["rxcui_pa"] == "1"


def test_pin_con_dos_in_es_ambiguo_y_sin_in_queda_sin_mapear(rx):
    _con_pin(rx, 3)
    rx.r[("20", "IN")] = ["1", "2"]
    assert res(rx, "aspirin sodium", "drugname_norm")["estado"] == "ambiguo"
    rx.r[("20", "IN")] = []
    assert res(rx, "aspirin sodium", "drugname_norm")["estado"] == "sin_pa"


def test_pin_no_vigente_queda_sin_mapear(rx):
    _con_pin(rx, 2)
    rx.c["20"] = ("aspirin sodium", "PIN", "O")
    assert res(rx, "aspirin sodium", "drugname_norm")["estado"] == "sin_pa"


def test_marca_con_un_min_da_el_min_y_con_dos_es_ambiguo(rx):
    # El control de MIN se queda para los productos: una marca con un MIN da el MIN...
    rx.c["30"] = ("Aspirex", "BN", "N")
    rx.n[("aspirex", 0)] = ["30"]
    rx.r[("30", "IN")] = ["1", "2"]
    rx.r[("30", "MIN")] = ["4"]
    r = res(rx, "aspirex", "drugname_norm")
    assert (r["estado"], r["rxcui_pa"]) == ("ok", "4")
    # ...y con dos MIN es ambiguo.
    rx.c["31"] = ("aspirin / caffeine / otro", "MIN", "N")
    rx.r[("31", "IN")] = ["1", "2", "3"]
    rx.r[("30", "MIN")] = ["4", "31"]
    assert res(rx, "aspirex", "drugname_norm")["estado"] == "ambiguo"


def test_sin_forma_solo_si_el_exacto_falla(rx):
    rx.n[("aspirin tablet", 0)] = []
    r = res(rx, "aspirin tablet", "drugname_norm")
    assert (r["estado"], r["rxcui_pa"], r["metodo"]) == ("ok", "1", "nombre_sin_forma")


def test_sin_forma_no_quita_la_primera_palabra(rx):
    r = res(rx, "tablet aspirin", "drugname_norm")
    assert r["rxcui_pa"] == "3" and r["metodo"] == "nombre"
    assert ("aspirin", 0) not in rx.consultas


def test_sin_forma_distinto_del_exacto_es_ambiguo(rx):
    rx.n[("caffeine tablet", 0)] = ["2"]
    r = res(rx, "caffeine tablet", "drugname_norm")
    assert r["estado"] == "ok"  # misma respuesta que sin forma ("caffeine"): consistente
    rx.n[("aspirin tablet", 0)] = ["3"]  # el exacto da paracetamol y sin forma da aspirina
    assert res(rx, "aspirin tablet", "drugname_norm")["estado"] == "ambiguo"


def test_nada_aproximado_en_la_cascada(rx):
    assert res(rx, "aspirn", "drugname_norm")["estado"] == "sin_pa"
    assert {b for _, b in rx.consultas} <= {0, 1}


def test_combinacion_prod_ai_todo_o_nada(rx):
    r = res(rx, rxnorm.clave_prod_ai("caffeine\\aspirin"), "prod_ai")
    assert (r["estado"], r["rxcui_pa"], r["metodo"]) == ("ok", "4", "prod_ai")
    r = res(rx, rxnorm.clave_prod_ai("caffeine\\desconocido"), "prod_ai")
    assert r["estado"] == "sin_pa" and r["rxcui_pa"] is None
    r = res(rx, rxnorm.clave_prod_ai("aspirin\\dos"), "prod_ai")
    assert r["estado"] == "ambiguo"


def test_combinacion_sin_min_en_rxnorm_queda_sin_mapear(rx):
    rx.n[("aspirin / acetaminophen", 0)] = []
    r = res(rx, rxnorm.clave_prod_ai("aspirin\\acetaminophen"), "prod_ai")
    assert r["estado"] == "sin_pa"


def test_combinacion_cuyo_min_no_coincide_no_se_acepta(rx):
    # El MIN encontrado por nombre tiene otros ingredientes: no vale.
    rx.n[("aspirin / acetaminophen", 0)] = ["4"]
    assert res(rx, rxnorm.clave_prod_ai("aspirin\\acetaminophen"), "prod_ai")["estado"] == "sin_pa"


def test_combinacion_de_un_solo_ingrediente_repetido(rx):
    r = res(rx, "aspirin", "prod_ai")
    assert r["rxcui_pa"] == "1"


def test_campo_desconocido(rx):
    with pytest.raises(ValueError):
        res(rx, "aspirin", "otro")


# --- descargar, construir, asignar, cobertura -----------------------------
def descargado(rx):
    cands = [("aspirin", "drugname_norm", 10), ("dos", "drugname_norm", 4), ("nada", "drugname_norm", 3),
             (rxnorm.clave_prod_ai("caffeine\\aspirin"), "prod_ai", 2), ("bayer", "drugname_norm", 1)]
    return rxnorm.descargar(rx, cands)


def test_descargar_cuenta_y_separa(rx):
    d = descargado(rx)
    assert d["version"] == "v1"
    assert d["cuentas"]["drugname_norm"] == {"ok": 2, "ambiguo": 1, "sin_pa": 1}
    assert d["cuentas"]["prod_ai"] == {"ok": 1, "ambiguo": 0, "sin_pa": 0}
    assert sorted(f[0] for f in d["equivalencias"]) == ["aspirin", "aspirin\\caffeine", "bayer", "dos"]
    assert ("dos", "drugname_norm", "0", "ambiguo") in d["equivalencias"]
    assert "0" not in d["unidades"]
    assert d["unidades"] == {"1": ["aspirin"], "4": ["aspirin", "caffeine"]}


def test_descargar_falla_si_la_version_cambia(rx):
    rx.version_final = "v2"
    with pytest.raises(rxnav.ErrorRxNav):
        descargado(rx)
    rx2 = RxNavFalso(*catalogo())
    with pytest.raises(rxnav.ErrorRxNav):
        rxnorm.descargar(rx2, [], version_esperada="otra")


def test_construir_y_leer_en_circuito_cerrado(rx, tmp_path):
    d = descargado(rx)
    meta = rxnorm.construir(tmp_path / "dic", d, "2026-12-17")
    assert meta["version_rxnorm"] == "v1"
    assert rxnorm.contrato(tmp_path / "dic", exigir_version=True)["fecha"] == "2026-12-17"
    tabla, unidades, _ = equivalencias.leer(tmp_path / "dic")
    assert unidades == {"1": "aspirin", "4": "aspirin / caffeine"}
    # La grafía no se versiona, solo su huella.
    contenido = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "dic").glob("equivalencias_*.tsv"))
    assert "aspirin" not in contenido and "bayer" not in contenido
    # Determinista: reconstruir da los mismos bytes.
    rxnorm.construir(tmp_path / "dic2", d, "2026-12-17")
    for f in (tmp_path / "dic").iterdir():
        assert f.read_bytes() == (tmp_path / "dic2" / f.name).read_bytes()


def tabla_de(rx, tmp_path):
    rxnorm.construir(tmp_path, descargado(rx), "2026-12-17")
    return equivalencias.leer(tmp_path)[0]


def test_asignar_origenes_y_conflicto(rx, tmp_path):
    t = tabla_de(rx, tmp_path)
    assert rxnorm.asignar("aspirin", None, t) == ("1", "nombre")
    assert rxnorm.asignar("BAYER", None, t) == ("1", "nombre")
    assert rxnorm.asignar("nada", "caffeine\\aspirin", t) == ("4", "prod_ai")
    # prod_ai y nombre discrepan: gana prod_ai y se marca.
    assert rxnorm.asignar("aspirin", "caffeine\\aspirin", t) == ("4", "conflicto")
    assert rxnorm.asignar("dos", None, t) == (None, "ambiguo")  # ambiguo, sin principio activo
    assert rxnorm.asignar("nada", None, t) is None  # sin_pa: no está en el diccionario
    assert rxnorm.asignar(None, None, t) is None


def test_ambiguo_deja_seguir_la_cascada(rx, tmp_path):
    t = tabla_de(rx, tmp_path)
    # nombre ambiguo con prod_ai resuelto: gana prod_ai, sin conflicto.
    assert rxnorm.asignar("dos", "caffeine\\aspirin", t) == ("4", "prod_ai")
    # Nombre ambiguo y prod_ai sin entrada: ambiguo.
    assert rxnorm.asignar("dos", "nada", t) == (None, "ambiguo")


def test_ambiguo_en_el_diccionario_no_cuenta_como_cubierto(rx, tmp_path):
    t = tabla_de(rx, tmp_path)
    c = rxnorm.cobertura([("dos", None, 3), ("dos", "caffeine\\aspirin", 1), ("aspirin", "caffeine\\aspirin", 2)], t)
    assert c["filas_con_pa"] == 3 and c["filas_total"] == 6
    assert c["por_origen"] == {"conflicto": 2, "prod_ai": 1}
    assert c["filas_solapadas"] == 2  # la fila con nombre ambiguo no cuenta como solape


def test_ambiguo_cumple_el_formato_del_diccionario(tmp_path):
    equivalencias.escribir(tmp_path, [("x", "prod_ai", "0", "ambiguo")], {}, "v1", "2026-12-17")
    t, u, _ = equivalencias.leer(tmp_path)
    assert t[(equivalencias.huella("x"), "prod_ai")] == ("0", "ambiguo") and u == {}


def test_asignar_sin_forma(rx, tmp_path):
    rx.n[("aspirin tablet", 0)] = []
    d = rxnorm.descargar(rx, [("aspirin tablet", "drugname_norm", 1)])
    rxnorm.construir(tmp_path, d, "2026-12-17")
    t = equivalencias.leer(tmp_path)[0]
    assert rxnorm.asignar("aspirin tablet", None, t) == ("1", "nombre_sin_forma")


def test_cobertura(rx, tmp_path):
    t = tabla_de(rx, tmp_path)
    filas = [("aspirin", None, 90), ("nada", None, 5), ("dos", None, 3), ("aspirin", "caffeine\\aspirin", 2)]
    c = rxnorm.cobertura(filas, t)
    assert c["filas_total"] == 100 and c["filas_con_pa"] == 92
    assert c["cobertura"] == pytest.approx(0.92)
    assert c["cumple"] is False  # nada se excluye del denominador: ni «nada» ni los ambiguos
    assert c["por_origen"] == {"conflicto": 2, "nombre": 90}
    assert c["filas_solapadas"] == 2 and c["filas_conflicto"] == 2 and c["tasa_conflicto"] == 1.0
    assert c["claves_total"] == 4 and c["claves_con_pa"] == 2
    assert rxnorm.cobertura([("aspirin", None, 96), ("nada", None, 4)], t)["cumple"] is True
    assert rxnorm.cobertura([], t)["cumple"] is False
    with pytest.raises(ValueError):
        rxnorm.cobertura([("a", None, -1)], t)


def test_contrato_del_diccionario_del_repo():
    meta = rxnorm.contrato()
    assert meta["version_rxnorm"]
    if meta["version_rxnorm"] == "pendiente":
        with pytest.raises(ValueError):
            rxnorm.contrato(exigir_version=True)


def test_contrato_falla_si_se_toca_un_fichero(rx, tmp_path):
    rxnorm.construir(tmp_path, descargado(rx), "2026-12-17")
    f = next(p for p in tmp_path.glob("equivalencias_*.tsv") if p.stat().st_size > 40)
    f.write_bytes(f.read_bytes() + b"x\n")
    with pytest.raises(ValueError):
        rxnorm.contrato(tmp_path)


# --- orden de línea de comandos (sin red y sin Spark) ------------------------
def _mini_drug_curado(carpeta):
    import pyarrow as pa
    from deltalake import write_deltalake

    tabla = pa.table({
        "role_cod": ["PS", "PS", "PS", "SS", "PS"],
        "drugname_norm": ["ASPIRIN", "ASPIRIN", "TYLENOL", "IBUPROFEN", "NADA"],
        "prod_ai_norm": ["ACETYLSALICYLIC ACID", "ACETYLSALICYLIC ACID", None, "IBUPROFEN", None],
    })
    write_deltalake(str(carpeta), tabla)


def test_filas_ps_agrupa_solo_ps(tmp_path):
    _mini_drug_curado(tmp_path / "drug_curado")
    filas = rxnorm.filas_ps(tmp_path / "drug_curado")
    assert sorted(filas, key=lambda f: f[0]) == [
        ("ASPIRIN", "ACETYLSALICYLIC ACID", 2),
        ("NADA", None, 1),
        ("TYLENOL", None, 1),
    ]


def test_main_solo_candidatos_no_usa_red(tmp_path, capsys, monkeypatch):
    _mini_drug_curado(tmp_path / "drug_curado")

    def sin_red(*a, **k):
        raise AssertionError("--solo-candidatos no debe crear el cliente de RxNav")

    monkeypatch.setattr(rxnav, "Cliente", sin_red)
    assert rxnorm.main(["--drug-curado", str(tmp_path / "drug_curado"), "--solo-candidatos"]) == 0
    salida = capsys.readouterr().out
    assert "Filas PS: 4" in salida
    assert "combinaciones: 3" in salida
    assert "claves a resolver:" in salida


def test_main_pasa_la_version_esperada_y_para_si_no_coincide(tmp_path, monkeypatch):
    _mini_drug_curado(tmp_path / "drug_curado")
    falso = RxNavFalso(*catalogo(), version="07-Dec-2026")
    monkeypatch.setattr(rxnav, "Cliente", lambda: falso)
    args = ["--drug-curado", str(tmp_path / "drug_curado"), "--salida", str(tmp_path / "eq")]
    # Otra versión: se para antes de pedir nada y no escribe el diccionario.
    with pytest.raises(rxnav.ErrorRxNav):
        rxnorm.main(args + ["--version-esperada", "01-Jan-2027"])
    assert falso.consultas == [] and not (tmp_path / "eq").exists()
    # La misma versión: sigue y escribe el diccionario con esa versión.
    falso.peticiones = falso.aciertos_cache = 0
    assert rxnorm.main(args + ["--version-esperada", "07-Dec-2026"]) == 0
    assert equivalencias.verificar(tmp_path / "eq")["version_rxnorm"] == "07-Dec-2026"
