"""Pruebas de src/analisis/medir_normalizacion.py (1.1, paso 1).

Tablas Delta de juguete en una carpeta temporal y cifras calculadas a mano.
Los nombres de fármaco son inventados y llevan el prefijo «qq», para comprobar
que ninguna grafía llega en claro al JSON de salida.

Casos límite: tabla vacía, casillas a cero (b = 0 y c = 0), una sola clave,
volúmenes muy desequilibrados y el borde exacto de un nivel de volumen.
"""
import json
import pathlib

import pyarrow as pa
import pytest
from deltalake import write_deltalake

from src import config, lanzador
from src.analisis import medir_normalizacion as mn
from ingesta.fuentes import equivalencias  # src/ queda en el path al importar el módulo medido


# ── Datos de juguete ──────────────────────────────────────────────────────────

# (rol, drugname_norm, prod_ai, trimestre). Cuentas a mano en cada prueba.
FILAS_DRUG = [
    ("PS", "qqalfa", "QQALFA", "2020q1"),
    ("PS", "qqalfa", "QQALFA", "2020q1"),
    ("PS", "qqalfa", None, "2020q1"),
    ("PS", "qqalfa", "QQALFA", "2020q2"),
    ("PS", "qqalfa", "QQALFA", "2020q2"),
    ("PS", "qqalfa", "  ", "2020q2"),           # prod_ai en blanco: no cuenta
    ("PS", "qqalfa ", "QQALFA", "2020q1"),      # espacio final; se fusiona con «qqalfa»
    ("PS", "qqalfa ", "QQALFA", "2020q1"),
    ("PS", "qqbeta-", None, "2020q2"),          # guion final; «qqbeta» no existe
    ("PS", "qqgamma (x", "QQGAMMA\\QQDELTA", "2020q2"),  # paréntesis sin cerrar; combinación
    ("PS", "qqdelta. ", "qqdelta", "2020q1"),   # espacio y punto final; «qqdelta» existe
    ("PS", "qqdelta", " qqdelta ", "2020q2"),
    ("SS", "qqepsilon ", None, "2020q1"),       # no es PS: solo cuenta en todos los roles
    ("SS", "qqepsilon ", None, "2020q1"),
    ("C", "qqzeta", None, "2020q2"),
]


def tabla_drug(filas, con_pa=None):
    columnas = {
        "primaryid": [str(i) for i in range(len(filas))],
        "rol": [f[0] for f in filas],
        "drugname_norm": [f[1] for f in filas],
        "prod_ai": [f[2] for f in filas],
        "trimestre": [f[3] for f in filas],
    }
    if con_pa is not None:
        columnas["principio_activo"] = [p for p, _ in con_pa]
        columnas["pa_origen"] = [o for _, o in con_pa]
    esquema = pa.schema([(n, pa.string()) for n in columnas])
    return pa.table(columnas, schema=esquema)


def fila_senal(farmaco, pt, a_real, n_f, n_r, n, es_senal, ror_sig=True):
    """Fila de la tabla de señales como la escribe prr_ror.py (+0,5 en a, b y c; d = N − a − b − c + 0,5)."""
    a = a_real + 0.5
    b = n_f - a_real + 0.5
    c = n_r - a_real + 0.5
    d = n - a - b - c + 0.5
    return {"farmaco": farmaco, "pt_norm": pt, "a": a, "b": b, "c": c, "d": d,
            "es_senal": es_senal, "ror_significativo": ror_sig}


def tabla_senales(filas, clave="drugname_norm"):
    t = pa.Table.from_pylist(filas)
    return t.rename_columns([clave if n == "farmaco" else n for n in t.column_names])


def tabla_senales_pa(filas, tipos=None, rxcui="1"):
    """Tabla por principio activo como la escribe prr_ror.py (paso 7): unidad_tipo, unidad y
    rxcui_pa. `tipos` da el unidad_tipo de cada unidad; por defecto, «sin_pa» (grafía sin
    principio activo, con rxcui_pa nulo). Las de principio activo llevan el RxCUI `rxcui`."""
    tipos = tipos or {}
    t = tabla_senales(filas, clave="unidad")
    tipos_filas = [tipos.get(u, "sin_pa") for u in t["unidad"].to_pylist()]
    t = t.add_column(0, "unidad_tipo", pa.array(tipos_filas, pa.string()))
    return t.add_column(2, "rxcui_pa", pa.array([rxcui if x == "principio_activo" else None
                                                 for x in tipos_filas], pa.string()))


# Antes: «qqalfa» y «qqalfa » son dos claves. N = 20. R1 tiene 9 reportes.
ANTES = [
    fila_senal("qqalfa", "R1", 3, 5, 9, 20, False),
    fila_senal("qqalfa ", "R1", 3, 4, 9, 20, True),
    fila_senal("qqbeta", "R1", 3, 3, 9, 20, True),   # b real = 0
    fila_senal("qqbeta", "R2", 3, 3, 3, 20, True),   # b real = 0 y c real = 0
]
# Después: las dos grafías se juntan (n_f = 9, a = 6). «qqbeta» no cambia.
DESPUES = [
    fila_senal("qqalfa", "R1", 6, 9, 9, 20, True),
    fila_senal("qqbeta", "R1", 3, 3, 9, 20, True),
    fila_senal("qqbeta", "R2", 3, 3, 3, 20, True),
]


@pytest.fixture
def capas(tmp_path):
    plata, oro = tmp_path / "plata", tmp_path / "oro"
    write_deltalake(str(plata / "drug_curado"), tabla_drug(FILAS_DRUG))
    write_deltalake(str(oro / "senales_prr_ror"), tabla_senales(ANTES))
    write_deltalake(str(oro / "senales_prr_ror"), tabla_senales(DESPUES), mode="overwrite")
    return {"plata": str(plata), "oro": str(oro), "comparaciones": str(tmp_path / "comparaciones")}


@pytest.fixture
def candado(tmp_path):
    return str(tmp_path / "candado" / "pipeline.lock")


# ── Claves que cubren un nivel de volumen ─────────────────────────────────────

@pytest.mark.parametrize("volumenes, esperado", [
    # 90 + 5 = 95 ≥ 95 → 2; 90 + 5 + 3 + 1 = 99 → 4; todas → 5.
    ([90, 5, 3, 1, 1], {"0.95": 2, "0.99": 4, "1.0": 5}),
    # Borde exacto: 95 de 100 ya cubre el 95 % (≥).
    ([5, 95], {"0.95": 1, "0.99": 2, "1.0": 2}),
    # Muy desequilibrada: una clave tiene 999.999 de 1.000.000.
    ([1, 999_999], {"0.95": 1, "0.99": 1, "1.0": 2}),
    # Una sola clave.
    ([7], {"0.95": 1, "0.99": 1, "1.0": 1}),
    # Sin volumen: ninguna clave.
    ([], {"0.95": 0, "0.99": 0, "1.0": 0}),
    # 12 filas: el 95 % son 11,4 → hacen falta las 12 (6 claves).
    ([6, 2, 1, 1, 1, 1], {"0.95": 6, "0.99": 6, "1.0": 6}),
])
def test_claves_para_volumen(volumenes, esperado):
    assert mn.claves_para_volumen(volumenes, [0.95, 0.99, 1.0]) == esperado


def test_claves_para_volumen_sin_error_de_coma_flotante():
    # 0,07 · 100 da 7,000000000000001 en coma flotante y su techo es 8; con
    # fracciones exactas el umbral es 7 y basta la clave de 7 filas.
    assert mn.claves_para_volumen([7] + [1] * 93, [0.07]) == {"0.07": 1}
    # Lo mismo con 0,14 · 100 = 14,000000000000002: 7 + 7 = 14 → 2 claves.
    assert mn.claves_para_volumen([7, 7] + [1] * 86, [0.14]) == {"0.14": 2}


def test_niveles_salen_de_la_configuracion():
    assert config.RXNORM_COBERTURA_MIN in mn.niveles()
    assert mn.niveles() == sorted(set(mn.niveles()))


# ── Línea base (M1–M4) ────────────────────────────────────────────────────────

def test_linea_base_cifras_a_mano(capas):
    ruta = pathlib.Path(capas["plata"]) / "drug_curado"
    r = mn.linea_base(ruta, filas_lote=2, memoria_gb=100)

    # PS: qqalfa 6, «qqalfa » 2, qqbeta- 1, «qqgamma (x» 1, «qqdelta. » 1, qqdelta 1.
    assert r["filas_todos_roles"] == 15
    assert r["filas_ps"] == 12

    m1 = r["m1_espacio_final"]
    assert m1["filas_todos_roles"] == 5        # 2 «qqalfa », 1 «qqdelta. » y 2 SS «qqepsilon »
    assert (m1["claves"], m1["filas"]) == (2, 3)
    assert m1["proporcion_filas"] == pytest.approx(3 / 12)
    assert (m1["claves_fusionables"], m1["filas_fusionables"]) == (1, 2)   # solo «qqalfa »

    m2 = r["m2_puntuacion_final"]
    assert (m2["claves"], m2["filas"]) == (2, 2)   # «qqbeta-» y «qqdelta. »
    assert m2["proporcion_filas"] == pytest.approx(2 / 12)
    assert m2["filas_por_caracter"] == {"-": 1, ".": 1}
    assert (m2["claves_fusionables"], m2["filas_fusionables"]) == (1, 1)  # «qqdelta. » → «qqdelta»
    assert (m2["claves_parentesis_sin_cerrar"], m2["filas_parentesis_sin_cerrar"]) == (1, 1)

    m3 = r["m3_prod_ai"]
    assert m3["filas_con_prod_ai"] == 9            # 4 + 2 + 0 + 1 + 1 + 1
    assert m3["proporcion_filas"] == pytest.approx(9 / 12)
    assert m3["claves_con_prod_ai"] == 5           # todas menos «qqbeta-»
    assert m3["claves_sin_prod_ai"] == 1
    assert m3["claves_con_prod_ai_en_todas"] == 4  # qqalfa tiene filas sin prod_ai
    assert m3["filas_combinacion"] == 1
    assert m3["valores_distintos"] == 3            # qqalfa, qqgamma\qqdelta, qqdelta

    m4 = r["m4_claves_volumen"]
    assert (m4["claves"], m4["filas"]) == (6, 12)
    assert m4["claves_para_nivel"] == mn.claves_para_volumen([6, 2, 1, 1, 1, 1], mn.niveles())
    assert (m4["claves_una_fila"], m4["filas_claves_una_fila"]) == (4, 4)
    assert m4["proporcion_clave_mayor"] == pytest.approx(6 / 12)

    assert r["por_trimestre"] == [
        {"trimestre": "2020q1", "filas_ps": 6, "filas_con_prod_ai": 5,
         "filas_espacio_final": 3, "filas_puntuacion_final": 1},
        {"trimestre": "2020q2", "filas_ps": 6, "filas_con_prod_ai": 4,
         "filas_espacio_final": 0, "filas_puntuacion_final": 1},
    ]


