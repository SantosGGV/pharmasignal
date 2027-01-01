"""
duplicados_revision.py

Revisión a mano y estimación de la tarea 1.7 (duplicados entre remitentes
distintos). Sin Spark: deltalake y pyarrow por lotes.

    python src/analisis/duplicados_revision.py fichas
    python src/analisis/duplicados_revision.py validar [--etiquetas RUTA]
    python src/analisis/duplicados_revision.py estimar

- fichas: escribe en [rutas] revision fichas.html (local, sin red) y
  etiquetas.tsv vacío. La ficha no enseña estrato, regla, similitud ni λ.
  No pisa etiquetas ya puestas.
- validar: exige todas las fichas de la muestra etiquetadas y deja la copia
  versionable en docs/ciencia/ (ficha, etiqueta, motivo y sha256 de la muestra,
  sin datos de casos). Con --etiquetas, las guarda también en la carpeta de
  revisión (etiquetas.tsv).
- estimar: solo con la copia commiteada en HEAD.

Las etiquetas son de Santos: nada de este módulo etiqueta, sugiere ni rellena.

Método (dictamen previo, docs/ciencia/2026-12-29_1.7-dictamen-previo.md, §5–§7):
- Definición de duplicado para quien revisa: Janiczak S, et al. An evaluation of
  duplicate adverse event reports characteristics in the FDA Adverse Event
  Reporting System. Drug Saf 2025;48(10):1119-1126.
- Con p_h = duplicados / n_h en cada estrato h (S1, S2) y «no se puede saber»
  en el denominador, T = (N1·p1 + N2·p2) / |E|. La cota superior es la misma
  fórmula contando «no se puede saber» como duplicado.
- IC95: intervalo de Wilson (l_h, u_h) en cada estrato (Wilson EB. J Am Stat
  Assoc 1927;22:209-212), combinados con MOVER (Newcombe RG. Stat Med
  1998;17(8):873-890; Zou GY, Donner A. Stat Med 2008;27(10):1693-1702). Con
  W_h = N_h / |E|: inferior = T − √Σ W_h²(p_h − l_h)²,
  superior = T + √Σ W_h²(u_h − p_h)². Un estrato revisado entero no aporta error.
- Orden inverso (anexo A3 del 01/01/2027; decisión del dictamen, sin cita): en
  cada estrato, cambio = |N_inverso − N_directo| / N_directo. Si alguno supera
  orden_inverso_cambio_max (con N_directo = 0, cualquier N_inverso > 0) se
  publica el rango de N1, N2 y T. T principal es la del orden directo; la del
  inverso usa p_h, l_h y u_h de la muestra del directo, que es un supuesto.

Señal no es causalidad, y una tasa de notificación no es una incidencia. Aquí
se mide un defecto de la base, no un riesgo.

Códigos de salida: 0 bien, 2 entrada o uso no válido, 3 tope de memoria
superado, 75 candado del lanzador ocupado.
"""

import argparse
import base64
import hashlib
import html
import json
import math
import os
import re
import shutil
# subprocess solo lanza git por ruta absoluta y sin shell, para leer HEAD.
import subprocess  # nosec B404
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import config, lanzador, sello  # noqa: E402
from src.analisis.medir_sesgo_pais import TopeSuperado, lotes, wilson  # noqa: E402

SALIDA_DATOS = 2
SALIDA_TOPE = 3
SALIDA_OCUPADO = 75

TABLA_MUESTRA = "duplicados_muestra"
FICHAS_HTML = "fichas.html"
ETIQUETAS_TSV = "etiquetas.tsv"
# Copia versionable de las etiquetas, relativa a la raíz del repositorio.
COPIA_ETIQUETAS = "docs/ciencia/2026-12-29_1.7-anexo-etiquetas.tsv"

ESTRATOS = ("S1", "S2")
CASI = "casi"
COLUMNAS_MUESTRA = ("ficha", "estrato", "caseid", "primaryid", "caseid_precedente", "primaryid_precedente")
COLUMNAS_ETIQUETAS = ("ficha", "etiqueta", "motivo", "muestra_sha256")

DUPLICADO, NO_DUPLICADO, NO_SE_SABE = "duplicado", "no_duplicado", "no_se_sabe"
ETIQUETAS = (DUPLICADO, NO_DUPLICADO, NO_SE_SABE)
MOTIVOS = ("a", "b", "c", "d")

RE_FICHA = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
RE_SHA256 = re.compile(r"^[0-9a-f]{64}$")
SUPUESTO_INVERSO = ("La T del orden inverso usa las precisiones de la muestra del orden directo: es un supuesto. "
                    "La T principal es la del orden directo.")

# Tablas de plata de las fichas: demo, drug y reac tienen que estar en el sello
# de la muestra; indi y ther se admiten si salen de la misma curación de demo.
TABLAS_REGLA = ("demo_curado", "drug_curado", "reac_curado")
TABLAS_EXTRA = ("indi_curado", "ther_curado")
COLUMNAS_PLATA = {
    "demo_curado": ("primaryid", "caseid", "caseversion", "i_f_code", "rept_cod", "occp_cod", "mfr_sndr",
                    "mfr_num", "auth_num", "lit_ref", "init_fda_dt", "fda_dt", "mfr_dt", "rept_dt",
                    "event_dt", "age", "age_cod", "sex", "wt", "wt_cod", "reporter_country", "occr_country"),
    "drug_curado": ("primaryid", "drug_seq", "role_cod", "drugname", "prod_ai", "route", "dose_vbm",
                    "dose_amt", "dose_unit", "dose_form", "dose_freq", "cum_dose_chr", "cum_dose_unit",
                    "lot_num"),
    "reac_curado": ("primaryid", "pt"),
    "indi_curado": ("primaryid", "indi_drug_seq", "indi_pt"),
    "ther_curado": ("primaryid", "dsg_drug_seq", "start_dt", "end_dt", "dur", "dur_cod"),
}

