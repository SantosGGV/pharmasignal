"""
comparar_tablas.py

Comprueba que una reconstrucción no cambia ninguna cifra (tarea 0.4), sin Spark.

    python scripts/comparar_tablas.py foto --etiqueta antes-0.4 [--capas bronce plata oro]
    python scripts/comparar_tablas.py comparar <foto_antes.json> <foto_despues.json> [--columnas-nuevas]
    python scripts/comparar_tablas.py cruzar data/oro/<tabla> --antes V --despues W [--claves c1 c2]
        [--columnas-nuevas]
    python scripts/comparar_tablas.py empates
    python scripts/comparar_tablas.py agregada data/oro/<tabla> --antes V --despues W --empates <fichero>
    python scripts/comparar_tablas.py senales --antes V --despues W
    python scripts/comparar_tablas.py acotar data/plata/<tabla> --antes V --despues W \
        --clave caseid --empates <fichero de empates>

«foto» recorre cada tabla Delta por lotes, con memoria acotada ([comparador]
filas_lote), y guarda por tabla: versión, filas, esquema, un hash de filas
independiente del orden (suma módulo 2^64 del hash de cada fila) y, por columna,
nulos y hash; las float llevan además suma, mínimo y máximo. También guarda la
suma sha256 de outputs/validacion_senales.csv. La foto va a
[rutas] comparaciones (ignorada por Git) y no lleva rutas absolutas.

«comparar» enfrenta dos fotos. Si una tabla solo difiere en columnas float y
sus estadísticas caen dentro de [comparador] rtol, se marca «revisar float»: Spark
puede sumar en otro orden y mover el último bit. Se confirma con «cruzar», que
lee las dos versiones Delta de la tabla (solo para tablas pequeñas, como las
de oro) y las compara fila a fila con esa tolerancia; con --claves, cruza por
esas columnas y cuenta cuántas filas cambian en cada una de las demás.

Columnas nuevas (1.4): sin opciones, una tabla que gana columnas «difiere: esquema».
Con --columnas-nuevas se comparan las columnas que ya estaban (nombre, tipo y orden
relativo) y se enumeran las nuevas; una columna perdida o que cambia de tipo sigue
siendo una diferencia. «comparar» solo puede cotejar las columnas comunes una a una
(el hash de filas de la foto incluye las nuevas), así que las marca «revisar columnas
nuevas»: que cada fila sigue igual lo confirma «cruzar --columnas-nuevas».

Empate conocido de la deduplicación (docs/criterio.md, se arregla en la 1.0):
cuando un caso tiene el mismo caseversion en dos trimestres, la fila que queda en
demo_curado es arbitraria y su trimestre puede cambiar entre ejecuciones.
«empates» saca esos casos de bronce y «acotar» compara dos versiones de una
tabla grande por lotes, por clave, y dice si todas las filas que cambian caen
dentro de los empates. Solo así se acepta una diferencia en esas tablas.

En las tablas de oro agregadas por trimestre, «agregada» aplica la regla de la
0.4: la diferencia solo se acepta si los totales de cada grupo (sumando todos
los trimestres) son iguales, si en cada fila la diferencia no supera los casos
empatados que pueden caer en su trimestre, y si las señales globales de
senales_prr_ror no cambian («senales»). Los empates que cruzan el corte de
España ([geografia] ultimo_trimestre_es) se listan caso a caso.

Coge el candado del lanzador: nunca corre a la vez que Spark.
Códigos de salida: 0 sin diferencias, 1 con diferencias, 2 de uso, 75 candado ocupado.
"""

import argparse
import hashlib
import json
import math
import os
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import config, lanzador, sello  # noqa: E402

VERSION_FOTO = 1
SALIDA_DIFERENCIAS = 1
# Hash de un nulo: un valor fijo, distinto del hash de cualquier valor real probable.
HASH_NULO = np.uint64(0x9E3779B97F4A7C15)
# Multiplicador para combinar los hashes de las columnas de una fila (impar).
MULT_FILA = np.uint64(1_000_003)
FICHEROS = ["validacion_senales.csv"]  # dentro de [rutas] outputs


# ── Hash por lotes ────────────────────────────────────────────────────────────

def _es_float(tipo):
    return pa.types.is_floating(tipo)