@pytest.mark.parametrize("filas_lote", [1, 3, 1000])
def test_linea_base_no_depende_del_lote(capas, filas_lote):
    ruta = pathlib.Path(capas["plata"]) / "drug_curado"
    base = mn.linea_base(ruta, filas_lote=2, memoria_gb=100)
    otra = mn.linea_base(ruta, filas_lote=filas_lote, memoria_gb=100)
    assert otra == base


def test_linea_base_sin_filas_ps(tmp_path):
    ruta = tmp_path / "plata" / "drug_curado"
    write_deltalake(str(ruta), tabla_drug([("SS", "qqx", None, "2020q1")]))
    r = mn.linea_base(ruta, filas_lote=10, memoria_gb=100)
    assert r["filas_ps"] == 0
    assert r["m1_espacio_final"]["proporcion_filas"] is None
    assert r["m3_prod_ai"]["proporcion_filas"] is None
    assert r["m4_claves_volumen"]["claves"] == 0
    assert set(r["m4_claves_volumen"]["claves_para_nivel"].values()) == {0}
    assert r["m4_claves_volumen"]["proporcion_clave_mayor"] is None
    assert r["por_trimestre"] == []


def test_linea_base_para_si_pasa_el_tope_de_memoria(capas):
    ruta = pathlib.Path(capas["plata"]) / "drug_curado"
    with pytest.raises(mn.TopeSuperado):
        mn.linea_base(ruta, filas_lote=2, memoria_gb=1e-6)


def test_linea_base_falla_si_faltan_columnas(tmp_path):
    ruta = tmp_path / "plata" / "drug_curado"
    write_deltalake(str(ruta), pa.table({"rol": ["PS"], "trimestre": ["2020q1"]}))
    with pytest.raises(mn.ErrorDeUso):
        mn.linea_base(ruta, filas_lote=10, memoria_gb=100)


# ── N de una tabla de señales ─────────────────────────────────────────────────

def test_n_de_una_fila_calculada_a_mano():
    # a real 3, 5 del fármaco, 9 de la reacción, N 20:
    # a = 3,5; b = 2,5; c = 6,5; d = 20 − 3,5 − 2,5 − 6,5 + 0,5 = 8,0; suma 20,5 → N = 20.
    t = pa.table({"a": [3.5], "b": [2.5], "c": [6.5], "d": [8.0]})
    assert mn.n_de_senales(t) == {"n": 20.0, "n_min": 20.0, "n_max": 20.0, "coherente": True}
    assert fila_senal("x", "R", 3, 5, 9, 20, True)["d"] == 8.0


def test_n_incoherente_y_tabla_vacia():
    t = tabla_senales([fila_senal("x", "R1", 3, 5, 9, 20, True), fila_senal("y", "R1", 3, 5, 9, 21, True)])
    r = mn.n_de_senales(t)
    assert (r["n_min"], r["n_max"], r["coherente"], r["n"]) == (20.0, 21.0, False, None)
    vacia = pa.table({c: pa.array([], pa.float64()) for c in "abcd"})
    assert mn.n_de_senales(vacia) == {"n": None, "n_min": None, "n_max": None, "coherente": None}


def test_resumen_de_senales():
    filas = ANTES + [fila_senal("qqomega", "R3", 20, 30, 40, 20 + 100, True, ror_sig=False)]
    r = mn.resumen_senales(tabla_senales(filas))
    # es_senal: 3 de ANTES + qqomega; confirmadas: las de ANTES con ROR; respaldo: a real ≥ 20.
    assert r == {"combinaciones": 5, "es_senal": 4, "confirmadas": 3,
                 "con_respaldo": 1, "farmacos": 4, "reacciones": 3}


# ── Localidad de los cambios ──────────────────────────────────────────────────

def test_localidad_fusion_de_dos_grafias():
    r = mn.localidad(tabla_senales(ANTES), tabla_senales(DESPUES), "drugname_norm", "drugname_norm")
    assert r["combinaciones"] == {"antes": 4, "despues": 3, "solo_antes": 1, "solo_despues": 0,
                                  "iguales": 2, "cambian": 1}
    assert r["farmacos"] == {"antes": 3, "despues": 2, "afectados": 2, "solo_antes": 1, "solo_despues": 0}
    assert r["reacciones_afectadas"] == 0
    assert r["violaciones"] == 0
    assert r["es_senal"] == {"pasan_a_senal": 1, "dejan_de_senal": 0, "senales_solo_antes": 1,
                             "senales_solo_despues": 0, "cambian": 2, "union": 4,
                             "proporcion_cambian": pytest.approx(2 / 4)}


def test_localidad_detecta_un_cambio_fuera_de_lo_afectado():
    # qqbeta/R2 pasa de a = 3 a a = 2 sin que cambien ni qqbeta (n_f = 3) ni R2 (n_r = 3).
    despues = DESPUES[:2] + [fila_senal("qqbeta", "R2", 2, 3, 3, 20, True)]
    r = mn.localidad(tabla_senales(ANTES), tabla_senales(despues), "drugname_norm", "drugname_norm")
    assert r["violaciones"] == 1
    assert r["combinaciones"]["cambian"] == 2


def test_localidad_cambio_explicado_por_la_reaccion():
    # R2 gana un reporte (n_r 3 → 4): el cambio de qqbeta/R2 queda explicado por la reacción.
    despues = DESPUES[:2] + [fila_senal("qqbeta", "R2", 3, 3, 4, 20, True)]
    r = mn.localidad(tabla_senales(ANTES), tabla_senales(despues), "drugname_norm", "drugname_norm")
    assert r["reacciones_afectadas"] == 1
    assert r["violaciones"] == 0


def test_localidad_con_claves_de_nombre_distinto():
    # La tabla por principio activo usa otra columna de clave: se compara igual.
    r = mn.localidad(tabla_senales(ANTES), tabla_senales(DESPUES, clave="principio_activo"),
                     "drugname_norm", "principio_activo")
    assert r["violaciones"] == 0 and r["farmacos"]["afectados"] == 2


def test_los_tipos_de_unidad_son_los_de_prr_ror():
    from src.analisis import desproporcion as dp
    assert mn.COLUMNAS_CLAVE_PA == dp.CLAVE_PA
    assert mn.TIPO_SIN_PA == dp.TIPO_SIN_PA
    assert mn.SEPARADOR_CLAVE not in dp.TIPO_SIN_PA + dp.TIPO_PRINCIPIO_ACTIVO


def test_clave_unidad_de_las_dos_tablas():
    pa_t = mn.con_clave_unidad(tabla_senales_pa(DESPUES, {"qqalfa": "principio_activo"}))
    prr = mn.con_clave_unidad(tabla_senales(ANTES), mn.TIPO_SIN_PA)
    assert pa_t[mn.CLAVE_PA].to_pylist() == ["principio_activo\x1fqqalfa\x1f1", "sin_pa\x1fqqbeta\x1f",
                                             "sin_pa\x1fqqbeta\x1f"]
    assert prr[mn.CLAVE_PA].to_pylist() == ["sin_pa\x1fqqalfa\x1f", "sin_pa\x1fqqalfa \x1f", "sin_pa\x1fqqbeta\x1f",
                                            "sin_pa\x1fqqbeta\x1f"]


def test_localidad_entre_tablas_grafia_sin_pa_se_compara_con_su_grafia():
    # «qqalfa» y «qqalfa » pasan a un principio activo que se llama «qqalfa» (afectados: las dos
    # grafías salen y entra la unidad); «qqbeta» sigue sin principio activo y debe ser igual.
    prr = mn.con_clave_unidad(tabla_senales(ANTES), mn.TIPO_SIN_PA)
    pa_t = mn.con_clave_unidad(tabla_senales_pa(DESPUES, {"qqalfa": "principio_activo"}))
    r = mn.localidad(prr, pa_t, mn.CLAVE_PA, mn.CLAVE_PA)
    assert r["violaciones"] == 0
    assert r["combinaciones"] == {"antes": 4, "despues": 3, "solo_antes": 2, "solo_despues": 1,
                                  "iguales": 2, "cambian": 0}
    assert r["farmacos"] == {"antes": 3, "despues": 2, "afectados": 3, "solo_antes": 2, "solo_despues": 1}