# Factores exactos a kilogramos de las unidades de peso de FAERS.
A_KG = {"KG": 1.0, "LBS": 0.45359237, "GMS": 0.001}


class DatosNoValidos(Exception):
    pass


# ── Muestra y resumen ─────────────────────────────────────────────────────────

def _orden_ficha(ficha):
    return (0, int(ficha), ficha) if ficha.isdigit() else (1, 0, ficha)


def carpeta_revision():
    return Path(config.RUTAS_REVISION)


def _es_entero(x):
    return isinstance(x, int) and not isinstance(x, bool)


def validar_resumen(resumen):
    """Comprueba las claves y los tipos del resumen de la medición."""
    for clave in ("n_evaluables", "n1", "n2", "lambda_s1", "lambda_s2", "muestra_sha256",
                  "recuento_orden_inverso"):
        if clave not in resumen:
            raise DatosNoValidos(f"al resumen le falta «{clave}»")
    for clave in ("n_evaluables", "n1", "n2"):
        if not _es_entero(resumen[clave]) or resumen[clave] < 0:
            raise DatosNoValidos(f"«{clave}» del resumen tiene que ser un entero no negativo")
    if resumen["n_evaluables"] == 0 or resumen["n1"] + resumen["n2"] > resumen["n_evaluables"]:
        raise DatosNoValidos("«n_evaluables» del resumen no encaja con «n1» y «n2»")
    inverso = resumen["recuento_orden_inverso"]
    if (not isinstance(inverso, dict)
            or not all(_es_entero(inverso.get(c)) and inverso[c] >= 0 for c in ("n1", "n2"))
            or inverso["n1"] + inverso["n2"] > resumen["n_evaluables"]):
        raise DatosNoValidos("«recuento_orden_inverso» del resumen tiene que traer «n1» y «n2», enteros no "
                             "negativos que quepan en «n_evaluables»")
    for clave in ("lambda_s1", "lambda_s2"):
        v = resumen[clave]
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))
                              or not math.isfinite(v) or v < 0):
            raise DatosNoValidos(f"«{clave}» del resumen tiene que ser un número no negativo o null")
    if not isinstance(resumen["muestra_sha256"], str) or not RE_SHA256.fullmatch(resumen["muestra_sha256"]):
        raise DatosNoValidos("«muestra_sha256» del resumen no es un sha256")


def validar_muestra(filas, resumen):
    """Filas de la muestra, comprobadas contra el reparto preregistrado (§5) y
    ordenadas por número de ficha."""
    if not filas:
        raise DatosNoValidos("la muestra está vacía")
    filas = [{c: None if f.get(c) is None else str(f[c]) for c in COLUMNAS_MUESTRA} for f in filas]
    for f in filas:
        if any(v is None for v in f.values()):
            raise DatosNoValidos("la muestra tiene valores nulos")
        if not RE_FICHA.fullmatch(f["ficha"]):
            raise DatosNoValidos("la muestra tiene un identificador de ficha no válido")
        if f["estrato"] not in (*ESTRATOS, CASI):
            raise DatosNoValidos("la muestra tiene un estrato desconocido")
        if f["caseid"] == f["caseid_precedente"]:
            raise DatosNoValidos(f"la ficha {f['ficha']} compara un caso consigo mismo")
    if len({f["ficha"] for f in filas}) != len(filas):
        raise DatosNoValidos("la muestra repite identificadores de ficha")
    n = {e: sum(f["estrato"] == e for f in filas) for e in (*ESTRATOS, CASI)}
    n1, n2 = resumen["n1"], resumen["n2"]
    cupo1, cupo2 = config.CURACION_DUPLICADOS_MUESTRA_ESTRICTA, config.CURACION_DUPLICADOS_MUESTRA_RELAJADA
    # Un estrato con menos casos que su cupo se revisa entero y lo que sobra pasa al otro.
    esperado = {"S1": min(n1, cupo1 + max(0, cupo2 - n2)), "S2": min(n2, cupo2 + max(0, cupo1 - n1))}
    # Sin recuentos en el mensaje: antes de etiquetar no se enseñan cifras por estrato.
    if any(n[e] != esperado[e] for e in ESTRATOS) or n[CASI] > config.CURACION_DUPLICADOS_MUESTRA_CASI:
        raise DatosNoValidos("el reparto de la muestra no es el preregistrado")
    filas = sorted(filas, key=lambda f: _orden_ficha(f["ficha"]))
    if huella_muestra(filas) != resumen["muestra_sha256"]:
        raise DatosNoValidos("la tabla de la muestra no es la del «muestra_sha256» del resumen")
    return filas


def huella_muestra(filas):
    """sha256 de la muestra, como reglas.huella_muestra (que importa pyspark): una
    línea por ficha, columnas separadas por tabulador y terminadas en salto de
    línea. Las filas llegan en el orden de la ficha."""
    texto = "".join("\t".join(f[c] for c in COLUMNAS_MUESTRA) + "\n" for f in filas)
    return hashlib.sha256(texto.encode()).hexdigest()


def cargar_muestra(carpeta=None):
    """(filas, resumen, sello) de la muestra sellada y el resumen de su misma ejecución."""
    from deltalake import DeltaTable
    carpeta = carpeta_revision() if carpeta is None else Path(carpeta)
    ruta = carpeta / TABLA_MUESTRA
    if not (ruta / "_delta_log").is_dir():
        raise DatosNoValidos(f"no está la tabla {TABLA_MUESTRA}: antes hay que medir los duplicados")
    s = sello.leer(ruta)
    if s is None:
        raise DatosNoValidos(f"la tabla {TABLA_MUESTRA} no tiene sello")
    fichero = carpeta / f"resumen_{s['ejecucion']}.json"
    if not fichero.is_file():
        raise DatosNoValidos(f"no está {fichero.name}, el resumen de la ejecución de la muestra")
    try:
        resumen = json.loads(fichero.read_text(encoding="utf-8"))
    except ValueError:
        raise DatosNoValidos(f"{fichero.name} no es un JSON válido") from None
    if not isinstance(resumen, dict):
        raise DatosNoValidos(f"{fichero.name} no es un objeto JSON")
    validar_resumen(resumen)
    # Sin hilos: con to_pyarrow_table() (pyarrow 24.0.0, deltalake 1.6.2) el
    # proceso puede abortar al salir (código 134).
    dataset = DeltaTable(str(ruta), version=s["version_tabla"]).to_pyarrow_dataset()
    filas = dataset.to_table(use_threads=False).to_pylist()
    return validar_muestra(filas, resumen), resumen, s