def _hash_columna(col, nombre="?"):
    """Hash uint64 de cada valor de una columna de Arrow; los nulos dan HASH_NULO.

    Se normaliza el tipo antes de hashear para que el resultado no dependa de
    cómo se corten los lotes (pandas convierte un int con nulos en float).
    """
    if isinstance(col, pa.ChunkedArray):
        col = col.combine_chunks()
    nulos = col.is_null().to_numpy(zero_copy_only=False)
    tipo = col.type
    if pa.types.is_nested(tipo):
        raise ValueError(f"columna «{nombre}»: el comparador no admite el tipo {tipo}")
    if pa.types.is_integer(tipo):
        valores = pc.fill_null(col.cast(pa.int64()), 0).to_numpy()
    elif _es_float(tipo):
        # + 0.0 iguala -0.0 y 0.0, que valen lo mismo.
        valores = pc.fill_null(col.cast(pa.float64()), 0.0).to_numpy() + 0.0
    elif pa.types.is_boolean(tipo):
        valores = pc.fill_null(col, False).to_numpy(zero_copy_only=False).astype(np.uint8)
    elif pa.types.is_temporal(tipo):
        # Fechas, horas, instantes y duraciones, por su entero físico (date32 y
        # time32 son de 32 bits y Arrow no los pasa directamente a int64).
        ancho = pa.int32() if tipo.bit_width == 32 else pa.int64()
        valores = pc.fill_null(col.cast(ancho), 0).to_numpy().astype(np.int64)
    else:
        # Texto, decimal y cualquier otro tipo plano, por su representación en texto.
        valores = pc.fill_null(col.cast(pa.string()), "").to_numpy(zero_copy_only=False)
    h = pd.util.hash_array(valores, categorize=False)
    h[nulos] = HASH_NULO
    return h, nulos


class Acumulador:
    """Estadísticas de una tabla que se van sumando lote a lote."""

    def __init__(self, esquema):
        self.columnas = sorted(esquema.names)
        self.floats = {c for c in self.columnas if _es_float(esquema.field(c).type)}
        self.filas = 0
        self.hash_filas = np.uint64(0)
        self.hash_filas_sin_float = np.uint64(0)
        self.cols = {c: {"nulos": 0, "hash": np.uint64(0)} for c in self.columnas}
        for c in self.floats:
            self.cols[c].update(suma=0.0, min=math.inf, max=-math.inf, nan=0)

    def lote(self, lote):
        n = lote.num_rows
        if n == 0:
            return
        self.filas += n
        fila = np.zeros(n, dtype=np.uint64)
        fila_sin_float = np.zeros(n, dtype=np.uint64)
        with np.errstate(over="ignore"):
            for c in self.columnas:
                col = lote.column(c)
                h, nulos = _hash_columna(col, c)
                est = self.cols[c]
                est["nulos"] += int(nulos.sum())
                est["hash"] = est["hash"] + h.sum(dtype=np.uint64)
                fila = fila * MULT_FILA ^ h
                if c in self.floats:
                    v = col.to_numpy(zero_copy_only=False).astype(np.float64)
                    v = v[~nulos]
                    es_nan = np.isnan(v)
                    est["nan"] += int(es_nan.sum())
                    v = v[~es_nan]
                    if v.size:
                        est["suma"] += float(v.sum())
                        est["min"] = min(est["min"], float(v.min()))
                        est["max"] = max(est["max"], float(v.max()))
                else:
                    fila_sin_float = fila_sin_float * MULT_FILA ^ h
            self.hash_filas = self.hash_filas + fila.sum(dtype=np.uint64)
            self.hash_filas_sin_float = self.hash_filas_sin_float + fila_sin_float.sum(dtype=np.uint64)

    def resultado(self):
        cols = {}
        for c, est in self.cols.items():
            d = {k: (format(int(v), "016x") if k == "hash" else v) for k, v in est.items()}
            for k in ("min", "max"):
                if k in d and math.isinf(d[k]):
                    d[k] = None
            cols[c] = d
        return {
            "filas": self.filas,
            "hash_filas": format(int(self.hash_filas), "016x"),
            "hash_filas_sin_float": format(int(self.hash_filas_sin_float), "016x"),
            "columnas": cols,
        }


def foto_tabla(ruta, filas_lote):
    """Foto de una tabla Delta, recorrida por lotes."""
    from deltalake import DeltaTable
    dt = DeltaTable(str(ruta))
    dataset = dt.to_pyarrow_dataset()
    esquema = dataset.schema
    acc = Acumulador(esquema)
    for lote in dataset.to_batches(batch_size=filas_lote):
        acc.lote(lote)
    try:
        s = sello.leer(ruta)
    except Exception as e:  # una tabla rara no para la foto, pero se avisa
        print(f"  aviso: no se ha podido leer el sello de {Path(ruta).name}: {type(e).__name__}")
        s = None
    return {
        "version": dt.version(),
        "esquema": [[f.name, str(f.type), f.nullable] for f in esquema],
        "sello": None if s is None else {"ejecucion": s["ejecucion"], "commit": s["commit"],
                                         "sucio": s["sucio"], "version_tabla": s["version_tabla"]},
        **acc.resultado(),
    }