def test_localidad_entre_tablas_detecta_una_violacion_inyectada():
    # Prueba de que la medición puede fallar (dictamen previo, sección 4): qqbeta/R2 sin
    # principio activo cambia de a = 3 a a = 2 sin que cambien qqbeta (n_f = 3) ni R2 (n_r = 3).
    prr = mn.con_clave_unidad(tabla_senales(ANTES), mn.TIPO_SIN_PA)
    despues = DESPUES[:2] + [fila_senal("qqbeta", "R2", 2, 3, 3, 20, True)]
    pa_t = mn.con_clave_unidad(tabla_senales_pa(despues, {"qqalfa": "principio_activo"}))
    assert mn.localidad(prr, pa_t, mn.CLAVE_PA, mn.CLAVE_PA)["violaciones"] == 1


def test_un_principio_activo_y_una_grafia_del_mismo_nombre_son_dos_unidades():
    # D2: «qqalfa» como principio activo y «qqalfa» sin principio activo no se funden.
    filas = [fila_senal("qqalfa", "R1", 3, 4, 9, 20, True), fila_senal("qqalfa", "R2", 3, 4, 5, 20, True)]
    t = pa.concat_tables([tabla_senales_pa(filas[:1], {"qqalfa": "principio_activo"}),
                          tabla_senales_pa(filas[1:])])
    t = mn.con_clave_unidad(t)
    assert mn.resumen_senales(t, mn.CLAVE_PA)["farmacos"] == 2


def test_dos_rxcui_con_el_mismo_nombre_son_dos_unidades():
    # Revisión de método de la 1.1: «betamethasone» tiene dos RxCUI (1514 y 1007039) en
    # unidades.tsv. Con el mismo nombre y distinto RxCUI son dos unidades, no una.
    filas = [fila_senal("qqalfa", "R1", 3, 4, 9, 20, True), fila_senal("qqalfa", "R2", 3, 4, 5, 20, True)]
    t = pa.concat_tables([tabla_senales_pa(filas[:1], {"qqalfa": "principio_activo"}, rxcui="1514"),
                          tabla_senales_pa(filas[1:], {"qqalfa": "principio_activo"}, rxcui="1007039")])
    t = mn.con_clave_unidad(t)
    assert t[mn.CLAVE_PA].to_pylist() == ["principio_activo\x1fqqalfa\x1f1514",
                                          "principio_activo\x1fqqalfa\x1f1007039"]
    assert mn.resumen_senales(t, mn.CLAVE_PA)["farmacos"] == 2


def test_localidad_identica():
    r = mn.localidad(tabla_senales(ANTES), tabla_senales(ANTES), "drugname_norm", "drugname_norm")
    assert r["combinaciones"]["iguales"] == 4 and r["combinaciones"]["cambian"] == 0
    assert r["farmacos"]["afectados"] == 0 and r["violaciones"] == 0
    assert r["es_senal"]["cambian"] == 0


# ── Cobertura por origen y trimestre ──────────────────────────────────────────

def test_cobertura_sin_columnas_de_principio_activo(capas):
    r = mn.cobertura_pa(pathlib.Path(capas["plata"]) / "drug_curado", filas_lote=2, memoria_gb=100)
    assert r == {"estado": "sin_columnas", "faltan": ["pa_origen", "principio_activo"]}


def test_cobertura_por_origen_y_trimestre(tmp_path):
    filas = [("PS", "qqa", None, "2020q1"), ("PS", "qqb", None, "2020q1"), ("PS", "qqc", None, "2020q1"),
             ("PS", "qqd", None, "2020q2"), ("PS", "qqe", None, "2020q2"), ("SS", "qqf", None, "2020q2")]
    pa_cols = [("qqx", "prod_ai"), ("qqx", "drugname_norm"), (None, None),
               ("qqy", "prod_ai"), ("", "prod_ai"), (None, None)]
    ruta = tmp_path / "plata" / "drug_curado"
    write_deltalake(str(ruta), tabla_drug(filas, con_pa=pa_cols))
    r = mn.cobertura_pa(ruta, filas_lote=2, memoria_gb=100)
    # PS: 5 filas; con principio activo no vacío: 3 (el «» no cuenta).
    assert r["estado"] == "medida"
    assert (r["filas_ps"], r["filas_con_pa"]) == (5, 3)
    assert r["cobertura"] == pytest.approx(3 / 5)
    assert r["cobertura_min"] == config.RXNORM_COBERTURA_MIN
    assert r["cumple"] is False
    assert r["por_origen"] == {"drugname_norm": {"filas": 1, "filas_con_pa": 1},
                               "prod_ai": {"filas": 3, "filas_con_pa": 2},
                               "sin_origen": {"filas": 1, "filas_con_pa": 0}}
    assert r["por_trimestre"] == [
        {"trimestre": "2020q1", "filas_ps": 3, "filas_con_pa": 2, "cobertura": pytest.approx(2 / 3)},
        {"trimestre": "2020q2", "filas_ps": 2, "filas_con_pa": 1, "cobertura": pytest.approx(1 / 2)},
    ]
    assert r["cobertura_trimestre_min"] == pytest.approx(1 / 2)


def test_cobertura_completa_cumple(tmp_path):
    ruta = tmp_path / "plata" / "drug_curado"
    write_deltalake(str(ruta), tabla_drug([("PS", "qqa", None, "2020q1")], con_pa=[("qqx", "prod_ai")]))
    r = mn.cobertura_pa(ruta, filas_lote=2, memoria_gb=100)
    assert r["cobertura"] == 1.0 and r["cumple"] is True


# ── Efecto completo y orden de consola ────────────────────────────────────────

def test_efecto_tolera_que_falte_la_tabla_por_principio_activo(capas):
    r = mn.efecto(capas, filas_lote=2, memoria_gb=100)
    assert r["senales_principio_activo"] == {"estado": "ausente"}
    assert r["n_igual"]["estado"] == "sin_tabla_pa"
    assert r["localidad_versiones"]["versiones"] == {"antes": 0, "despues": 1}
    assert r["localidad_versiones"]["violaciones"] == 0
    assert r["localidad_versiones"]["n"] == {"antes": 20.0, "despues": 20.0, "igual": True}
    assert r["senales_prr_ror"]["resumen"]["combinaciones"] == 3
    assert r["cobertura"]["estado"] == "sin_columnas"


def test_efecto_con_tabla_por_principio_activo(capas):
    write_deltalake(str(pathlib.Path(capas["oro"]) / "senales_principio_activo"),
                    tabla_senales_pa(DESPUES))
    r = mn.efecto(capas, filas_lote=2, memoria_gb=100)
    assert r["n_igual"] == {"estado": "medido", "n_prr_ror": 20.0, "n_principio_activo": 20.0, "igual": True}
    assert r["localidad_pa"]["violaciones"] == 0
    assert r["localidad_pa"]["combinaciones"]["iguales"] == 3
    assert r["senales_principio_activo"]["clave"] == ["unidad_tipo", "unidad", "rxcui_pa"]
    assert r["senales_principio_activo"]["resumen"]["farmacos"] == 2


def test_efecto_n_distinto_entre_tablas(capas):
    otra = [fila_senal("qqalfa", "R1", 6, 9, 9, 21, True)]
    write_deltalake(str(pathlib.Path(capas["oro"]) / "senales_principio_activo"),
                    tabla_senales_pa(otra))
    r = mn.efecto(capas, filas_lote=2, memoria_gb=100)
    assert r["n_igual"]["igual"] is False


def test_efecto_con_una_sola_version(tmp_path):
    oro = tmp_path / "oro"
    write_deltalake(str(oro / "senales_prr_ror"), tabla_senales(ANTES))
    plata = tmp_path / "plata"
    write_deltalake(str(plata / "drug_curado"), tabla_drug(FILAS_DRUG))
    r = mn.efecto({"plata": str(plata), "oro": str(oro)}, filas_lote=2, memoria_gb=100)
    assert r["localidad_versiones"] == {"estado": "sin_version_anterior"}


def test_main_linea_base_escribe_json_sin_grafias(capas, candado):
    salida = pathlib.Path(capas["comparaciones"]) / "lb.json"
    assert mn.main(["linea_base", "--salida", str(salida)], candado=candado, rutas=capas) == 0
    texto = salida.read_text(encoding="utf-8")
    assert "qq" not in texto.lower()
    datos = json.loads(texto)
    assert datos["orden"] == "linea_base"
    assert datos["tablas"]["plata/drug_curado"]["version_leida"] == 0
    assert datos["m4_claves_volumen"]["claves"] == 6
    assert "causalidad" in datos["aviso"]
    assert str(pathlib.Path(capas["plata"]).parent) not in texto   # sin rutas absolutas


def test_main_efecto_escribe_json_sin_grafias(capas, candado):
    salida = pathlib.Path(capas["comparaciones"]) / "ef.json"
    assert mn.main(["efecto", "--salida", str(salida)], candado=candado, rutas=capas) == 0
    texto = salida.read_text(encoding="utf-8")
    assert "qq" not in texto.lower()
    assert json.loads(texto)["orden"] == "efecto"


def test_main_salida_por_defecto_en_comparaciones(capas, candado):
    assert mn.main(["linea_base"], candado=candado, rutas=capas) == 0
    [fichero] = pathlib.Path(capas["comparaciones"]).glob("*_normalizacion_linea_base.json")
    assert fichero.is_file()


def test_main_candado_ocupado(capas, candado):
    fd, _ = lanzador.coger_candado(candado)
    try:
        assert mn.main(["linea_base"], candado=candado, rutas=capas) == lanzador.SALIDA_OCUPADO
    finally:
        import os
        os.close(fd)