# ── Etiquetas ─────────────────────────────────────────────────────────────────

def tsv(filas):
    """Texto TSV de las etiquetas: [(ficha, etiqueta, motivo, muestra_sha256)]."""
    return "".join("\t".join(f) + "\n" for f in (COLUMNAS_ETIQUETAS, *filas))


def leer_tsv(texto):
    """Filas (ficha, etiqueta, motivo, sha256) de un TSV de etiquetas."""
    lineas = [linea.rstrip("\r") for linea in texto.lstrip("\ufeff").split("\n")]
    while lineas and not lineas[-1].strip():
        lineas.pop()
    if not lineas or tuple(lineas[0].split("\t")) != COLUMNAS_ETIQUETAS:
        raise DatosNoValidos("la cabecera de las etiquetas no es " + " | ".join(COLUMNAS_ETIQUETAS))
    filas = []
    for i, linea in enumerate(lineas[1:], start=2):
        campos = tuple(c.strip() for c in linea.split("\t"))
        if len(campos) != len(COLUMNAS_ETIQUETAS):
            raise DatosNoValidos(f"la línea {i} de las etiquetas no tiene {len(COLUMNAS_ETIQUETAS)} columnas")
        filas.append(campos)
    return filas


def comprobar_etiquetas(filas, fichas, muestra_sha256):
    """{ficha: (etiqueta, motivo)} si están todas las fichas con etiquetas válidas."""
    errores, salida = [], {}
    for ficha, etiqueta, motivo, sha in filas:
        nombre = ficha if RE_FICHA.fullmatch(ficha) else "(no válida)"
        if sha != muestra_sha256:
            errores.append(f"ficha {nombre}: es de otra muestra")
        if ficha not in fichas:
            errores.append(f"ficha {nombre}: no está en la muestra")
        elif ficha in salida:
            errores.append(f"ficha {nombre}: repetida")
        elif etiqueta not in ETIQUETAS:
            errores.append(f"ficha {nombre}: sin etiqueta válida")
        elif etiqueta == DUPLICADO and motivo not in MOTIVOS:
            errores.append(f"ficha {nombre}: un duplicado lleva motivo {', '.join(MOTIVOS)}")
        elif etiqueta != DUPLICADO and motivo:
            errores.append(f"ficha {nombre}: solo un duplicado lleva motivo")
        salida.setdefault(ficha, (etiqueta, motivo))
    faltan = [f for f in fichas if f not in salida]
    if faltan:
        errores.append(f"faltan {len(faltan)} fichas")
    if errores:
        mas = f" (y {len(errores) - 10} más)" if len(errores) > 10 else ""
        raise DatosNoValidos(f"etiquetas incompletas o no válidas: {'; '.join(errores[-10:])}{mas}")
    return salida


# ── Lectura de plata ──────────────────────────────────────────────────────────

def _ruta_plata(tabla):
    return Path(config.RUTAS_PLATA) / tabla


def versiones_plata(sello_muestra):
    """Versión Delta de cada tabla de plata de las fichas, según el sello de la muestra."""
    entradas = sello_muestra["entradas"]
    versiones = {}
    for tabla in TABLAS_REGLA:
        clave = sello.relativa(_ruta_plata(tabla))
        if clave not in entradas:
            raise DatosNoValidos(f"el sello de la muestra no anota la versión de {tabla}")
        versiones[tabla] = entradas[clave]
    clave_demo = sello.relativa(_ruta_plata("demo_curado"))
    for tabla in TABLAS_EXTRA:
        clave = sello.relativa(_ruta_plata(tabla))
        if clave in entradas:
            versiones[tabla] = entradas[clave]
            continue
        s = sello.leer(_ruta_plata(tabla))
        if s is None or s["entradas"].get(clave_demo) != versiones["demo_curado"]:
            raise DatosNoValidos(f"{tabla} no sale de la misma versión de demo_curado que la muestra")
        versiones[tabla] = s["version_tabla"]
    return versiones


class _SinHilos:
    """Dataset de pyarrow que lotes() recorre sin hilos, por el mismo aborto al
    salir que en cargar_muestra()."""

    def __init__(self, dataset):
        self.dataset = dataset

    def to_batches(self, **opciones):
        return self.dataset.to_batches(use_threads=False, **opciones)


def leer_casos(primaryids, versiones, tope_gb=None):
    """{tabla: {primaryid: [filas distintas]}} de los primaryid pedidos, por lotes."""
    from deltalake import DeltaTable
    tope_gb = config.CIENCIA_MEMORIA_GB if tope_gb is None else tope_gb
    ids = pa.array(sorted(primaryids), pa.string())
    salida = {}
    for tabla, version in versiones.items():
        dataset = DeltaTable(str(_ruta_plata(tabla)), version=version).to_pyarrow_dataset()
        columnas = [c for c in COLUMNAS_PLATA[tabla] if c in dataset.schema.names]
        por_id = {}
        for lote in lotes(_SinHilos(dataset), columnas, pc.field("primaryid").isin(ids), config.CIENCIA_FILAS_LOTE,
                          tope_gb):
            for fila in lote.to_pylist():
                # Las tablas hijas tienen filas repetidas en algunos casos: una vez cada una.
                por_id.setdefault(fila["primaryid"], {})[tuple(fila.values())] = fila
        salida[tabla] = {k: list(v.values()) for k, v in por_id.items()}
    return salida