def tablas_de(capas):
    """Rutas de las tablas Delta de las capas pedidas, en orden."""
    rutas = {"bronce": config.RUTAS_BRONCE, "plata": config.RUTAS_PLATA, "oro": config.RUTAS_ORO}
    tablas = []
    for capa in capas:
        carpeta = Path(rutas[capa])
        if carpeta.is_dir():
            tablas += sorted(p for p in carpeta.iterdir() if (p / "_delta_log").is_dir())
    return tablas


def _sha256(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for trozo in iter(lambda: f.read(1 << 20), b""):
            h.update(trozo)
    return h.hexdigest()


def hacer_foto(etiqueta, capas, filas_lote, salida_dir, sobrescribir=False, hoy=None):
    hoy = date.today() if hoy is None else hoy
    destino = Path(salida_dir) / f"{hoy.isoformat()}_{etiqueta}.json"
    if destino.exists() and not sobrescribir:
        raise FileExistsError(f"ya existe {destino.name}; usa otra etiqueta o --sobrescribir")
    foto = {"version": VERSION_FOTO, "etiqueta": etiqueta, "fecha": hoy.isoformat(),
            "capas": list(capas), "tablas": {}, "ficheros": {}}
    for ruta in tablas_de(capas):
        rel = sello.relativa(ruta)
        inicio = time.monotonic()
        foto["tablas"][rel] = foto_tabla(ruta, filas_lote)
        print(f"  {rel}: {foto['tablas'][rel]['filas']:,} filas, "
              f"{time.monotonic() - inicio:.0f} s", flush=True)
    for nombre in FICHEROS:
        ruta = Path(config.RUTAS_OUTPUTS) / nombre
        if ruta.is_file():
            foto["ficheros"][sello.relativa(ruta)] = _sha256(ruta)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(foto, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    return destino, foto


# ── Comparación de fotos ──────────────────────────────────────────────────────

def _cerca(a, b, rtol):
    if a is None or b is None:
        return a is b
    return math.isclose(a, b, rel_tol=rtol, abs_tol=0.0)


def _floats_cerca(a, d, columnas, rtol):
    """True si las columnas float de dos fotos tienen los mismos nulos y NaN y su suma,
    mínimo y máximo caen dentro de rtol."""
    return all(a["columnas"][c]["nulos"] == d["columnas"][c]["nulos"]
               and a["columnas"][c]["nan"] == d["columnas"][c]["nan"]
               and all(_cerca(a["columnas"][c][k], d["columnas"][c][k], rtol)
                       for k in ("suma", "min", "max"))
               for c in columnas)


def _cambios_de_esquema(antes, despues):
    """Entre dos esquemas [(nombre, tipo, …)]: (motivos de diferencia, columnas nuevas).

    Los motivos son las columnas perdidas, las comunes que cambian de tipo o de
    nulabilidad y el cambio de su orden relativo.
    """
    a = {c[0]: list(c[1:]) for c in antes}
    d = {c[0]: list(c[1:]) for c in despues}
    motivos = []
    perdidas = [n for n in a if n not in d]
    if perdidas:
        motivos.append("columnas perdidas: " + ", ".join(perdidas))
    cambian = [n for n in a if n in d and a[n] != d[n]]
    if cambian:
        motivos.append("columnas que cambian de tipo: " + ", ".join(cambian))
    if [n for n in a if n in d] != [n for n in d if n in a]:
        motivos.append("orden de las columnas comunes")
    return motivos, [n for n in d if n not in a]


def _comparar_comunes(a, d, nuevas, rtol):
    """Estado de una tabla con columnas nuevas, mirando las comunes una a una."""
    lista = ", ".join(nuevas)
    distintas = sorted(c for c in a["columnas"] if a["columnas"][c] != d["columnas"][c])
    floats = {c for c, est in a["columnas"].items() if "suma" in est}
    malas = [c for c in distintas if c not in floats or not _floats_cerca(a, d, [c], rtol)]
    if malas:
        return f"difiere: columnas {', '.join(malas)} (nuevas: {lista})"
    detalle = f"; float dentro de rtol: {', '.join(distintas)}" if distintas else ""
    return f"revisar columnas nuevas: {lista} (comunes iguales una a una{detalle})"


def comparar_fotos(antes, despues, rtol, columnas_nuevas=False):
    """Devuelve {tabla o fichero: estado} con estado «igual», «revisar …» o «difiere: …».

    Con «columnas_nuevas», una tabla que solo gana columnas no difiere por el
    esquema: se comparan las comunes y se enumeran las nuevas.
    """
    estados = {}
    for rel in sorted(set(antes["tablas"]) | set(despues["tablas"])):
        a, d = antes["tablas"].get(rel), despues["tablas"].get(rel)
        if a is None or d is None:
            estados[rel] = "difiere: solo está " + ("después" if a is None else "antes")
            continue
        motivos, nuevas = [], []
        if a["filas"] != d["filas"]:
            motivos.append(f"filas {a['filas']:,} → {d['filas']:,}")
        if a["esquema"] != d["esquema"]:
            if columnas_nuevas:
                de_esquema, nuevas = _cambios_de_esquema(a["esquema"], d["esquema"])
                motivos += de_esquema
            else:
                motivos.append("esquema")
        if motivos:
            estados[rel] = "difiere: " + ", ".join(motivos)
            continue
        if nuevas:
            estados[rel] = _comparar_comunes(a, d, nuevas, rtol)
            continue
        if a["hash_filas"] == d["hash_filas"]:
            estados[rel] = "igual"
            continue
        distintas = sorted(c for c in a["columnas"] if a["columnas"][c] != d["columnas"][c])
        floats = {c for c, est in a["columnas"].items() if "suma" in est}
        if (a["hash_filas_sin_float"] == d["hash_filas_sin_float"]
                and set(distintas) <= floats
                and _floats_cerca(a, d, distintas, rtol)):
            estados[rel] = "revisar float: " + ", ".join(distintas)
        else:
            estados[rel] = "difiere: columnas " + (", ".join(distintas) or "(orden de valores entre filas)")
    for rel in sorted(set(antes["ficheros"]) | set(despues["ficheros"])):
        igual = antes["ficheros"].get(rel) == despues["ficheros"].get(rel)
        estados[rel] = "igual" if igual else "difiere: contenido"
    return estados


# ── Cruce fila a fila de dos versiones ────────────────────────────────────────

def _cargar_pequena(ruta, version, max_filas):
    from deltalake import DeltaTable
    dt = DeltaTable(str(ruta), version=version)
    filas = dt.to_pyarrow_dataset().count_rows()
    if filas > max_filas:
        raise ValueError(f"{Path(ruta).name} v{version} tiene {filas:,} filas (máximo {max_filas:,} "
                         "para cargarla entera); para tablas grandes, usa «acotar»")
    return dt.to_pandas()


def _esquema_de_version(ruta, version):
    """Esquema de Arrow de una versión, como [(nombre, tipo, nullable)], igual que en la foto."""
    from deltalake import DeltaTable
    esquema = DeltaTable(str(ruta), version=version).to_pyarrow_dataset().schema
    return [(f.name, str(f.type), f.nullable) for f in esquema]


def nuevas_columnas(ruta, v_antes, v_despues):
    """Columnas de la versión «después» que no estaban en la versión «antes»."""
    a, d = (_esquema_de_version(ruta, v) for v in (v_antes, v_despues))
    return _cambios_de_esquema(a, d)[1]


def cruzar(ruta, v_antes, v_despues, rtol, max_filas, claves=None, columnas_nuevas=False):
    """Compara dos versiones de una tabla pequeña: claves (columnas no float) y floats con rtol.

    Con «claves», cruza por esas columnas y compara todas las demás.
    Con «columnas_nuevas», compara solo las columnas que ya estaban en «antes»
    (con su tipo y su orden); las perdidas son una diferencia. El tipo es el de
    Arrow, no el de pandas, que lee como float64 un entero con nulos.
    Devuelve una lista de diferencias en texto; vacía si son iguales.
    """
    a = _cargar_pequena(ruta, v_antes, max_filas)
    d = _cargar_pequena(ruta, v_despues, max_filas)
    if columnas_nuevas:
        motivos, _ = _cambios_de_esquema(_esquema_de_version(ruta, v_antes),
                                         _esquema_de_version(ruta, v_despues))
        if motivos:
            return motivos
        d = d[list(a.columns)]
    if claves:
        return _cruzar_por_claves(a, d, list(claves), rtol)
    if list(a.columns) != list(d.columns) or a.dtypes.tolist() != d.dtypes.tolist():
        return ["esquema distinto"]
    if len(a) != len(d):
        return [f"filas {len(a):,} → {len(d):,}"]
    floats = [c for c in a.columns if pd.api.types.is_float_dtype(a[c])]
    claves = [c for c in a.columns if c not in floats]
    orden = claves + floats
    a = a.sort_values(orden, kind="mergesort", na_position="first").reset_index(drop=True)
    d = d.sort_values(orden, kind="mergesort", na_position="first").reset_index(drop=True)
    diferencias = []
    if claves and not a[claves].equals(d[claves]):
        diferencias.append("columnas no float distintas: " + ", ".join(
            c for c in claves if not a[c].equals(d[c])))
    for c in floats:
        x, y = a[c].to_numpy(dtype=float), d[c].to_numpy(dtype=float)
        if not np.allclose(x, y, rtol=rtol, atol=0.0, equal_nan=True):
            malos = ~np.isclose(x, y, rtol=rtol, atol=0.0, equal_nan=True)
            diferencias.append(f"{c}: {int(malos.sum()):,} valores fuera de rtol={rtol}")
    return diferencias


def _cruzar_por_claves(a, d, claves, rtol):
    """Cruza dos versiones por unas claves y cuenta, columna a columna, las filas que cambian."""
    if list(a.columns) != list(d.columns):
        return ["esquema distinto"]
    faltan = [c for c in claves if c not in a.columns]
    if faltan:
        raise ValueError(f"claves que no están en la tabla: {', '.join(faltan)}")
    for nombre, df in (("antes", a), ("después", d)):
        if df.duplicated(claves).any():
            raise ValueError(f"las claves no identifican una sola fila ({nombre})")
    m = a.merge(d, on=claves, how="outer", suffixes=("_a", "_d"), indicator=True)
    diferencias = []
    for lado, texto in (("left_only", "solo antes"), ("right_only", "solo después")):
        n = int((m["_merge"] == lado).sum())
        if n:
            diferencias.append(f"{n:,} filas {texto}")
    ambos = m[m["_merge"] == "both"]
    for c in (c for c in a.columns if c not in claves):
        x, y = ambos[f"{c}_a"], ambos[f"{c}_d"]
        if pd.api.types.is_float_dtype(x):
            distintos = ~np.isclose(x.to_numpy(float), y.to_numpy(float), rtol=rtol, atol=0.0,
                                    equal_nan=True)
        else:
            distintos = ~((x == y) | (x.isna() & y.isna())).to_numpy(bool)
        n = int(distintos.sum())
        if n:
            texto = f"{c}: {n:,} filas cambian"
            if pd.api.types.is_numeric_dtype(x) and not pd.api.types.is_bool_dtype(x):
                total = float((y[distintos] - x[distintos]).abs().sum())
                texto += f" (suma de diferencias absolutas {total:,.6g})"
            diferencias.append(texto)
    return diferencias


# ── Empate de la deduplicación ────────────────────────────────────────────────

def empates(ruta_demo_bronce, ultimo_trimestre_es=None):
    """Casos de bronce con más de una fila en su caseversion máxima.

    Son los que curar_demo.py deduplica de forma arbitraria (fallo conocido).
    Devuelve sus caseid y primaryid y, por caso, los trimestres entre los que
    puede moverse y sus países (reporter_country); además, cuántos casos pueden
    caer en cada trimestre, los que son de España y los que cruzan el corte.
    """
    from deltalake import DeltaTable
    ultimo = config.GEOGRAFIA_ULTIMO_TRIMESTRE_ES if ultimo_trimestre_es is None else ultimo_trimestre_es
    t = DeltaTable(str(ruta_demo_bronce)).to_pyarrow_dataset().to_table(
        columns=["caseid", "caseversion", "primaryid", "trimestre", "reporter_country"])
    t = t.append_column("cv", pc.cast(t["caseversion"], pa.int64()))
    maximo = t.group_by("caseid").aggregate([("cv", "max")]).rename_columns(["caseid", "cv"])
    en_maximo = t.join(maximo, keys=["caseid", "cv"], join_type="inner")
    cuenta = en_maximo.group_by("caseid").aggregate([("cv", "count")])
    con_empate = pc.filter(cuenta, pc.greater(cuenta["cv_count"], 1))["caseid"]
    filas = pc.filter(en_maximo, pc.is_in(en_maximo["caseid"], value_set=con_empate)).to_pylist()
    casos = {}
    for f in filas:
        c = casos.setdefault(f["caseid"], {"caseid": f["caseid"], "primaryid": set(),
                                           "trimestres": set(), "paises": set()})
        c["primaryid"].add(f["primaryid"])
        c["trimestres"].add(f["trimestre"])
        c["paises"].add(f["reporter_country"] or "")
    lista, por_trimestre = [], {}
    for caseid in sorted(casos):
        c = casos[caseid]
        trimestres = sorted(c["trimestres"])
        lista.append({"caseid": caseid, "primaryid": sorted(c["primaryid"]),
                      "trimestres": trimestres, "paises": sorted(c["paises"]),
                      "cruza_corte_es": trimestres[0] <= ultimo < trimestres[-1]})
        for tr in trimestres:
            por_trimestre[tr] = por_trimestre.get(tr, 0) + 1
    return {
        "caseid": [c["caseid"] for c in lista],
        "primaryid": sorted({p for c in lista for p in c["primaryid"]}),
        "casos": lista,
        "por_trimestre": dict(sorted(por_trimestre.items())),
        "espana": [c["caseid"] for c in lista if "ES" in c["paises"]],
        "cruzan_corte_es": [c["caseid"] for c in lista if c["cruza_corte_es"]],
    }


# ── Regla de las tablas agregadas por trimestre ───────────────────────────────

COLUMNA_TRIMESTRE = "trimestre"


def comprobar_agregada(a, d, por_trimestre):
    """Aplica la regla de la 0.4 a dos versiones de una tabla agregada por trimestre.

    - Claves: las columnas de texto (con «trimestre»). Recuentos: las enteras.
      Las float (porcentajes) se derivan de los recuentos y no se comprueban.
    - Una fila que solo está en una versión cuenta con recuentos 0 en la otra.
    - Mismos totales: por cada grupo de claves sin el trimestre, la suma de los
      recuentos de todos los trimestres es igual. Las columnas total_* son
      denominadores repetidos en cada fila y no se suman.
    - En cada fila, la diferencia de cada recuento no supera los casos
      empatados que pueden caer en su trimestre.
    Devuelve una lista de incumplimientos en texto; vacía si se cumple.
    """
    if list(a.columns) != list(d.columns):
        return ["esquema distinto"]
    if COLUMNA_TRIMESTRE not in a.columns:
        raise ValueError("la tabla no tiene columna «trimestre»")
    claves = [c for c in a.columns if pd.api.types.is_string_dtype(a[c]) or a[c].dtype == object]
    recuentos = [c for c in a.columns if pd.api.types.is_integer_dtype(a[c])]
    m = a[claves + recuentos].merge(d[claves + recuentos], on=claves, how="outer",
                                    suffixes=("_a", "_d"))
    for c in recuentos:
        m[f"{c}_a"] = m[f"{c}_a"].fillna(0)
        m[f"{c}_d"] = m[f"{c}_d"].fillna(0)
    fallos = []
    margen = m[COLUMNA_TRIMESTRE].map(por_trimestre).fillna(0)
    for c in recuentos:
        diferencia = (m[f"{c}_d"] - m[f"{c}_a"]).abs()
        excesos = m[diferencia > margen]
        if len(excesos):
            fila = excesos.iloc[0]
            fallos.append(f"{c}: {len(excesos):,} filas superan los empates de su trimestre "
                          f"(p. ej. {fila[COLUMNA_TRIMESTRE]}: diferencia "
                          f"{int(abs(fila[f'{c}_d'] - fila[f'{c}_a']))}, "
                          f"empates {int(por_trimestre.get(fila[COLUMNA_TRIMESTRE], 0))})")
        if c.startswith("total_"):
            continue
        grupo = [k for k in claves if k != COLUMNA_TRIMESTRE]
        if grupo:
            sumas = m.groupby(grupo, dropna=False)[[f"{c}_a", f"{c}_d"]].sum()
        else:
            sumas = m[[f"{c}_a", f"{c}_d"]].sum().to_frame().T
        distintos = int((sumas[f"{c}_a"] != sumas[f"{c}_d"]).sum())
        if distintos:
            fallos.append(f"{c}: {distintos:,} grupos con un total distinto (sumando los trimestres)")
    return fallos


def cifras_senales(ruta, version):
    """Combinaciones, señales según criterio PRR y señales confirmadas de senales_prr_ror."""
    from deltalake import DeltaTable
    t = DeltaTable(str(ruta), version=version).to_pyarrow_dataset().to_table(
        columns=["es_senal", "ror_significativo"])
    senal = pc.fill_null(t["es_senal"], False)
    ror = pc.fill_null(t["ror_significativo"], False)
    return {"combinaciones": t.num_rows,
            "senales_prr": int(pc.sum(senal).as_py() or 0),
            "confirmadas": int(pc.sum(pc.and_(senal, ror)).as_py() or 0)}


def _hash_filas(lote, columnas):
    """Hash de cada fila de un lote, combinando sus columnas en orden de nombre."""
    fila = np.zeros(lote.num_rows, dtype=np.uint64)
    with np.errstate(over="ignore"):
        for c in columnas:
            fila = fila * MULT_FILA ^ _hash_columna(lote.column(c), c)[0]
    return fila


def acotar(ruta, v_antes, v_despues, clave, filas_lote):
    """Claves cuyas filas cambian entre dos versiones de una tabla, recorrida por lotes.

    Por cada versión suma, por clave, el hash de sus filas (memoria: dos enteros
    de 64 bits por fila, sin cargar la tabla). Devuelve los valores de la clave
    cuyas sumas difieren (filas cambiadas, de más o de menos).
    """
    from deltalake import DeltaTable

    def recorrer(version):
        dataset = DeltaTable(str(ruta), version=version).to_pyarrow_dataset()
        columnas = sorted(dataset.schema.names)
        if clave not in columnas:
            raise ValueError(f"la clave «{clave}» no está en {Path(ruta).name}")
        claves, filas = [], []
        for lote in dataset.to_batches(batch_size=filas_lote):
            claves.append(_hash_columna(lote.column(clave), clave)[0])
            filas.append(_hash_filas(lote, columnas))
        return dataset, columnas, np.concatenate(claves), np.concatenate(filas)

    ds_a, col_a, k_a, h_a = recorrer(v_antes)
    ds_d, col_d, k_d, h_d = recorrer(v_despues)
    if col_a != col_d:
        raise ValueError("las dos versiones no tienen las mismas columnas")
    suma_a = pd.Series(h_a).groupby(k_a).sum()
    suma_d = pd.Series(h_d).groupby(k_d).sum()
    juntas = pd.concat([suma_a.rename("a"), suma_d.rename("d")], axis=1)
    distintas = juntas.index[~(juntas["a"] == juntas["d"])].to_numpy(dtype=np.uint64)
    del h_a, h_d, suma_a, suma_d, juntas
    valores = set()
    for dataset, k in ((ds_a, k_a), (ds_d, k_d)):
        if not len(distintas):
            break
        marcadas = np.isin(k, distintas)
        inicio = 0
        for lote in dataset.to_batches(batch_size=filas_lote, columns=[clave]):
            fin = inicio + lote.num_rows
            if marcadas[inicio:fin].any():
                col = lote.column(clave).to_pylist()
                valores.update(str(col[i]) for i in np.flatnonzero(marcadas[inicio:fin]))
            inicio = fin
    return sorted(valores)


# ── Orden ─────────────────────────────────────────────────────────────────────

def main(argv=None, candado=None):
    parser = argparse.ArgumentParser(prog="python scripts/comparar_tablas.py",
                                     description="Fotos y comparación de tablas Delta, sin Spark.")
    sub = parser.add_subparsers(dest="orden", required=True)
    p_foto = sub.add_parser("foto", help="hace la foto de las tablas actuales")
    p_foto.add_argument("--etiqueta", required=True)
    p_foto.add_argument("--capas", nargs="+", choices=["bronce", "plata", "oro"],
                        default=["bronce", "plata", "oro"])
    p_foto.add_argument("--sobrescribir", action="store_true")
    p_comp = sub.add_parser("comparar", help="compara dos fotos")
    p_comp.add_argument("antes")
    p_comp.add_argument("despues")
    p_comp.add_argument("--columnas-nuevas", action="store_true",
                        help="compara las columnas comunes y enumera las nuevas")
    p_cruz = sub.add_parser("cruzar", help="compara fila a fila dos versiones de una tabla pequeña")
    p_cruz.add_argument("tabla", help="ruta relativa a la base, p. ej. data/oro/senales_prr_ror")
    p_cruz.add_argument("--antes", type=int, required=True)
    p_cruz.add_argument("--despues", type=int, required=True)
    p_cruz.add_argument("--claves", nargs="+", help="cruza por estas columnas y compara las demás")
    p_cruz.add_argument("--columnas-nuevas", action="store_true",
                        help="compara las columnas que ya estaban y enumera las nuevas")
    sub.add_parser("empates", help="saca de bronce los casos con empate en la deduplicación")
    p_acot = sub.add_parser("acotar", help="claves cuyas filas cambian entre dos versiones (tablas grandes)")
    p_acot.add_argument("tabla", help="ruta relativa a la base, p. ej. data/plata/demo_curado")
    p_acot.add_argument("--antes", type=int, required=True)
    p_acot.add_argument("--despues", type=int, required=True)
    p_acot.add_argument("--clave", required=True, help="caseid o primaryid")
    p_acot.add_argument("--empates", help="fichero de «empates»: falla si una clave cae fuera")
    p_agre = sub.add_parser("agregada", help="regla de la 0.4 para una tabla de oro agregada por trimestre")
    p_agre.add_argument("tabla", help="ruta relativa a la base, p. ej. data/oro/expl_farmaco_trimestre")
    p_agre.add_argument("--antes", type=int, required=True)
    p_agre.add_argument("--despues", type=int, required=True)
    p_agre.add_argument("--empates", required=True, help="fichero de «empates»")
    p_sen = sub.add_parser("senales", help="señales globales de senales_prr_ror en dos versiones")
    p_sen.add_argument("--antes", type=int, required=True)
    p_sen.add_argument("--despues", type=int, required=True)
    args = parser.parse_args(argv)

    if args.orden == "comparar":
        antes = json.loads(Path(args.antes).read_text(encoding="utf-8"))
        despues = json.loads(Path(args.despues).read_text(encoding="utf-8"))
        estados = comparar_fotos(antes, despues, config.COMPARADOR_RTOL, args.columnas_nuevas)
        for rel, estado in estados.items():
            print(f"igual  {rel}" if estado == "igual" else f"{estado}  ← {rel}")
        iguales = sum(e == "igual" for e in estados.values())
        revisar = sum(e.startswith("revisar") for e in estados.values())
        difieren = len(estados) - iguales - revisar
        print(f"\n{iguales} iguales, {revisar} a revisar con «cruzar», {difieren} distintas "
              f"(de {len(estados)}).")
        return 0 if difieren == 0 and revisar == 0 else SALIDA_DIFERENCIAS

    candado = config.LANZADOR_CANDADO if candado is None else candado
    try:
        fd, quien = lanzador.coger_candado(candado)
    except lanzador.CandadoInseguro as e:
        print(f"Error: candado inseguro: {e}", file=sys.stderr)
        return lanzador.SALIDA_USO
    if fd is None:
        print(f"El lanzador está en marcha ({quien}): el comparador espera a que termine.",
              file=sys.stderr)
        return lanzador.SALIDA_OCUPADO
    try:
        lanzador.anotar_candado(fd, f"pid={os.getpid()} comparar_tablas")
        if args.orden == "foto":
            try:
                destino, foto = hacer_foto(args.etiqueta, args.capas, config.COMPARADOR_FILAS_LOTE,
                                           config.RUTAS_COMPARACIONES, args.sobrescribir)
            except FileExistsError as e:
                print(f"Error: {e}", file=sys.stderr)
                return lanzador.SALIDA_USO
            print(f"\nFoto de {len(foto['tablas'])} tablas y {len(foto['ficheros'])} ficheros: "
                  f"{sello.relativa(destino)}")
            return 0
        if args.orden == "empates":
            casos = empates(Path(config.RUTAS_BRONCE) / "demo")
            destino = Path(config.RUTAS_COMPARACIONES) / f"{date.today().isoformat()}_empates.json"
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(json.dumps(casos, indent=1), encoding="utf-8")
            print(f"{len(casos['caseid']):,} casos con empate ({len(casos['primaryid']):,} primaryid): "
                  f"{sello.relativa(destino)}")
            print(f"De España: {len(casos['espana'])}. Cruzan el corte de España "
                  f"({config.GEOGRAFIA_ULTIMO_TRIMESTRE_ES}): {len(casos['cruzan_corte_es'])}.")
            for c in casos["casos"]:
                if c["cruza_corte_es"] or "ES" in c["paises"]:
                    print(f"  caso {c['caseid']}: trimestres {', '.join(c['trimestres'])}, "
                          f"países {', '.join(c['paises'])}")
            return 0
        if args.orden == "senales":
            ruta = Path(config.RUTAS_ORO) / "senales_prr_ror"
            antes = cifras_senales(ruta, args.antes)
            despues = cifras_senales(ruta, args.despues)
            for k in antes:
                print(f"{k}: {antes[k]:,} → {despues[k]:,}")
            return 0 if antes == despues else SALIDA_DIFERENCIAS
        if args.orden == "agregada":
            ruta = Path(config.BASE) / args.tabla
            por_trimestre = json.loads(Path(args.empates).read_text(encoding="utf-8"))["por_trimestre"]
            try:
                a = _cargar_pequena(ruta, args.antes, config.COMPARADOR_CRUZAR_MAX_FILAS)
                d = _cargar_pequena(ruta, args.despues, config.COMPARADOR_CRUZAR_MAX_FILAS)
                fallos = comprobar_agregada(a, d, por_trimestre)
            except ValueError as e:
                print(f"Error: {e}", file=sys.stderr)
                return lanzador.SALIDA_USO
            for f in fallos:
                print(f"no cumple: {f}")
            print("cumple la regla de los empates" if not fallos else f"{len(fallos)} incumplimientos")
            return 0 if not fallos else SALIDA_DIFERENCIAS
        ruta = Path(config.BASE) / args.tabla
        try:
            if args.orden == "acotar":
                cambian = acotar(ruta, args.antes, args.despues, args.clave,
                                 config.COMPARADOR_FILAS_LOTE)
                print(f"{len(cambian):,} valores de {args.clave} con filas distintas")
                if args.empates and cambian:
                    permitidos = set(json.loads(Path(args.empates).read_text(encoding="utf-8"))[args.clave])
                    fuera = [c for c in cambian if c not in permitidos]
                    print(f"{len(cambian) - len(fuera):,} dentro de los empates, {len(fuera):,} fuera"
                          + (f" (por ejemplo: {', '.join(fuera[:5])})" if fuera else ""))
                    return SALIDA_DIFERENCIAS if fuera else 0
                return SALIDA_DIFERENCIAS if cambian else 0
            diferencias = cruzar(ruta, args.antes, args.despues, config.COMPARADOR_RTOL,
                                 config.COMPARADOR_CRUZAR_MAX_FILAS, args.claves, args.columnas_nuevas)
            if args.columnas_nuevas:
                nuevas = nuevas_columnas(ruta, args.antes, args.despues)
                print(f"columnas nuevas: {', '.join(nuevas) or 'ninguna'}")
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr)
            return lanzador.SALIDA_USO
        for d in diferencias:
            print(f"difiere: {d}")
        print("igual (dentro de rtol)" if not diferencias else f"{len(diferencias)} diferencias")
        return 0 if not diferencias else SALIDA_DIFERENCIAS
    finally:
        os.close(fd)


if __name__ == "__main__":
    sys.exit(main())