def test_main_tope_de_memoria_sale_con_3(capas, candado, monkeypatch):
    monkeypatch.setattr(mn, "pico_memoria_gb", lambda: 1e9)
    salida = pathlib.Path(capas["comparaciones"]) / "x.json"
    assert mn.main(["linea_base", "--salida", str(salida)], candado=candado, rutas=capas) == mn.SALIDA_TOPE
    assert not salida.exists()


def test_main_tabla_que_no_existe(tmp_path, candado):
    rutas = {"plata": str(tmp_path / "plata"), "oro": str(tmp_path / "oro"),
             "comparaciones": str(tmp_path / "c")}
    assert mn.main(["linea_base"], candado=candado, rutas=rutas) == lanzador.SALIDA_USO


# ── Cobertura por claves distintas (C3) ───────────────────────────────────────

def test_cobertura_por_claves_distintas(tmp_path):
    # PS: qqa (3 filas, todas con principio activo), qqb (2 filas, solo una), qqc (1 fila, ninguna),
    # qqd (1 fila, con). Más una fila SS de qqe que no cuenta.
    filas = [("PS", "qqa", None, "2020q1")] * 3 + [("PS", "qqb", None, "2020q1")] * 2 + [
        ("PS", "qqc", None, "2020q1"), ("PS", "qqd", None, "2020q2"), ("SS", "qqe", None, "2020q2")]
    pa_cols = [("x", "prod_ai"), ("x", "prod_ai"), ("x", "nombre"), ("x", "prod_ai"), (None, "sin_pa"),
               (None, "sin_pa"), ("y", "nombre"), ("z", "prod_ai")]
    ruta = tmp_path / "plata" / "drug_curado"
    write_deltalake(str(ruta), tabla_drug(filas, con_pa=pa_cols))
    c = mn.cobertura_pa(ruta, filas_lote=3, memoria_gb=100)["claves"]
    assert c["estado"] == "medida" and c["claves_ps"] == 4
    assert c["claves_cubiertas_del_todo"] == 2           # qqa y qqd
    assert c["claves_cubiertas_en_parte"] == 1           # qqb
    assert c["claves_sin_principio_activo"] == 1         # qqc
    assert c["cobertura_claves"] == pytest.approx(2 / 4)
    assert c["cobertura_claves_alguna_fila"] == pytest.approx(3 / 4)
    # qqa cuenta en prod_ai y en nombre; qqb, en prod_ai y en sin_pa; qqc, en sin_pa; qqd, en nombre.
    assert c["por_origen"] == {"nombre": {"claves": 2}, "prod_ai": {"claves": 2}, "sin_pa": {"claves": 2}}


# ── Tipos de conflicto y H6 (C3) ──────────────────────────────────────────────

@pytest.mark.parametrize("prod_ai, nombre, esperado", [
    ("qqa", "qqa", "mismo_nombre_otro_rxcui"),
    ("qqa", "qqa / qqb", "in_prod_ai_en_min_nombre"),
    ("qqa / qqb", "qqb", "in_nombre_en_min_prod_ai"),
    ("qqa / qqb", "qqb / qqc", "min_con_componente_comun"),
    ("qqa / qqb", "qqa / qqb", "mismo_nombre_otro_rxcui"),
    ("qqc", "qqc sodium", "in_contenido_en_in"),
    ("qqc sodium", "qqc", "in_contenido_en_in"),
    ("qqa", "qqz", "sin_relacion_aparente"),
    ("qqa / qqb", "qqc / qqd", "sin_relacion_aparente"),
    ("qqa", "qqc / qqd", "sin_relacion_aparente"),
])
def test_tipo_de_conflicto(prod_ai, nombre, esperado):
    assert mn.tipo_conflicto(prod_ai, nombre) == esperado
    assert esperado in mn.TIPOS_CONFLICTO


EQ_FILAS = [
    # (clave, campo, rxcui_pa, metodo)
    ("qqa", "prod_ai", "1", "prod_ai"),
    ("qqmix", "prod_ai", "3", "prod_ai"),
    ("qqc", "prod_ai", "7", "prod_ai"),
    ("qqd", "prod_ai", "9", "prod_ai"),
    ("qqe", "prod_ai", "1", "prod_ai"),
    ("qqnom1", "drugname_norm", "1", "nombre"),
    ("qqnom2", "drugname_norm", "0", "ambiguo"),
    ("qqnom4", "drugname_norm", "3", "nombre"),
    ("qqnom5", "drugname_norm", "1", "nombre"),
    ("qqnom6", "drugname_norm", "8", "nombre"),
    ("qqnom7", "drugname_norm", "9", "nombre"),
    ("qqnom8", "drugname_norm", "7", "nombre"),
]
EQ_UNIDADES = {"1": ["qqa"], "3": ["qqa", "qqb"], "7": ["qqc"], "8": ["qqc sodium"], "9": ["qqd"]}

# (rol, drugname_norm, prod_ai_norm, pa_origen, filas)
FILAS_H6 = [
    ("PS", "qqnom1", "qqa", "prod_ai", 10),      # las dos vías resueltas y de acuerdo
    ("PS", "qqnom2", "qqa", "prod_ai", 5),       # nombre ambiguo: no cuenta en el denominador
    ("PS", "qqnom3", "qqa", "prod_ai", 4),       # nombre fuera del diccionario: no cuenta
    ("PS", "qqnom8", "qqe", "prod_ai", 6),       # nombre resuelto a otro RxCUI que prod_ai (7 frente a 1)
    ("PS", "qqnom4", "qqa", "conflicto", 2),     # IN de prod_ai en la MIN del nombre
    ("PS", "qqnom5", "qqmix", "conflicto", 1),   # IN del nombre en la MIN de prod_ai
    ("PS", "qqnom6", "qqc", "conflicto", 3),     # IN dentro de otro IN
    ("PS", "qqnom7", "qqd", "conflicto", 1),     # mismo RxCUI: el diccionario no reproduce el conflicto
    ("SS", "qqnom4", "qqa", "conflicto", 50),    # no es PS
    ("PS", "qqnom1", "qqa", "nombre", 70),       # otro origen
]


def drug_h6(tmp_path, filas=FILAS_H6, con_columnas=True):
    detalle = []
    for rol, nom, prod, origen, n in filas:
        detalle += [(rol, nom, prod, origen)] * n
    columnas = {"primaryid": [str(i) for i in range(len(detalle))],
                "rol": [f[0] for f in detalle], "drugname_norm": [f[1] for f in detalle],
                "prod_ai_norm": [f[2] for f in detalle], "pa_origen": [f[3] for f in detalle],
                "principio_activo": ["x"] * len(detalle), "trimestre": ["2020q1"] * len(detalle)}
    if not con_columnas:
        del columnas["prod_ai_norm"]
    ruta = tmp_path / "plata" / "drug_curado"
    write_deltalake(str(ruta), pa.table({k: pa.array(v, pa.string()) for k, v in columnas.items()}))
    return ruta


@pytest.fixture
def diccionario(tmp_path):
    destino = tmp_path / "equivalencias"
    equivalencias.escribir(destino, EQ_FILAS, EQ_UNIDADES, "version_ficticia", "2026-12-25")
    return str(destino)


def test_h6_y_conflictos_por_tipo(tmp_path, diccionario):
    ruta = drug_h6(tmp_path)
    r = mn.h6_conflictos(ruta, diccionario, filas_lote=7, memoria_gb=100)
    assert r["estado"] == "medida"
    assert r["equivalencias"] == {"version_rxnorm": "version_ficticia", "fecha": "2026-12-25"}
    # conflicto PS: 2 + 1 + 3 + 1 = 7. Con las dos vías resueltas y prod_ai: 10 + 6.
    assert r["filas_conflicto"] == 7 and r["pares_conflicto"] == 4
    assert r["filas_prod_ai_con_nombre_resuelto"] == 16
    assert r["filas_con_las_dos_vias_resueltas"] == 23
    assert r["h6"] == pytest.approx(7 / 23)
    assert r["h6_max"] == config.RXNORM_H6_MAX
    assert r["cumple"] is False          # 30,4 % frente a un máximo del 2 %
    por_tipo = r["conflictos_por_tipo"]
    assert set(por_tipo) == set(mn.TIPOS_CONFLICTO)
    assert por_tipo["in_prod_ai_en_min_nombre"] == {"filas": 2, "pares": 1}
    assert por_tipo["in_nombre_en_min_prod_ai"] == {"filas": 1, "pares": 1}
    assert por_tipo["in_contenido_en_in"] == {"filas": 3, "pares": 1}
    assert sum(t["filas"] for t in por_tipo.values()) == 6
    assert r["no_reproducidos"] == {"filas": 1, "pares": 1}
    assert r["prod_ai_que_no_coincide_con_el_nombre"] == {"filas": 6, "pares": 1}


def test_h6_cumple_con_pocos_conflictos(tmp_path, diccionario):
    filas = [("PS", "qqnom1", "qqa", "prod_ai", 99), ("PS", "qqnom4", "qqa", "conflicto", 1)]
    r = mn.h6_conflictos(drug_h6(tmp_path, filas), diccionario, memoria_gb=100)
    assert r["h6"] == pytest.approx(0.01) and r["cumple"] is True


def test_h6_sin_filas_no_divide_por_cero(tmp_path, diccionario):
    filas = [("PS", "qqnom1", "qqa", "nombre", 3)]
    r = mn.h6_conflictos(drug_h6(tmp_path, filas), diccionario, memoria_gb=100)
    assert r["h6"] is None and r["cumple"] is None and r["filas_conflicto"] == 0