# ── HTML ──────────────────────────────────────────────────────────────────────

def _e(valor):
    """Texto de FAERS listo para HTML: escapado y sin caracteres de control."""
    if valor is None or str(valor).strip() == "":
        return "—"
    limpio = "".join(c if c.isprintable() else " " for c in str(valor))
    return html.escape(limpio, quote=True)


def _fecha(valor):
    v = (valor or "").strip()
    if len(v) == 8 and v.isdigit():
        return f"{v[:4]}-{v[4:6]}-{v[6:]}"
    if len(v) == 6 and v.isdigit():
        return f"{v[:4]}-{v[4:]}"
    return v


def peso_kg(wt, wt_cod):
    """Peso en kg como texto; si la unidad o el número no se entienden, el dato tal cual."""
    if wt is None or not str(wt).strip():
        return None
    unidad = (wt_cod or "").strip().upper()
    try:
        valor = float(wt)
    except ValueError:
        valor = math.nan
    if unidad not in A_KG or not math.isfinite(valor):
        return f"{wt} (unidad: {wt_cod or 'sin unidad'})"
    kg = f"{valor * A_KG[unidad]:.1f} kg"
    return kg if unidad == "KG" else f"{kg} ({wt} {unidad})"


def _campos_demo(d):
    edad = " ".join(x for x in (d.get("age"), d.get("age_cod")) if x)
    return (
        ("Caso (caseid)", d.get("caseid")),
        ("Informe (primaryid)", d.get("primaryid")),
        ("Versión", d.get("caseversion")),
        ("Inicial o seguimiento", d.get("i_f_code")),
        ("Tipo de informe", d.get("rept_cod")),
        ("Profesión del notificador", d.get("occp_cod")),
        ("Remitente", d.get("mfr_sndr")),
        ("Número del titular (mfr_num)", d.get("mfr_num")),
        ("Número de autoridad (auth_num)", d.get("auth_num")),
        ("Publicación (lit_ref)", d.get("lit_ref")),
        ("Primera recepción FDA", _fecha(d.get("init_fda_dt"))),
        ("Recepción de la versión", _fecha(d.get("fda_dt"))),
        ("Recepción por el titular", _fecha(d.get("mfr_dt"))),
        ("Fecha del informe", _fecha(d.get("rept_dt"))),
        ("Fecha del acontecimiento", _fecha(d.get("event_dt"))),
        ("Edad", edad),
        ("Sexo", d.get("sex")),
        ("Peso", peso_kg(d.get("wt"), d.get("wt_cod"))),
        ("País del notificador", d.get("reporter_country")),
        ("País del acontecimiento", d.get("occr_country")),
    )


def _seq(fila, clave="drug_seq"):
    return (fila.get(clave) or "").strip()


def _numero(texto):
    return (0, int(texto), "") if texto.isdecimal() else (1, 0, texto)


def _terapia(t):
    partes = f"inicio {_e(_fecha(t.get('start_dt')))} · fin {_e(_fecha(t.get('end_dt')))}"
    if t.get("dur"):
        partes += f" · duración {_e(t.get('dur'))} {_e(t.get('dur_cod'))}"
    return partes


def _lista(elementos):
    if not elementos:
        return "<p>—</p>"
    return "<ul>" + "".join(f"<li>{x}</li>" for x in elementos) + "</ul>"


def _farmacos(drug, indi, ther):
    salida, vistos = [], set()
    for f in sorted(drug, key=lambda f: (_numero(_seq(f)), f.get("drugname") or "")):
        seq = _seq(f)
        vistos.add(seq)
        detalle = [
            ("Principio activo", f.get("prod_ai")),
            ("Vía", f.get("route")),
            ("Dosis (texto)", f.get("dose_vbm")),
            ("Dosis", " ".join(x for x in (f.get("dose_amt"), f.get("dose_unit")) if x)),
            ("Forma", f.get("dose_form")),
            ("Frecuencia", f.get("dose_freq")),
            ("Dosis acumulada", " ".join(x for x in (f.get("cum_dose_chr"), f.get("cum_dose_unit")) if x)),
            ("Lote", f.get("lot_num")),
        ]
        lineas = [f"<b>{_e(seq)} · {_e(f.get('role_cod'))} · {_e(f.get('drugname'))}</b>"]
        lineas += [f"{n}: {_e(v)}" for n, v in detalle if v]
        lineas += [f"Indicación: {_e(i.get('indi_pt'))}" for i in indi if _seq(i, "indi_drug_seq") == seq]
        lineas += [f"Tratamiento: {_terapia(t)}" for t in ther if _seq(t, "dsg_drug_seq") == seq]
        salida.append("<br>".join(lineas))
    salida += [f"Indicación sin fármaco asociado: {_e(i.get('indi_pt'))}"
               for i in indi if _seq(i, "indi_drug_seq") not in vistos]
    salida += [f"Tratamiento sin fármaco asociado: {_terapia(t)}"
               for t in ther if _seq(t, "dsg_drug_seq") not in vistos]
    return _lista(salida)


def _botones():
    botones = [(DUPLICADO, m, f"Duplicado ({m})") for m in MOTIVOS]
    botones += [(NO_DUPLICADO, "", "No duplicado"), (NO_SE_SABE, "", "No se puede saber"), ("", "", "Quitar")]
    return "".join(f'<button type="button" data-e="{e}" data-m="{m}" aria-pressed="false">{t}</button>'
                   for e, m, t in botones)