def test_h6_sin_columnas(tmp_path, diccionario):
    r = mn.h6_conflictos(drug_h6(tmp_path, con_columnas=False), diccionario, memoria_gb=100)
    assert r == {"estado": "sin_columnas", "faltan": ["prod_ai_norm"]}


def test_h6_en_el_efecto_y_sin_grafias(tmp_path, diccionario, candado):
    ruta = drug_h6(tmp_path)
    oro = tmp_path / "oro"
    write_deltalake(str(oro / "senales_prr_ror"), tabla_senales(ANTES))
    r = mn.efecto({"plata": str(ruta.parent), "oro": str(oro)}, filas_lote=100, memoria_gb=100,
                  dir_equivalencias=diccionario)
    assert r["h6"]["estado"] == "medida" and r["h6"]["filas_conflicto"] == 7
    assert r["cobertura"]["claves"]["estado"] == "medida"
    assert "qq" not in json.dumps(r).lower()


# ── Localidad entre versiones de senales_principio_activo (C3) ────────────────

def test_localidad_entre_versiones_de_la_tabla_por_principio_activo(capas):
    ruta_pa = pathlib.Path(capas["oro"]) / "senales_principio_activo"
    write_deltalake(str(ruta_pa), tabla_senales_pa(ANTES, {"qqalfa": "principio_activo",
                                                           "qqalfa ": "principio_activo"}))
    write_deltalake(str(ruta_pa), tabla_senales_pa(DESPUES, {"qqalfa": "principio_activo"}), mode="overwrite")
    r = mn.efecto(capas, filas_lote=2, memoria_gb=100)
    lp = r["localidad_pa_versiones"]
    assert lp["estado"] == "medida" and lp["versiones"] == {"antes": 0, "despues": 1}
    assert lp["n"]["igual"] is True and lp["violaciones"] == 0
    # Antes, «qqalfa» y «qqalfa » eran dos unidades con el mismo RxCUI de prueba: una sola clave
    # triple distinta por nombre; después queda una. Las combinaciones pasan de 4 a 3.
    assert lp["resumen_antes"]["farmacos"] == 3 and lp["resumen_despues"]["farmacos"] == 2
    assert lp["combinaciones"]["antes"] == 4 and lp["combinaciones"]["despues"] == 3


def test_localidad_entre_versiones_detecta_una_violacion(capas):
    ruta_pa = pathlib.Path(capas["oro"]) / "senales_principio_activo"
    base = [fila_senal("qqalfa", "R1", 3, 5, 9, 20, False), fila_senal("qqbeta", "R1", 3, 3, 9, 20, True)]
    tocada = [fila_senal("qqalfa", "R1", 3, 5, 9, 20, False), fila_senal("qqbeta", "R1", 4, 3, 9, 20, True)]
    tipos = {"qqalfa": "principio_activo", "qqbeta": "principio_activo"}
    write_deltalake(str(ruta_pa), tabla_senales_pa(base, tipos))
    # Cambia a de una combinación sin que cambie el volumen de su fármaco ni de su reacción: violación.
    write_deltalake(str(ruta_pa), tabla_senales_pa(tocada, tipos), mode="overwrite")
    lp = mn.efecto(capas, filas_lote=2, memoria_gb=100)["localidad_pa_versiones"]
    assert lp["combinaciones"]["cambian"] == 1


def test_localidad_pa_con_una_sola_version_o_elegida(capas):
    ruta_pa = pathlib.Path(capas["oro"]) / "senales_principio_activo"
    write_deltalake(str(ruta_pa), tabla_senales_pa(DESPUES))
    assert mn.efecto(capas, filas_lote=2, memoria_gb=100)["localidad_pa_versiones"] == {
        "estado": "sin_version_anterior"}
    write_deltalake(str(ruta_pa), tabla_senales_pa(DESPUES[:2]), mode="overwrite")
    lp = mn.efecto(capas, filas_lote=2, memoria_gb=100, version_pa_antes=0)["localidad_pa_versiones"]
    assert lp["versiones"] == {"antes": 0, "despues": 1} and lp["combinaciones"]["solo_antes"] == 1


def test_sin_tabla_pa_tampoco_hay_localidad_entre_versiones(capas):
    r = mn.efecto(capas, filas_lote=2, memoria_gb=100)
    assert r["localidad_pa_versiones"] == {"estado": "sin_tabla_pa"}
    assert r["h6"]["estado"] == "sin_columnas"


# ── Censo de H2 tras C2 (condición C5; anexo C4, §4) ──────────────────────────
#
# Dos versiones de drug_curado de juguete (la 0 hace de «antes» y la 1 de «después») y un
# diccionario con sus unidades. Cifras a mano en cada prueba. Las grafías llevan «qq», salvo
# «potassium chloride», que es la clave que se queda vacía al quitar las palabras de sal.

CENSO_UNIDADES = {"1": ["qqalfa"], "2": ["qqbeta"], "3": ["qqalfa", "qqgamma"], "4": ["qqdelta"],
                  "5": ["qqepsilon"], "6": ["qqzeta"], "7": ["potassium chloride"]}
CENSO_EQ = [
    # El nombre del conflicto resuelve a la unidad 4: «qqdelta».
    ("qqnomconf", "drugname_norm", "4", "nombre"),
]

# (trimestre, rol, antes (rxcui_pa, pa_origen), después (rxcui_pa, pa_origen, prod_ai_norm,
#  drugname_norm), filas). Cada fila lleva su propio (primaryid, drug_seq).
CENSO_FILAS = [
    # igual: 3 + 1 (conflicto en las dos) + 1 (sin principio activo en las dos) = 5
    ("2020q1", "PS", ("1", "prod_ai"), ("1", "prod_ai", "qqalfa sodium", "qqmarca1"), 3),
    ("2020q2", "PS", ("1", "conflicto"), ("1", "conflicto", "qqalfa", "qqnomconf"), 1),
    ("2020q2", "PS", (None, "sin_pa"), (None, "sin_pa", "qqnada", "qqmarca13"), 1),
    # misma_pa_otra_via: 2 + 2 (conflicto nuevo) + 1 (de ambiguo a sin_pa) = 5
    ("2020q1", "PS", ("2", "nombre"), ("2", "prod_ai", "qqbeta", "qqmarca2"), 2),
    ("2020q2", "PS", ("1", "prod_ai"), ("1", "conflicto", "qqalfa", "qqnomconf"), 2),
    ("2020q1", "PS", (None, "ambiguo"), (None, "sin_pa", "qqnada2", "qqmarca14"), 1),
    # ganada: 5 + 4 + 2 + 1 + 3 + 2 + 1 = 18
    ("2020q1", "PS", (None, "ambiguo"), ("1", "prod_ai", "qqalfa hydrochloride", "qqmarca3"), 5),   # sal: trivial
    ("2020q2", "PS", (None, "sin_pa"), ("2", "prod_ai", "qqbeta etexilate", "qqmarca4"), 4),        # éster excluido
    ("2020q1", "PS", (None, "ambiguo"), ("3", "prod_ai", "qqalfa\\qqgamma maleate", "qqmarca5"), 2),  # MIN: trivial
    ("2020q2", "PS", (None, "ambiguo"), ("1", "prod_ai", "qqalfa\\qqomega", "qqmarca6"), 1),        # 2 frente a 1
    ("2020q1", "PS", (None, "sin_pa"), ("4", "nombre", None, "qqmarcadelta"), 3),                   # marca
    ("2020q2", "PS", (None, "ambiguo"), ("4", "nombre_sin_forma", "qqraro", "qqdelta"), 2),         # nombre = unidad
    ("2020q1", "PS", (None, "ambiguo"), ("7", "prod_ai", "potassium chloride", "qqmarca15"), 1),   # se queda vacía
    # cambia_pa: 3
    ("2020q2", "PS", ("1", "nombre"), ("5", "prod_ai", "qqepsilon", "qqmarca9"), 3),
    # perdida: 1
    ("2020q1", "PS", ("6", "prod_ai"), (None, "sin_pa", "qqzeta x", "qqmarca10"), 1),
    # Otros roles: no cuentan.
    ("2020q1", "SS", (None, "ambiguo"), ("1", "prod_ai", "qqalfa hydrochloride", "qqmarca3"), 7),
    ("2020q2", "C", ("6", "prod_ai"), (None, "sin_pa", "qqzeta x", "qqmarca10"), 2),
]
CENSO_PS = 32               # 5 + 5 + 18 + 3 + 1
CENSO_CON_PA_DESPUES = 29   # todas menos las 2 sin principio activo de igual/misma y la perdida


def _tablas_censo(filas):
    antes, despues = [], []
    for i, (trim, rol, a, d, n) in enumerate(filas):
        for j in range(n):
            base = {"primaryid": f"{100 + i}", "drug_seq": f"{j + 1}", "rol": rol, "trimestre": trim}
            antes.append({**base, "rxcui_pa": a[0], "pa_origen": a[1], "prod_ai_norm": d[2],
                          "drugname_norm": d[3], "principio_activo": None})
            despues.append({**base, "rxcui_pa": d[0], "pa_origen": d[1], "prod_ai_norm": d[2],
                            "drugname_norm": d[3], "principio_activo": None})
    esquema = pa.schema([(n, pa.string()) for n in antes[0]])
    return pa.Table.from_pylist(antes, schema=esquema), pa.Table.from_pylist(despues, schema=esquema)


@pytest.fixture
def censo_capas(tmp_path):
    antes, despues = _tablas_censo(CENSO_FILAS)
    ruta = tmp_path / "plata" / "drug_curado"
    write_deltalake(str(ruta), antes)
    write_deltalake(str(ruta), despues, mode="overwrite")
    eq = tmp_path / "equivalencias"
    equivalencias.escribir(eq, CENSO_EQ, CENSO_UNIDADES, "version_ficticia", "2026-12-25")
    return {"plata": str(tmp_path / "plata"), "oro": str(tmp_path / "oro"),
            "comparaciones": str(tmp_path / "comparaciones"), "equivalencias": str(eq)}


def _censo(capas, **kw):
    return mn.censo(pathlib.Path(capas["plata"]) / "drug_curado", capas["equivalencias"],
                    version_antes=0, version_despues=1, filas_lote=kw.pop("filas_lote", 3),
                    memoria_gb=100, **kw)


# Paso 2 · regla trivial (función pura)

@pytest.mark.parametrize("clave, unidad, por_nombre, esperado", [
    ("qqalfa sodium", "qqalfa", False, (1, 1, True)),                 # una sal: sí
    ("QQALFA Sodium", "qqalfa", False, (1, 1, True)),                 # sin distinguir mayúsculas
    ("qqalfa monohydrate hydrochloride", "qqalfa", False, (1, 1, True)),
    ("qqalfa etexilate", "qqalfa", False, (1, 1, False)),             # éster excluido: no
    ("qqalfa acetonide", "qqalfa", False, (1, 1, False)),             # acetonide: no
    ("qqalfasodium", "qqalfa", False, (1, 1, False)),                 # solo palabras enteras
    ("qqalfa\\qqbeta", "qqalfa", False, (2, 1, False)),               # distinto número de componentes
    ("qqalfa sodium\\qqbeta", "qqalfa / qqbeta", False, (2, 2, True)),
    ("qqbeta\\qqalfa hcl", "qqalfa / qqbeta", False, (2, 2, True)),   # el orden no importa
    ("qqalfa sodium\\qqalfa", "qqalfa / qqbeta", False, (2, 2, False)),
    ("potassium chloride", "potassium chloride", False, (1, 1, False)),  # se queda vacía: se revisa
    ("qqalfa", "qqalfa", False, (1, 1, True)),
    ("qqmarca", "qqalfa", True, (None, 1, False)),                    # una marca: no
    ("qqalfa", "qqalfa", True, (None, 1, True)),                      # nombre igual a la unidad
    ("qqalfa sodium", "qqalfa", True, (None, 1, False)),              # al nombre no se le quita la sal
])
def test_regla_trivial(clave, unidad, por_nombre, esperado):
    assert mn.regla_trivial(clave, unidad, por_nombre) == esperado


def test_regla_trivial_sin_unidad_o_sin_clave():
    assert mn.regla_trivial(None, "qqalfa", False) == (None, 1, False)
    assert mn.regla_trivial("qqalfa", None, False) == (1, None, False)


# Corte del 99 % (función pura)

@pytest.mark.parametrize("volumenes, triviales, minimo, esperado", [
    # Objetivo 75 de 100: 40 trivial + 30 = 70; +10 = 80 llega, y los dos 10 empatados también.
    ([40, 30, 10, 10, 10], [True, False, False, False, False], 0.75, [False, True, True, True, True]),
    # Objetivo 70: 40 + 30 = 70 llega justo (≥); nada más.
    ([40, 30, 10, 10, 10], [True, False, False, False, False], 0.70, [False, True, False, False, False]),
    # Lo trivial ya llega: no se revisa nada.
    ([90, 5, 5], [True, False, False], 0.90, [False, False, False]),
    # El orden de entrada no importa: se ordena de mayor a menor volumen.
    ([10, 40, 10, 30, 10], [False, True, False, False, False], 0.75, [True, False, True, True, True]),
    # El 99 % de 21 son 20,79: hacen falta las 21 filas.
    ([5, 4, 3, 3, 2, 2, 1, 1], [True, False, False, True, True, True, False, False], 0.99,
     [False, True, True, False, False, False, True, True]),
    # Sin volumen.
    ([], [], 0.99, []),
])
def test_corte_de_revision_con_empates(volumenes, triviales, minimo, esperado):
    assert mn.corte_revision(volumenes, triviales, minimo) == esperado


def test_corte_sin_error_de_coma_flotante():
    # 0,07 · 100 = 7,000000000000001 en coma flotante: con fracciones, basta la fila de 7.
    assert mn.corte_revision([7] + [1] * 93, [False] * 94, 0.07) == [True] + [False] * 93


# Paso 1 · transiciones

def test_censo_clases_a_mano(censo_capas):
    r = _censo(censo_capas)["resumen"]
    t = r["transiciones"]
    assert t["filas_ps"] == CENSO_PS
    assert t["filas_con_pa_despues"] == CENSO_CON_PA_DESPUES
    assert t["por_clase"] == {"igual": 5, "misma_pa_otra_via": 5, "ganada": 18, "cambia_pa": 3,
                              "perdida": 1}
    assert t["conflicto_nuevo"] == 2
    assert t["trimestres"] == 2
    assert t["claves_repetidas"] == {"claves": 0, "filas": 0, "filas_de_mas": 0, "entre_trimestres": 0}
    # De ambiguo a sin_pa es «misma_pa_otra_via» (sin principio activo en las dos).
    filas = {(f["clase"], f["origen_antes"], f["origen_despues"]): f["filas"] for f in t["por_origen"]}
    assert filas[("misma_pa_otra_via", "ambiguo", "sin_pa")] == 1
    assert filas[("ganada", "ambiguo", "prod_ai")] == 5 + 2 + 1 + 1
    assert sum(filas.values()) == CENSO_PS


@pytest.mark.parametrize("filas_lote", [1, 4, 1000])
def test_censo_no_depende_del_lote(censo_capas, filas_lote):
    assert _censo(censo_capas, filas_lote=filas_lote)["hoja"] == _censo(censo_capas)["hoja"]


# Claves (primaryid, drug_seq) repetidas: variante (b) de C5, unión por clave más ordinal dentro de
# la clave repetida, con emparejamiento exacto (las filas de una clave repetida tienen que ser
# idénticas en rxcui_pa, pa_origen, prod_ai_norm y drugname_norm en cada versión).

def _fila(pid, seq, a, d, trim="2020q1", rol="PS"):
    """Una fila de las dos versiones: a = (rxcui_pa, pa_origen) antes; d = (rxcui_pa, pa_origen,
    prod_ai_norm, drugname_norm) después. Antes lleva las mismas claves de texto que después."""
    base = {"primaryid": pid, "drug_seq": seq, "rol": rol, "trimestre": trim}
    return ({**base, "rxcui_pa": a[0], "pa_origen": a[1], "prod_ai_norm": d[2], "drugname_norm": d[3],
             "principio_activo": None},
            {**base, "rxcui_pa": d[0], "pa_origen": d[1], "prod_ai_norm": d[2], "drugname_norm": d[3],
             "principio_activo": None})


def _censo_de(tmp_path, antes, despues, **kw):
    esquema = pa.schema([(n, pa.string()) for n in antes[0]])
    ruta = tmp_path / "plata" / "drug_curado"
    write_deltalake(str(ruta), pa.Table.from_pylist(antes, schema=esquema))
    write_deltalake(str(ruta), pa.Table.from_pylist(despues, schema=esquema), mode="overwrite")
    eq = tmp_path / "eq"
    equivalencias.escribir(eq, CENSO_EQ, CENSO_UNIDADES, "v", "2026-12-25")
    return mn.censo(ruta, str(eq), version_antes=0, version_despues=1, filas_lote=kw.pop("filas_lote", 10),
                    memoria_gb=100, **kw)


GANADA = ((None, "ambiguo"), ("1", "prod_ai", "qqalfa hydrochloride", "qqmarca3"))
MISMA = (("2", "nombre"), ("2", "prod_ai", "qqbeta", "qqmarca2"))
IGUAL = (("1", "prod_ai"), ("1", "prod_ai", "qqalfa sodium", "qqmarca1"))
PERDIDA = (("6", "prod_ai"), (None, "sin_pa", "qqzeta x", "qqmarca10"))


def _repetidas():
    """Clave 500/1 tres veces (ganada), 501/1 dos veces (misma_pa_otra_via), 502/1 una (igual) y
    500/2 una (perdida); más dos filas SS repetidas que no cuentan."""
    filas = ([_fila("500", "1", *GANADA)] * 3 + [_fila("501", "1", *MISMA)] * 2 + [_fila("502", "1", *IGUAL)]
             + [_fila("500", "2", *PERDIDA)] + [_fila("503", "1", *GANADA, rol="SS")] * 2)
    return [a for a, _ in filas], [d for _, d in filas]


def test_clave_repetida_con_filas_identicas_se_empareja_por_ordinal(tmp_path):
    r = _censo_de(tmp_path, *_repetidas())
    t = r["resumen"]["transiciones"]
    # A mano: 7 filas PS; 3 ganada, 2 misma_pa_otra_via, 1 igual, 1 perdida.
    assert t["filas_ps"] == 7
    assert t["filas_con_pa_despues"] == 6
    assert t["por_clase"] == {"igual": 1, "misma_pa_otra_via": 2, "ganada": 3, "cambia_pa": 0, "perdida": 1}
    # Dos claves repetidas (500/1 y 501/1) con 5 filas: 3 de más.
    assert t["claves_repetidas"] == {"claves": 2, "filas": 5, "filas_de_mas": 3, "entre_trimestres": 0}
    k = _por_clave(r["hoja"])
    assert k[("ganada", "qqalfa hydrochloride", "", "1")]["filas_ps"] == 3
    assert sum(x["filas_ps"] for x in r["transiciones"]) == 3 + 1