def _ficha(fila, casos):
    ids = (fila["primaryid_precedente"], fila["primaryid"])
    demos = []
    for pid, caseid in zip(ids, (fila["caseid_precedente"], fila["caseid"])):
        filas = casos["demo_curado"].get(pid, [])
        if len(filas) != 1 or filas[0].get("caseid") != caseid:
            raise DatosNoValidos(f"la ficha {fila['ficha']} no encuentra su caso en demo_curado")
        demos.append(filas[0])
    campos = "".join(
        f"<tr><th>{nombre}</th><td>{_e(a)}</td><td>{_e(b)}</td></tr>"
        for (nombre, a), (_, b) in zip(_campos_demo(demos[0]), _campos_demo(demos[1])))
    farmacos = "".join(
        "<td>" + _farmacos(casos["drug_curado"].get(p, []), casos["indi_curado"].get(p, []),
                           casos["ther_curado"].get(p, [])) + "</td>" for p in ids)
    reacciones = "".join(
        "<td>" + _lista(sorted({_e(r.get("pt")) for r in casos["reac_curado"].get(p, [])})) + "</td>" for p in ids)
    ficha = _e(fila["ficha"])
    return (f'<section class="ficha" data-ficha="{ficha}"><h2>Ficha {ficha}</h2>'
            '<table><tr><th></th><th>Caso A</th><th>Caso B</th></tr>'
            f"{campos}<tr><th>Fármacos</th>{farmacos}</tr><tr><th>Reacciones</th>{reacciones}</tr></table>"
            f'<p class="botones">{_botones()}</p></section>')


# Definición para quien revisa (dictamen previo §6; Janiczak 2025).
DEFINICION = """
<p><b>Duplicado:</b> los dos informes describen el mismo acontecimiento, en la misma persona,
con los mismos medicamentos y en el mismo momento (Janiczak 2025).</p>
<table>
<tr><th>Etiqueta</th><th>Cuándo</th></tr>
<tr><td><b>Duplicado</b></td><td>Nada incompatible y, además, <b>una</b> de estas: (a) el mismo número de caso
de una autoridad o de un titular en mfr_num o auth_num; (b) la misma publicación y el mismo paciente;
(c) dos coincidencias fuera de la regla: peso (± 1 kg), fechas de tratamiento, dosis y vía, indicación, lote;
(d) ≥ 5 fármacos y ≥ 3 reacciones comunes.</td></tr>
<tr><td><b>No duplicado</b></td><td>Algo incompatible: pesos que difieren más de un 10 %, tratamientos con fechas
que no encajan, publicaciones distintas o pacientes distintos de una misma serie. También madre e hijo,
o dos episodios de la misma persona.</td></tr>
<tr><td><b>No se puede saber</b></td><td>Todo lo demás. Parecerse solo en los campos de la regla
<b>no basta</b>.</td></tr>
</table>
<p>Un desenlace distinto no es incompatible. mfr_num puede llevar el número de la autoridad de origen.
El mismo lit_ref no basta: un artículo puede describir varios pacientes.</p>
"""

ESTILO = """
body{font-family:sans-serif;margin:1rem;max-width:100rem}
table{border-collapse:collapse;width:100%;table-layout:fixed}
th,td{border:1px solid #888;padding:.25rem .5rem;text-align:left;vertical-align:top;overflow-wrap:anywhere}
tr>th:first-child{width:16rem}
ul{margin:0;padding-left:1.2rem}
li{margin-bottom:.4rem}
.ficha{margin-bottom:3rem}
button{margin:0 .4rem .4rem 0;padding:.4rem .8rem}
button[aria-pressed="true"]{background:#000;color:#fff}
header{position:sticky;top:0;background:#fff;border-bottom:2px solid #000;padding:.5rem 0}
"""

GUION = """
"use strict";
const muestra = document.body.dataset.muestra;
const clave = "pharmasignal-1.7-" + muestra;
const cabecera = ["ficha", "etiqueta", "motivo", "muestra_sha256"];
const motivos = ["a", "b", "c", "d"];
const fichas = Array.from(document.querySelectorAll("section.ficha"));
const aviso = document.getElementById("aviso");
let estado = new Map();

function valida(e, m) {
  if (e === "duplicado") { return motivos.includes(m); }
  return (e === "no_duplicado" || e === "no_se_sabe") && m === "";
}
function guardar() {
  try {
    localStorage.setItem(clave, JSON.stringify(Array.from(estado)));
  } catch (err) {
    aviso.textContent = "El navegador no guarda el avance: exporta el TSV antes de cerrar.";
  }
}
function pintar() {
  for (const s of fichas) {
    const v = estado.get(s.dataset.ficha);
    for (const b of s.querySelectorAll("button")) {
      const marcado = Boolean(v) && v[0] === b.dataset.e && v[1] === b.dataset.m;
      b.setAttribute("aria-pressed", marcado ? "true" : "false");
    }
  }
  document.getElementById("avance").textContent = estado.size + " de " + fichas.length + " etiquetadas";
}
try {
  estado = new Map(JSON.parse(localStorage.getItem(clave) || "[]"));
} catch (err) {
  aviso.textContent = "No se ha podido leer el avance guardado: importa tu último TSV.";
}
for (const s of fichas) {
  for (const b of s.querySelectorAll("button")) {
    b.addEventListener("click", () => {
      if (b.dataset.e) {
        estado.set(s.dataset.ficha, [b.dataset.e, b.dataset.m]);
      } else {
        estado.delete(s.dataset.ficha);
      }
      guardar();
      pintar();
    });
  }
}
document.getElementById("exportar").addEventListener("click", () => {
  const lineas = [cabecera.join("\\t")];
  for (const s of fichas) {
    const v = estado.get(s.dataset.ficha) || ["", ""];
    lineas.push([s.dataset.ficha, v[0], v[1], muestra].join("\\t"));
  }
  const enlace = document.createElement("a");
  enlace.href = URL.createObjectURL(new Blob([lineas.join("\\n") + "\\n"], {type: "text/tab-separated-values"}));
  enlace.download = "etiquetas.tsv";
  enlace.click();
  URL.revokeObjectURL(enlace.href);
});
document.getElementById("importar").addEventListener("change", (ev) => {
  const fichero = ev.target.files[0];
  if (!fichero) { return; }
  const lector = new FileReader();
  lector.addEventListener("load", () => {
    const lineas = String(lector.result).replace(/^\\uFEFF/, "").split(/\\r?\\n/);
    if (lineas[0] !== cabecera.join("\\t")) {
      aviso.textContent = "Ese fichero no es un TSV de etiquetas.";
      return;
    }
    const conocidas = new Set(fichas.map((s) => s.dataset.ficha));
    let leidas = 0;
    for (const linea of lineas.slice(1)) {
      const [f, e, m, h] = linea.split("\\t");
      if (conocidas.has(f) && h === muestra && valida(e, m)) {
        estado.set(f, [e, m]);
        leidas += 1;
      }
    }
    aviso.textContent = "Etiquetas importadas: " + leidas;
    guardar();
    pintar();
  });
  lector.readAsText(fichero);
  ev.target.value = "";
});
pintar();
"""


def _huella_csp(texto):
    return "'sha256-" + base64.b64encode(hashlib.sha256(texto.encode("utf-8")).digest()).decode("ascii") + "'"


def pagina(filas, casos, muestra_sha256, traza):
    """HTML autocontenido de las fichas. No recibe ni escribe el estrato."""
    csp = (f"default-src 'none'; script-src {_huella_csp(GUION)}; style-src {_huella_csp(ESTILO)}; "
           "base-uri 'none'; form-action 'none'")
    return (
        '<!doctype html>\n<html lang="es"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{csp}">'
        '<meta name="referrer" content="no-referrer">'
        f"<title>PharmaSignal 1.7 · fichas</title><style>{ESTILO}</style></head>"
        f'<body data-muestra="{_e(muestra_sha256)}">'
        "<h1>Revisión de pares de informes (1.7)</h1>"
        "<p>Fichero local con datos de casos: no se comparte ni se versiona. Señal no es causalidad, "
        "y una tasa de notificación no es una incidencia.</p>"
        f"{DEFINICION}"
        '<header><span id="avance"></span> · <button type="button" id="exportar">Exportar TSV</button> '
        'Importar TSV <input type="file" id="importar" accept=".tsv,text/tab-separated-values"> '
        '<span id="aviso"></span></header>'
        + "".join(_ficha(f, casos) for f in filas)
        + f"<footer><p>{_e(traza)}</p></footer><script>{GUION}</script></body></html>\n"
    )


# ── Subórdenes ────────────────────────────────────────────────────────────────

def _escribir_privado(ruta, texto):
    """Escribe de una vez y con permisos solo para el usuario."""
    temporal = ruta.with_name(ruta.name + ".tmp")
    temporal.unlink(missing_ok=True)
    fd = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(texto)
    os.replace(temporal, ruta)


def _con_etiquetas(ruta, fichas, muestra_sha256):
    """True si etiquetas.tsv ya tiene alguna etiqueta puesta; falla si son de otra muestra."""
    if not ruta.exists():
        return False
    filas = leer_tsv(ruta.read_text(encoding="utf-8-sig"))
    if not any(etiqueta or motivo for _, etiqueta, motivo, _ in filas):
        return False
    if sorted(f[0] for f in filas) != sorted(fichas) or any(f[3] != muestra_sha256 for f in filas):
        raise DatosNoValidos(f"{ruta.name} tiene etiquetas de otra muestra y no se pisa: apártalo")
    return True


def generar_fichas():
    carpeta = carpeta_revision()
    filas, resumen, s = cargar_muestra(carpeta)
    sha = resumen["muestra_sha256"]
    fichas = [f["ficha"] for f in filas]
    etiquetas = carpeta / ETIQUETAS_TSV
    conservar = _con_etiquetas(etiquetas, fichas, sha)
    versiones = versiones_plata(s)
    primaryids = {f[c] for f in filas for c in ("primaryid", "primaryid_precedente")}
    casos = leer_casos(primaryids, versiones)
    commit, sucio = sello.estado_git(config.RAIZ_REPO)
    traza = (f"Muestra {sha} · ejecución {s['ejecucion']} · commit de la muestra {s['commit']} · "
             f"commit de las fichas {commit}{' con cambios sin commitear' if sucio else ''} · "
             "plata: " + ", ".join(f"{t} v{v}" for t, v in versiones.items()))
    _escribir_privado(carpeta / FICHAS_HTML, pagina(filas, casos, sha, traza))
    if not conservar:
        _escribir_privado(etiquetas, tsv([(f, "", "", sha) for f in fichas]))
    print(f"{len(filas)} fichas en {carpeta / FICHAS_HTML}")
    print(f"{ETIQUETAS_TSV}: " + ("ya tenía etiquetas y no se toca" if conservar else "vacío"))


def _en_head(raiz, relativa):
    """Bytes de un fichero en HEAD, o None si no está commiteado."""
    git = shutil.which("git")
    if git is None:
        raise DatosNoValidos("no está git: no se puede comprobar que las etiquetas estén commiteadas")
    r = subprocess.run([git, "-C", str(raiz), "show", f"HEAD:{relativa}"],  # nosec B603
                       capture_output=True)
    return r.stdout if r.returncode == 0 else None


def validar(ruta_etiquetas=None, raiz=None):
    raiz = config.RAIZ_REPO if raiz is None else Path(raiz)
    carpeta = carpeta_revision()
    filas, resumen, _ = cargar_muestra(carpeta)
    fichas = [f["ficha"] for f in filas]
    sha = resumen["muestra_sha256"]
    origen = carpeta / ETIQUETAS_TSV if ruta_etiquetas is None else Path(ruta_etiquetas)
    if not origen.is_file():
        raise DatosNoValidos(f"no está el fichero de etiquetas {origen.name}")
    etiquetas = comprobar_etiquetas(leer_tsv(origen.read_text(encoding="utf-8-sig")), fichas, sha)
    texto = tsv([(f, *etiquetas[f], sha) for f in fichas])
    fijadas = _en_head(raiz, COPIA_ETIQUETAS)
    if fijadas is not None and fijadas != texto.encode("utf-8"):
        raise DatosNoValidos(f"{COPIA_ETIQUETAS} ya está commiteado con otras etiquetas y no se pisa")
    if ruta_etiquetas is not None:
        _escribir_privado(carpeta / ETIQUETAS_TSV, texto)
    destino = raiz / COPIA_ETIQUETAS
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(texto, encoding="utf-8", newline="\n")
    print(f"{len(fichas)} etiquetas válidas. Copia en {COPIA_ETIQUETAS}: hay que commitearla antes de «estimar».")