def test_clave_repetida_no_depende_del_orden_de_las_filas(tmp_path):
    antes, despues = _repetidas()
    r1 = _censo_de(tmp_path / "1", antes, despues)
    # Otro orden en cada versión, y distinto entre ellas.
    r2 = _censo_de(tmp_path / "2", antes[::-1], despues[3:] + despues[:3], filas_lote=2)
    assert r1["hoja"] == r2["hoja"] and r1["transiciones"] == r2["transiciones"]
    assert r1["resumen"]["transiciones"] == r2["resumen"]["transiciones"]


@pytest.mark.parametrize("version, columna, valor", [
    ("despues", "rxcui_pa", "2"),
    ("despues", "rxcui_pa", None),            # un nulo frente a un valor también es distinto
    ("despues", "pa_origen", "nombre"),
    ("despues", "prod_ai_norm", "qqalfa"),
    ("despues", "drugname_norm", "qqotra"),
    ("antes", "rxcui_pa", "1"),
    ("antes", "pa_origen", "sin_pa"),
])
def test_clave_repetida_con_filas_distintas_sale_con_error_de_uso(tmp_path, version, columna, valor):
    antes, despues = _repetidas()
    cambiada = antes if version == "antes" else despues
    cambiada[1] = {**cambiada[1], columna: valor}       # segunda fila de la clave 500/1
    with pytest.raises(mn.ErrorDeUso, match="no es exacto"):
        _censo_de(tmp_path, antes, despues)


def test_clave_repetida_con_nulos_iguales_es_identica(tmp_path):
    # Dos filas sin rxcui_pa ni prod_ai_norm en las dos versiones: idénticas (nulo = nulo).
    sin = ((None, "sin_pa"), (None, "sin_pa", None, "qqmarca13"))
    r = _censo_de(tmp_path, *map(list, zip(*([_fila("600", "1", *sin)] * 2))))
    t = r["resumen"]["transiciones"]
    assert t["por_clase"]["igual"] == 2 and t["filas_ps"] == 2
    assert t["claves_repetidas"] == {"claves": 1, "filas": 2, "filas_de_mas": 1, "entre_trimestres": 0}


def test_clave_repetida_con_distinta_multiplicidad_sale_con_error_de_uso(tmp_path):
    antes, despues = _repetidas()
    despues.append(despues[0])                          # 500/1 cuatro veces después y tres antes
    with pytest.raises(mn.ErrorDeUso, match="no coinciden"):
        _censo_de(tmp_path, antes, despues)


def test_clave_repetida_en_dos_trimestres_se_empareja_dentro_de_cada_trimestre(tmp_path):
    # 700/1 en 2020q1 (ganada) y en 2020q2 (igual): cada una se empareja en su trimestre.
    filas = [_fila("700", "1", *GANADA, trim="2020q1"), _fila("700", "1", *IGUAL, trim="2020q2")]
    r = _censo_de(tmp_path, [a for a, _ in filas], [d for _, d in filas])
    t = r["resumen"]["transiciones"]
    assert t["por_clase"] == {"igual": 1, "misma_pa_otra_via": 0, "ganada": 1, "cambia_pa": 0, "perdida": 0}
    assert t["claves_repetidas"] == {"claves": 0, "filas": 0, "filas_de_mas": 0, "entre_trimestres": 1}


def test_clave_de_fila_sin_primaryid_sale_con_error_de_uso(tmp_path):
    antes, despues = _repetidas()
    antes[0], despues[0] = {**antes[0], "primaryid": None}, {**despues[0], "primaryid": None}
    with pytest.raises(mn.ErrorDeUso, match="sin primaryid"):
        _censo_de(tmp_path, antes, despues)


def test_conjuntos_de_filas_ps_distintos_salen_con_error_de_uso(tmp_path):
    antes, despues = _tablas_censo(CENSO_FILAS[:2])
    ruta = tmp_path / "plata" / "drug_curado"
    write_deltalake(str(ruta), antes)
    write_deltalake(str(ruta), despues.slice(1), mode="overwrite")   # falta una fila PS
    eq = tmp_path / "eq"
    equivalencias.escribir(eq, CENSO_EQ, CENSO_UNIDADES, "v", "2026-12-25")
    with pytest.raises(mn.ErrorDeUso, match="no coinciden"):
        mn.censo(ruta, str(eq), version_antes=0, version_despues=1, filas_lote=10, memoria_gb=100)


# Paso 3 · hoja de trabajo

def _por_clave(hoja):
    return {(f["clase"], f["prod_ai_norm"], f["drugname_norm"], f["rxcui_pa"]): f for f in hoja}


def test_hoja_a_mano(censo_capas):
    hoja = _censo(censo_capas)["hoja"]
    assert len(hoja) == 10
    assert [f["clase"] for f in hoja][-2:] == ["conflicto_nuevo", "perdida"]
    k = _por_clave(hoja)
    g3 = k[("ganada", "qqalfa hydrochloride", "", "1")]
    assert (g3["pa_origen"], g3["unidad"], g3["filas_ps"], g3["trivial"]) == ("prod_ai", "qqalfa", 5, "sí")
    assert (g3["componentes_clave"], g3["componentes_unidad"]) == (1, 1)
    assert k[("ganada", "qqbeta etexilate", "", "2")]["trivial"] == "no"
    min_ = k[("ganada", "qqalfa\\qqgamma maleate", "", "3")]
    assert (min_["unidad"], min_["componentes_clave"], min_["componentes_unidad"], min_["trivial"]) == (
        "qqalfa / qqgamma", 2, 2, "sí")
    assert k[("ganada", "qqalfa\\qqomega", "", "1")]["trivial"] == "no"
    # Por nombre: la clave es el nombre (marca: no trivial; igual a la unidad: trivial).
    marca = k[("ganada", "", "qqmarcadelta", "4")]
    assert (marca["pa_origen"], marca["trivial"], marca["componentes_clave"]) == ("nombre", "no", "")
    assert k[("ganada", "qqraro", "qqdelta", "4")]["trivial"] == "sí"
    assert k[("ganada", "potassium chloride", "", "7")]["trivial"] == "no"
    assert k[("cambia_pa", "qqepsilon", "", "5")]["trivial"] == "sí"
    # Conflicto nuevo: lleva el nombre y la unidad del nombre, y siempre se revisa.
    conf = k[("conflicto_nuevo", "qqalfa", "qqnomconf", "1")]
    assert (conf["pa_origen"], conf["unidad"], conf["rxcui_nombre"], conf["unidad_nombre"], conf["filas_ps"],
            conf["revisar"]) == ("conflicto", "qqalfa", "4", "qqdelta", 2, "sí")
    assert conf["pct_acumulado"] == ""
    # Perdida: sin unidad después.
    perd = k[("perdida", "qqzeta x", "qqmarca10", "")]
    assert (perd["pa_origen"], perd["unidad"], perd["trivial"], perd["filas_ps"]) == ("sin_pa", "", "no", 1)
    # Ni el antes ni veredictos en la hoja.
    for f in hoja:
        assert f["veredicto"] == "" and f["clase_error"] == ""
        assert "rxcui_pa_antes" not in f and "pa_origen_antes" not in f
        assert len(f["id"]) == 16 and set(f["id"]) <= set("0123456789abcdef")
    assert len({f["id"] for f in hoja}) == len(hoja)


def test_hoja_orden_y_porcentaje_acumulado(censo_capas):
    hoja = _censo(censo_capas)["hoja"]
    gc = [f for f in hoja if f["clase"] in ("ganada", "cambia_pa")]
    assert hoja[:len(gc)] == gc                                   # primero ganada ∪ cambia_pa
    assert [f["filas_ps"] for f in gc] == [5, 4, 3, 3, 2, 2, 1, 1]
    assert gc[0]["pct_acumulado"] == pytest.approx(100 * 5 / 21)
    assert gc[-1]["pct_acumulado"] == pytest.approx(100.0)
    # El 99 % de 21 son 20,79: hay que revisar todo lo no trivial (4 + 3 + 1 + 1).
    assert sum(f["filas_ps"] for f in gc if f["revisar"] == "sí") == 9
    assert all(f["revisar"] == "no" for f in gc if f["trivial"] == "sí")


def test_resumen_de_la_hoja(censo_capas):
    h = _censo(censo_capas)["resumen"]["hoja"]
    assert h["filas"] == 10
    assert h["por_clase"] == {"ganada": {"claves": 7, "filas_ps": 18}, "cambia_pa": {"claves": 1, "filas_ps": 3},
                              "conflicto_nuevo": {"claves": 1, "filas_ps": 2},
                              "perdida": {"claves": 1, "filas_ps": 1}}
    gc = h["ganada_cambia_pa"]
    assert (gc["volumen"], gc["trivial"], gc["no_trivial"]) == (21, 12, 9)
    assert (gc["a_revisar"], gc["claves_a_revisar"], gc["objetivo"]) == (9, 4, 21)


def test_transiciones_llevan_el_antes(censo_capas):
    r = _censo(censo_capas)
    por_id = {f["id"]: f for f in r["hoja"]}
    trans = {(por_id[t["id"]]["prod_ai_norm"], por_id[t["id"]]["clase"]): t for t in r["transiciones"]}
    assert set(trans[("qqepsilon", "cambia_pa")].items()) >= {("rxcui_pa_antes", "1"),
                                                                ("pa_origen_antes", "nombre"), ("filas_ps", 3)}
    assert trans[("qqalfa hydrochloride", "ganada")]["rxcui_pa_antes"] == ""
    assert trans[("qqalfa", "conflicto_nuevo")]["pa_origen_antes"] == "prod_ai"
    assert sum(t["filas_ps"] for t in r["transiciones"]) == 18 + 3 + 2 + 1


# Paso 5 · cotas

def _revisar(hoja, veredictos):
    """Copia de la hoja con veredicto y clase_error por (clase, prod_ai_norm, drugname_norm, rxcui_pa)."""
    revisada = []
    for f in hoja:
        g = dict(f)
        clave = (f["clase"], f["prod_ai_norm"], f["drugname_norm"], f["rxcui_pa"])
        if clave in veredictos:
            g["veredicto"], g["clase_error"] = veredictos[clave]
        revisada.append(g)
    return revisada


VEREDICTOS = {
    ("ganada", "qqbeta etexilate", "", "2"): ("error_principal", "profarmaco"),
    ("ganada", "", "qqmarcadelta", "4"): ("dudoso", "marca"),
    ("ganada", "qqalfa\\qqomega", "", "1"): ("error_estricto", "combinacion"),
    ("ganada", "potassium chloride", "", "7"): ("correcto", ""),
    ("conflicto_nuevo", "qqalfa", "qqnomconf", "1"): ("error_principal", "profarmaco"),
}


def test_cotas_con_errores_previos_y_dudoso(censo_capas):
    r = _censo(censo_capas)
    c = mn.cotas(r, _revisar(r["hoja"], VEREDICTOS), previo_principal=1, previo_estricto=2,
                 previo_sin_revisar=3)
    # Errores de C5: principal 4 (error) + 3 (dudoso) + 2 (conflicto) = 9; solo estricto 1.
    assert c["errores"]["principal"] == 9 and c["errores"]["estricto"] == 1
    assert c["errores"]["por_clase"] == {"profarmaco": {"filas_ps": 6, "claves": 2},
                                         "marca": {"filas_ps": 3, "claves": 1},
                                         "combinacion": {"filas_ps": 1, "claves": 1}}
    assert c["sin_revisar"] == 0
    assert c["volumen"] == {"ganada_cambia_pa": 21, "trivial": 12, "revisado": 9, "sin_revisar": 0,
                            "clasificado": 21, "proporcion_clasificada": 1.0}
    assert c["conflictos_nuevos"] == {"pares": 1, "revisados": 1, "filas_ps": 2}
    # Principal: 1 − (1 + 3 + 9 + 0) / 29 = 16/29. Estricta: 1 − (1 + 2 + 3 + 9 + 1 + 0) / 29 = 13/29.
    assert c["denominador"] == CENSO_CON_PA_DESPUES
    assert c["cota_principal"] == pytest.approx(16 / 29)
    assert c["cota_estricta"] == pytest.approx(13 / 29)
    assert c["cumple_volumen"] is True and c["conflictos_revisados"] is True
    assert c["cumple_cota"] is False and c["veto"] is True
    assert c["perdida"] == {"claves": 1, "filas_ps": 1}


def test_dudoso_cuenta_como_error_en_los_dos_criterios(censo_capas):
    r = _censo(censo_capas)
    base = {k: ("correcto", "") for k in VEREDICTOS}
    con_dudoso = dict(base)
    con_dudoso[("ganada", "", "qqmarcadelta", "4")] = ("dudoso", "")
    c0 = mn.cotas(r, _revisar(r["hoja"], base), 0, 0, 0)
    c1 = mn.cotas(r, _revisar(r["hoja"], con_dudoso), 0, 0, 0)
    assert (c0["errores"]["principal"], c1["errores"]["principal"]) == (0, 3)
    assert c0["cota_principal"] == 1.0 and c0["cota_estricta"] == 1.0
    assert c1["cota_principal"] == pytest.approx(1 - 3 / 29)
    assert c1["cota_estricta"] == pytest.approx(1 - 3 / 29)
    assert c0["cumple_cota"] is True and c0["veto"] is False


def test_cotas_sin_revisar_cuenta_como_error(censo_capas):
    r = _censo(censo_capas)
    parcial = {k: v for k, v in VEREDICTOS.items() if k[1] != "potassium chloride" and k[0] != "conflicto_nuevo"}
    c = mn.cotas(r, _revisar(r["hoja"], parcial), 0, 0, 0)
    # Sin revisar: 1 (potassium chloride) + 2 (el conflicto nuevo).
    assert c["sin_revisar"] == 3
    assert c["volumen"]["clasificado"] == 20 and c["cumple_volumen"] is False
    assert c["conflictos_revisados"] is False
    # Principal: 4 + 3 = 7 de error, más 3 sin revisar → 1 − 10/29.
    assert c["cota_principal"] == pytest.approx(1 - 10 / 29)


def test_cotas_rechazan_una_hoja_que_no_es_de_estas_versiones(censo_capas):
    r = _censo(censo_capas)
    hoja = _revisar(r["hoja"], VEREDICTOS)
    with pytest.raises(mn.ErrorDeUso):
        mn.cotas(r, hoja[1:], 0, 0, 0)                     # falta una fila
    otra = [dict(f) for f in hoja]
    otra[0]["filas_ps"] = otra[0]["filas_ps"] + 1
    with pytest.raises(mn.ErrorDeUso):
        mn.cotas(r, otra, 0, 0, 0)                         # cambia el volumen
    mala = [dict(f) for f in hoja]
    mala[0]["veredicto"] = "regular"
    with pytest.raises(mn.ErrorDeUso):
        mn.cotas(r, mala, 0, 0, 0)                         # veredicto fuera de la lista
    mala[0]["veredicto"], mala[0]["clase_error"] = "error_principal", "Con espacios"
    with pytest.raises(mn.ErrorDeUso):
        mn.cotas(r, mala, 0, 0, 0)                         # clase_error no es una etiqueta


def test_cotas_rechazan_una_clase_de_error_con_grafia(censo_capas):
    r = _censo(censo_capas)
    hoja = _revisar(r["hoja"], {("ganada", "qqbeta etexilate", "", "2"): ("error_principal", "qqbeta_etexilate")})
    with pytest.raises(mn.ErrorDeUso, match="grafía"):
        mn.cotas(r, hoja, 0, 0, 0)


# Orden de consola

def test_main_censo_escribe_hoja_transiciones_y_json_sin_grafias(censo_capas, candado, monkeypatch):
    monkeypatch.setattr(config, "RXNORM_EQUIVALENCIAS", censo_capas["equivalencias"])
    assert mn.main(["censo", "--version-antes", "0", "--version-despues", "1"], candado=candado,
                   rutas=censo_capas) == 0
    comp = pathlib.Path(censo_capas["comparaciones"])
    [hoja] = comp.glob("*_censo_h2_c5_hoja.tsv")
    [trans] = comp.glob("*_censo_h2_c5_transiciones.tsv")
    [resumen] = comp.glob("*_censo_h2_c5_volumen.json")
    assert "qqalfa hydrochloride" in hoja.read_text(encoding="utf-8")
    assert "qq" not in trans.read_text(encoding="utf-8")     # el antes no lleva grafías
    texto = resumen.read_text(encoding="utf-8")
    assert "qq" not in texto.lower() and "potassium" not in texto
    datos = json.loads(texto)
    assert datos["orden"] == "censo" and "causalidad" in datos["aviso"]
    assert datos["transiciones"]["por_clase"]["ganada"] == 18
    assert datos["tablas"]["plata/drug_curado"]["antes"]["version_leida"] == 0
    assert datos["ficheros"]["hoja"]["sha256"] and datos["ficheros"]["transiciones"]["sha256"]
    # La hoja leída vuelve a dar las mismas filas.
    assert mn.leer_hoja(hoja) == mn.censo(pathlib.Path(censo_capas["plata"]) / "drug_curado",
                                          censo_capas["equivalencias"], 0, 1, 3, 100)["hoja"]
    # No pisa una hoja que ya existe (puede estar a medio revisar).
    assert mn.main(["censo", "--version-antes", "0", "--version-despues", "1"], candado=candado,
                   rutas=censo_capas) == lanzador.SALIDA_USO


def test_main_censo_cotas_json_sin_grafias(censo_capas, candado, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "RXNORM_EQUIVALENCIAS", censo_capas["equivalencias"])
    r = _censo(censo_capas)
    revisada = tmp_path / "revisada.tsv"
    mn.escribir_hoja(_revisar(r["hoja"], VEREDICTOS), revisada)
    salida = tmp_path / "cotas.json"
    args = ["censo", "--version-antes", "0", "--version-despues", "1", "--cotas", str(revisada),
            "--previo-principal", "1", "--previo-estricto", "2", "--previo-sin-revisar", "3",
            "--salida", str(salida)]
    assert mn.main(args, candado=candado, rutas=censo_capas) == 0
    texto = salida.read_text(encoding="utf-8")
    assert "qq" not in texto.lower() and "potassium" not in texto
    datos = json.loads(texto)
    assert datos["cotas"]["cota_principal"] == pytest.approx(16 / 29)
    assert datos["cotas"]["previos"] == {"principal": 1, "estricto": 2, "sin_revisar": 3}
    assert datos["ficheros"]["hoja_revisada"]["sha256"]
    assert datos["equivalencias"]["sha256"]
    assert datos["parametros"]["h2_cota_min"] == config.RXNORM_H2_COTA_MIN
    # Con --cotas no se escribe hoja nueva.
    assert not list(pathlib.Path(censo_capas["comparaciones"]).glob("*_hoja.tsv"))


def test_main_censo_cotas_sin_previos_es_error_de_uso(censo_capas, candado, tmp_path):
    assert mn.main(["censo", "--cotas", str(tmp_path / "x.tsv")], candado=candado,
                   rutas=censo_capas) == lanzador.SALIDA_USO