# ── Estimador ─────────────────────────────────────────────────────────────────

def _mover(total, partes):
    """IC por MOVER de T = Σ W·p. partes: [(W, p, l, u)] de los estratos no revisados enteros."""
    inferior = total - math.sqrt(sum((w * (p - l)) ** 2 for w, p, l, _ in partes))
    superior = total + math.sqrt(sum((w * (u - p)) ** 2 for w, p, _, u in partes))
    return [inferior, superior]


def estimar_tasa(estratos, n_evaluables):
    """T y la cota superior con su IC95.

    estratos: {"S1": (N, n, duplicados, no_se_sabe), "S2": (...)}, con N los
    candidatos del estrato y n los revisados.
    """
    por_estrato, totales = {}, {"confirmables": 0.0, "cota_superior": 0.0}
    partes = {k: [] for k in totales}
    for nombre, (poblacion, n, dup, nss) in estratos.items():
        if not (0 <= n <= poblacion and 0 <= dup and 0 <= nss and dup + nss <= n):
            raise DatosNoValidos(f"recuentos incoherentes en {nombre}")
        if poblacion and not n:
            raise DatosNoValidos(f"{nombre} tiene candidatos y ninguno revisado")
        w = poblacion / n_evaluables
        salida = {"N": poblacion, "n": n, "duplicados": dup, "no_se_sabe": nss, "tasa_candidatos": w}
        for clave, x in (("confirmables", dup), ("cota_superior", dup + nss)):
            if not n:
                salida[clave] = None
                continue
            p = x / n
            entero = n == poblacion
            l, u = (p, p) if entero else wilson(x, n)
            salida[clave] = {"p": p, "ic95": [l, u]}
            totales[clave] += w * p
            if not entero:
                partes[clave].append((w, p, l, u))
        por_estrato[nombre] = salida
    return {"n_evaluables": n_evaluables, "estratos": por_estrato,
            **{k: {"T": totales[k], "ic95": _mover(totales[k], partes[k])} for k in totales}}


def _supera(valor, umbral):
    """valor > umbral, sin que un residuo de coma flotante cuente como superarlo."""
    return round(valor - umbral, 12) > 0


def _cambio_relativo(directo, inverso):
    """|inverso − directo| / directo; None si directo es 0 y el inverso no (no hay cociente)."""
    if directo:
        return abs(inverso - directo) / directo
    return None if inverso else 0.0


def orden_inverso(estimacion, inverso):
    """Anexo A3 del dictamen previo (01/01/2027): N1 y N2 por separado.

    inverso: {"S1": N, "S2": N} con el orden inverso. Su T es Σ N_h·p_h / |E|, con
    p_h y el intervalo de Wilson de la muestra del orden directo (un supuesto),
    combinados con MOVER como en estimar_tasa: un estrato revisado entero sigue
    sin aportar error. Sin p_h para un estrato con N_inverso > 0, no hay T.
    """
    estratos = estimacion["estratos"]
    directo = {h: estratos[h]["N"] for h in ESTRATOS}
    cambios = {h: _cambio_relativo(directo[h], inverso[h]) for h in ESTRATOS}
    publicar = any(c is None or _supera(c, config.CURACION_DUPLICADOS_ORDEN_INVERSO_CAMBIO_MAX)
                   for c in cambios.values())
    total, partes, calculable = 0.0, [], True
    for h in ESTRATOS:
        if not inverso[h]:
            continue
        muestra = estratos[h]["confirmables"]
        if muestra is None:
            calculable = False
            continue
        w = inverso[h] / estimacion["n_evaluables"]
        total += w * muestra["p"]
        partes.append((w, muestra["p"], *muestra["ic95"]))
    principal = estimacion["confirmables"]
    t_inverso = total if calculable else None
    rango = None
    if publicar:
        rango = {"N1": sorted((directo["S1"], inverso["S1"])), "N2": sorted((directo["S2"], inverso["S2"])),
                 "T": sorted((principal["T"], t_inverso)) if calculable else None}
    return {
        "cambio_relativo": cambios,
        "publicar_rango": publicar,
        "rango": rango,
        "directo": {"N1": directo["S1"], "N2": directo["S2"], "T": principal["T"], "ic95": principal["ic95"]},
        "inverso": {"N1": inverso["S1"], "N2": inverso["S2"], "T": t_inverso,
                    "ic95": _mover(total, partes) if calculable else None},
        "supuesto": SUPUESTO_INVERSO,
    }


def falsacion(estimacion, lambdas, casi_duplicados, inverso):
    """Reglas de falsación del dictamen previo (§7) con los umbrales de [curacion.duplicados],
    y la de publicación del orden inverso (§2 y anexo A3)."""
    estratos = estimacion["estratos"]
    s1 = estratos["S1"]
    revisados = sum(e["n"] for e in estratos.values())
    nss = sum(e["no_se_sabe"] for e in estratos.values())
    prop_nss = nss / revisados if revisados else None
    cota_p1 = s1["cota_superior"]["p"] if s1["cota_superior"] else None
    descartar = ((cota_p1 is not None
                  and _supera(config.CURACION_DUPLICADOS_PRECISION_COTA_SUPERIOR_MIN, cota_p1))
                 or (lambdas["S1"] is not None
                     and _supera(lambdas["S1"], config.CURACION_DUPLICADOS_AZAR_ESTRICTA_MAX)))
    contradiccion = [
        h for h, e in estratos.items()
        if e["confirmables"] and lambdas[h] is not None
        and _supera(e["confirmables"]["p"], 1 - lambdas[h] + config.CURACION_DUPLICADOS_PRECISION_AZAR_MARGEN)]
    return {
        "descartar_estricta": descartar,
        "cota_superior_p1": cota_p1,
        "lambda_s1": lambdas["S1"],
        "prop_no_se_sabe": prop_nss,
        "solo_rango": prop_nss is not None and _supera(prop_nss, config.CURACION_DUPLICADOS_NO_SE_SABE_MAX_PROP),
        "casi_duplicados": casi_duplicados,
        "tasa_es_minimo": casi_duplicados >= config.CURACION_DUPLICADOS_CASI_DUPLICADOS_ALARMA,
        "contradiccion_revision_azar": contradiccion,
        "orden_inverso": orden_inverso(estimacion, inverso),
    }


def calcular(filas, etiquetas, resumen):
    """Estimación completa a partir de la muestra, las etiquetas y el resumen."""
    estratos = {}
    for h, clave in (("S1", "n1"), ("S2", "n2")):
        del_estrato = [etiquetas[f["ficha"]][0] for f in filas if f["estrato"] == h]
        estratos[h] = (resumen[clave], len(del_estrato), del_estrato.count(DUPLICADO),
                       del_estrato.count(NO_SE_SABE))
    casi = [etiquetas[f["ficha"]][0] for f in filas if f["estrato"] == CASI]
    salida = estimar_tasa(estratos, resumen["n_evaluables"])
    salida["casi_candidatos"] = {"n": len(casi), "duplicados": casi.count(DUPLICADO),
                                 "no_se_sabe": casi.count(NO_SE_SABE)}
    inverso = resumen["recuento_orden_inverso"]
    salida["falsacion"] = falsacion(salida, {"S1": resumen["lambda_s1"], "S2": resumen["lambda_s2"]},
                                    casi.count(DUPLICADO), {"S1": inverso["n1"], "S2": inverso["n2"]})
    return salida


def estimar(raiz=None):
    raiz = config.RAIZ_REPO if raiz is None else Path(raiz)
    carpeta = carpeta_revision()
    copia = raiz / COPIA_ETIQUETAS
    if not copia.is_file():
        raise DatosNoValidos(f"faltan las etiquetas: no está {COPIA_ETIQUETAS} (suborden «validar»)")
    datos = copia.read_bytes()
    if _en_head(raiz, COPIA_ETIQUETAS) != datos:
        raise DatosNoValidos(f"{COPIA_ETIQUETAS} no está commiteado en HEAD tal como está en disco")
    filas, resumen, s = cargar_muestra(carpeta)
    etiquetas = comprobar_etiquetas(leer_tsv(datos.decode("utf-8-sig")), [f["ficha"] for f in filas],
                                    resumen["muestra_sha256"])
    salida = calcular(filas, etiquetas, resumen)
    commit, sucio = sello.estado_git(raiz)
    salida["traza"] = {"muestra_sha256": resumen["muestra_sha256"], "ejecucion": s["ejecucion"],
                       "commit_muestra": s["commit"], "muestra_sucia": s["sucio"], "commit": commit,
                       "sucio": sucio, "trimestres": s["trimestres"], "entradas": s["entradas"]}
    salida["aviso"] = ("Tasa solo para los casos evaluables. Señal no es causalidad, y una tasa de "
                       "notificación no es una incidencia.")
    texto = json.dumps(salida, ensure_ascii=False, indent=2) + "\n"
    _escribir_privado(carpeta / f"estimacion_{s['ejecucion']}.json", texto)
    print(texto, end="")


# ── Entrada ───────────────────────────────────────────────────────────────────

def main(argv=None):
    parser = argparse.ArgumentParser(description="Revisión a mano y estimación de duplicados (1.7).")
    ordenes = parser.add_subparsers(dest="orden", required=True)
    ordenes.add_parser("fichas", help="genera fichas.html y etiquetas.tsv")
    p_validar = ordenes.add_parser("validar", help="valida las etiquetas y crea la copia versionable")
    p_validar.add_argument("--etiquetas", help="TSV exportado de las fichas (por defecto, el de la revisión)")
    ordenes.add_parser("estimar", help="estima la tasa con las etiquetas commiteadas")
    args = parser.parse_args(argv)
    try:
        carpeta_revision().mkdir(mode=0o700, parents=True, exist_ok=True)
        if args.orden == "validar":
            validar(args.etiquetas)
        elif args.orden == "estimar":
            estimar()
        else:
            # Lee las tablas grandes de plata: no a la vez que Spark.
            fd, ocupado = lanzador.coger_candado(config.LANZADOR_CANDADO)
            if fd is None:
                print(f"Candado ocupado: {ocupado}", file=sys.stderr)
                return SALIDA_OCUPADO
            try:
                generar_fichas()
            finally:
                os.close(fd)
    except (DatosNoValidos, lanzador.CandadoInseguro) as e:
        print(f"Error: {e}", file=sys.stderr)
        return SALIDA_DATOS
    except TopeSuperado as e:
        print(f"Error: {e}", file=sys.stderr)
        return SALIDA_TOPE
    except UnicodeDecodeError:
        print("Error: un fichero de entrada no está en UTF-8. Si son las etiquetas, vuelve a exportarlas desde "
              f"{FICHAS_HTML}.", file=sys.stderr)
        return SALIDA_DATOS
    except OSError as e:
        # Solo el nombre del fichero: la ruta completa lleva la carpeta personal.
        nombre = f" ({Path(e.filename).name})" if e.filename else ""
        print(f"Error: no se puede leer o escribir un fichero{nombre}: {e.strerror or type(e).__name__}",
              file=sys.stderr)
        return SALIDA_DATOS
    return 0


if __name__ == "__main__":
    sys.exit(main())
