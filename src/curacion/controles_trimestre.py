"""
controles_trimestre.py

Controles de calidad por trimestre (0.6). Esta primera parte vigila raw: que
estén todas las carpetas de trimestre y todas las tablas, que la cabecera de
cada fichero sea la de la especificación de la FDA, cuántas filas trae cada
fichero según una definición de línea fijada de antemano y que las sumas
sha256 registradas coincidan en los dos sentidos.

Sin Spark y sin escribir nada. Los controles de raw solo usan la biblioteca
estándar; los de bronce y plata leen las tablas Delta por lotes con deltalake y
pyarrow, con la versión fijada al empezar. Las funciones reciben las rutas y los
parámetros como argumentos, para poder probarlas con datos sintéticos; los
umbrales reales llegan por config.toml (Parametros.de_config). El main y la
línea de órdenes están al final (main).

Estos controles miden si lo que entra cambia de forma, de integridad o de
codificación. No miden señales: una señal es una hipótesis de trabajo, no una
prueba de causalidad, y un cambio en el número de notificaciones no es un cambio
en la incidencia.

Definiciones fijadas en el dictamen previo de la 0.6 (docs/ciencia/):
- C2a. Una línea termina en «\\n», «\\r\\n» o un «\\r» suelto, como en el lector de
  líneas de Hadoop. Se lee en binario y la última línea sin terminador cuenta.
  Una línea en blanco es la que solo tiene bytes menores o iguales que 0x20, que
  Spark descarta. Filas esperadas = líneas físicas - líneas en blanco - 1.
- C2g. Los trimestres se comparan como la tupla (año, n), nunca como texto.
- C3. La cabecera se compara exacta, sin su terminador y sin quitar el BOM.
- C4. Integridad en los dos sentidos y sin huecos entre trimestres.
- C2b, C2c, C2d, C2e y C2f. La línea base de los controles relativos es la mediana
  de los k trimestres anteriores presentes; un código ausente vale 0; el nulo y
  el texto vacío son categorías propias; los valores van tal cual, sin recortar ni
  pasar a mayúsculas; y los bordes de cada regla son estrictos o inclusivos según
  se dice en cada función.
- C6. Las aceptaciones son exactas (control, tabla, columna, código, trimestre y
  sentido) y solo cubren fallos.

Añadidos en la 1.0 (casos eliminados; docs/ciencia/2026-12-11_1.0-dictamen-previo.md):
- deleted_fichero_por_trimestre (raw, fallo): un solo fichero de eliminados por trimestre.
- deleted_id_invalido (bronce/deleted, fallo): ids no numéricos o de más de 9 cifras.
- eliminado_reaparecido (bronce/deleted y DEMO, aviso): eliminados con DEMO posterior a su lista.
- age_sin_unidad (plata, aviso): edad informada con age_cod nulo.
- pa_cobertura_ps (plata, 1.1): proporción de filas PS de drug_curado (ya alineada con
  el DEMO deduplicado) con principio activo; fallo global por debajo de [rxnorm].cobertura_min
  y aviso por trimestre.
- pa_diccionario (1.1): integridad del diccionario de equivalencias (sumas de meta.json) y que
  sea el mismo que sella drug_curado.
"""

import argparse
import fnmatch
import hashlib
import json
import os
import re
import resource
import statistics
import sys
from collections import Counter
from datetime import date
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path, PurePosixPath

import pyarrow as pa
import pyarrow.compute as pc

# Raíz del repositorio en el sys.path para importar la configuración común.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src import config, lanzador, sello  # noqa: E402
from src.ingesta import eliminados as elim  # noqa: E402

# Límites técnicos de la lectura (no son umbrales de los controles): el tamaño de
# cada trozo y los bytes máximos que se leen buscando el fin de la primera línea.
TAM_TROZO = 8 * 1024 * 1024
TOPE_CABECERA = 65536
# Bytes máximos que se acumulan de una línea sin terminador. Si se pasa, el fichero
# da el fallo linea_excedida y se deja de contar líneas (el sha256 sigue).
TOPE_LINEA = 16 * 1024 * 1024

# Carpetas de raw: la que casa con el glob de la ingesta y la que es válida.
PATRON_CARPETA = "faers_ascii_*"
RE_CARPETA_TRIMESTRE = re.compile(r"^faers_ascii_(\d{4})q([1-4])$")
RE_SUMA = re.compile(r"^([0-9a-fA-F]{64})  (.+)$")

SENTIDOS = ("sube", "cae", "ninguno")
SEVERIDADES = ("fallo", "aviso")
ESTADOS = ("abierto", "aceptado")

# Bytes que no cuentan como contenido de una línea (menores o iguales que 0x20).
_ESPACIOS = bytes(range(0x21))
# Línea en blanco dentro de un trozo que empieza en un inicio de línea: solo bytes
# <= 0x20 y distintos de los terminadores, y después su terminador. Un «\r» seguido
# de «\n» es un único terminador, no el inicio de una línea nueva.
_RE_EN_BLANCO = re.compile(
    rb"(?:\A|(?<=\n)|(?<=\r)(?!\n))[\x00-\x09\x0b\x0c\x0e-\x20]*(?:\r\n|\r|\n)")


@dataclass
class Hallazgo:
    """Un resultado de un control que no pasa (o que pasa con aviso).

    valor es lo observado y referencia lo esperado o la línea base; umbral es el
    límite que se ha cruzado, si el control tiene uno.
    """
    control: str
    severidad: str
    tabla: str = ""
    columna: str = ""
    codigo: str = ""
    trimestre: str = ""
    sentido: str = "ninguno"
    valor: object = None
    referencia: object = None
    umbral: object = None
    estado: str = "abierto"
    # Solo en los hallazgos aceptados (C6): la clase A-D y su ADR o criterio.md.
    clase: str = ""
    referencia_aceptacion: str = ""

    def __post_init__(self):
        if self.severidad not in SEVERIDADES:
            raise ValueError(f"severidad no válida: {self.severidad!r}")
        if self.sentido not in SENTIDOS:
            raise ValueError(f"sentido no válido: {self.sentido!r}")
        if self.estado not in ESTADOS:
            raise ValueError(f"estado no válido: {self.estado!r}")

    @property
    def clave_trimestre(self):
        """Tupla (año, n) del trimestre del hallazgo; (0, 0) si no tiene."""
        return clave_trimestre(self.trimestre) if self.trimestre else (0, 0)

    def a_dict(self):
        return asdict(self)


def clave_trimestre(trimestre):
    """De «2025q3» a (2025, 3). Los trimestres se ordenan y comparan así, no como texto."""
    m = re.fullmatch(r"(\d{4})q([1-4])", trimestre)
    if not m:
        raise ValueError(f"trimestre no válido: {trimestre!r}")
    return int(m.group(1)), int(m.group(2))


def _texto_trimestre(clave):
    return f"{clave[0]}q{clave[1]}"


def _ordinal(clave):
    return clave[0] * 4 + clave[1] - 1


def _trimestre_de_ruta(ruta_relativa):
    """Trimestre de una ruta relativa a raw (faers_ascii_2025q4/...), o «» si no lo tiene."""
    m = RE_CARPETA_TRIMESTRE.match(PurePosixPath(ruta_relativa).parts[0])
    return f"{m.group(1)}q{m.group(2)}" if m else ""


def _visible(texto):
    """Texto con los caracteres de control y no ASCII escapados (un BOM se ve como \\ufeff)."""
    return texto.encode("unicode_escape").decode("ascii")


# --- Carpetas de raw (C4) -----------------------------------------------------

def listar_trimestres(raiz):
    """Recorre las carpetas de raw (no un glob) y las clasifica.

    Devuelve (trimestres, hallazgos). trimestres es la lista ordenada por (año, n)
    de (trimestre, ruta). Una carpeta que casa con faers_ascii_* pero no con
    faers_ascii_<aaaa>q<1-4> es un fallo, porque la ingesta la leería; cualquier
    otra carpeta es un aviso. Un hueco entre el primer y el último trimestre es un
    fallo. Los ficheros sueltos de la raíz de raw se ignoran.
    """
    trimestres, hallazgos = [], []
    with os.scandir(raiz) as it:
        entradas = sorted((e for e in it if e.is_dir()), key=lambda e: e.name)
    for e in entradas:
        m = RE_CARPETA_TRIMESTRE.match(e.name)
        if m:
            trimestres.append((f"{m.group(1)}q{m.group(2)}", e.path))
        elif fnmatch.fnmatchcase(e.name, PATRON_CARPETA):
            hallazgos.append(Hallazgo("carpeta_mal_formada", "fallo", codigo=e.name,
                                      referencia="faers_ascii_<aaaa>q<1-4>"))
        else:
            hallazgos.append(Hallazgo("carpeta_desconocida", "aviso", codigo=e.name))
    trimestres.sort(key=lambda t: clave_trimestre(t[0]))
    if trimestres:
        presentes = {_ordinal(clave_trimestre(t)) for t, _ in trimestres}
        primero = _ordinal(clave_trimestre(trimestres[0][0]))
        ultimo = _ordinal(clave_trimestre(trimestres[-1][0]))
        for o in range(primero, ultimo + 1):
            if o not in presentes:
                clave = (o // 4, o % 4 + 1)
                hallazgos.append(Hallazgo("trimestre_falta", "fallo", trimestre=_texto_trimestre(clave)))
    return trimestres, hallazgos


def localizar_ficheros(trimestres, tablas):
    """Busca en cada trimestre los ficheros de cada tabla, igual que la ingesta.

    Dentro de <trimestre>/ASCII/ (nombre exacto, con esa caja) busca {TABLA}*.txt.
    Con 0 ficheros da un fallo tabla_falta y con más de 1, tabla_repetida: así,
    «ascii/» o «demo25q4.txt» dan tabla_falta. Devuelve (ficheros, hallazgos);
    ficheros es una lista de (trimestre, tabla, ruta).
    """
    ficheros, hallazgos = [], []
    for trimestre, carpeta in trimestres:
        ascii_dir = os.path.join(carpeta, "ASCII")
        nombres = []
        if os.path.isdir(ascii_dir):
            with os.scandir(ascii_dir) as it:
                nombres = sorted(e.name for e in it if e.is_file())
        for tabla in tablas:
            patron = f"{tabla.upper()}*.txt"
            casan = [n for n in nombres if fnmatch.fnmatchcase(n, patron)]
            if not casan:
                hallazgos.append(Hallazgo("tabla_falta", "fallo", tabla=tabla, trimestre=trimestre,
                                          referencia=f"ASCII/{patron}"))
            elif len(casan) > 1:
                hallazgos.append(Hallazgo("tabla_repetida", "fallo", tabla=tabla, trimestre=trimestre,
                                          valor=casan, referencia=f"ASCII/{patron}"))
            for n in casan:
                ficheros.append((trimestre, tabla, os.path.join(ascii_dir, n)))
    return ficheros, hallazgos


def localizar_eliminados(trimestres):
    """Un fichero de eliminados por trimestre (1.0): deleted_fichero_por_trimestre.

    Busca en las carpetas Deleted o DELETED de cada trimestre (insensible a mayúsculas)
    los .txt. Con 0 o con más de 1 es un fallo, y uno solo con un nombre que no es de
    ninguno de los tres formatos conocidos también. Devuelve los hallazgos.
    """
    hallazgos = []
    esperado = "1 fichero con un formato de nombre conocido"
    for trimestre, carpeta in trimestres:
        ficheros = elim.ficheros_de_carpeta(carpeta)
        if len(ficheros) != 1:
            hallazgos.append(Hallazgo("deleted_fichero_por_trimestre", "fallo", trimestre=trimestre,
                                      codigo="falta" if not ficheros else "repetido", valor=len(ficheros),
                                      referencia=esperado))
        elif elim.formato_de(ficheros[0].name) is None:
            hallazgos.append(Hallazgo("deleted_fichero_por_trimestre", "fallo", trimestre=trimestre,
                                      codigo="formato_desconocido", valor=limpiar_texto(ficheros[0].name),
                                      referencia=esperado))
    return hallazgos


# --- Una pasada por fichero: sha256, líneas (C2a) y primera línea ---------------

def _contar_completas(trozo):
    """Cuenta (líneas, en blanco, «\\r» sueltos) de un trozo que empieza en un inicio de
    línea y termina en un terminador completo."""
    cr = trozo.count(b"\r")
    crlf = trozo.count(b"\r\n")
    sueltos = cr - crlf
    lineas = trozo.count(b"\n") + sueltos
    blancas = len(_RE_EN_BLANCO.findall(trozo))
    return lineas, blancas, sueltos


def _ultimo_terminador(datos):
    return max(datos.rfind(b"\n"), datos.rfind(b"\r"))


def escanear_fichero(ruta, tam_trozo=TAM_TROZO, tope_cabecera=TOPE_CABECERA, tope_linea=TOPE_LINEA):
    """Una sola pasada, por trozos: sha256, líneas según C2a y primera línea.

    Devuelve un diccionario con sha256, lineas_fisicas, lineas_blanco, cr_sueltos,
    filas_esperadas (físicas - en blanco - 1, y nunca menos de 0), la cabecera
    (bytes, sin su terminador y sin quitar el BOM) y cabecera_excedida, que es True
    si no apareció un terminador en los primeros tope_cabecera bytes.

    Si una línea acumula más de tope_linea bytes sin terminador, linea_excedida es
    True, se deja de contar líneas (los contadores y filas_esperadas quedan en None)
    y la pasada sigue solo para el sha256.

    Un «\\r\\n» partido entre dos trozos se cuenta como un solo terminador, porque
    un «\\r» al final de un trozo se guarda para decidirlo con el siguiente.
    """
    sha = hashlib.sha256()
    fisicas = blancas = sueltos = 0
    resto = b""
    buf_cab = b""
    cab_lista = False
    cabecera, excedida = b"", False
    linea_excedida = False
    with open(ruta, "rb") as f:
        while True:
            trozo = f.read(tam_trozo)
            if not trozo:
                break
            sha.update(trozo)
            if not cab_lista:
                buf_cab += trozo
                pos = min((p for p in (buf_cab.find(b"\n"), buf_cab.find(b"\r")) if p >= 0), default=-1)
                if pos >= 0 and pos <= tope_cabecera:
                    cabecera, cab_lista = buf_cab[:pos], True
                elif len(buf_cab) > tope_cabecera:
                    cabecera, excedida, cab_lista = buf_cab[:tope_cabecera], True, True
                if cab_lista:
                    buf_cab = b""
            if linea_excedida:
                continue
            datos = resto + trozo
            fin = len(datos) - 1 if datos.endswith(b"\r") else len(datos)
            idx = _ultimo_terminador(datos[:fin])
            if idx < 0:
                resto = datos
                if len(resto) > tope_linea:
                    linea_excedida, resto = True, b""
                continue
            completas, resto = datos[:idx + 1], datos[idx + 1:]
            if len(resto) > tope_linea:
                linea_excedida, resto = True, b""
            l, b, s = _contar_completas(completas)
            fisicas, blancas, sueltos = fisicas + l, blancas + b, sueltos + s
    if not cab_lista:
        # Fichero de una sola línea (o vacío), sin terminador en todo su contenido.
        if len(buf_cab) > tope_cabecera:
            cabecera, excedida = buf_cab[:tope_cabecera], True
        else:
            cabecera = buf_cab
    if linea_excedida:
        return {
            "sha256": sha.hexdigest(), "lineas_fisicas": None, "lineas_blanco": None,
            "cr_sueltos": None, "filas_esperadas": None, "cabecera": cabecera,
            "cabecera_excedida": excedida, "linea_excedida": True,
        }
    if resto:
        idx = _ultimo_terminador(resto)
        if idx >= 0:
            l, b, s = _contar_completas(resto[:idx + 1])
            fisicas, blancas, sueltos = fisicas + l, blancas + b, sueltos + s
        ultima = resto[idx + 1:]
        if ultima:
            fisicas += 1
            if not ultima.strip(_ESPACIOS):
                blancas += 1
    return {
        "sha256": sha.hexdigest(),
        "lineas_fisicas": fisicas,
        "lineas_blanco": blancas,
        "cr_sueltos": sueltos,
        "filas_esperadas": max(fisicas - blancas - 1, 0),
        "cabecera": cabecera,
        "cabecera_excedida": excedida,
        "linea_excedida": False,
    }


def sha256_fichero(ruta, tam_trozo=TAM_TROZO):
    """sha256 de un fichero leído por trozos."""
    sha = hashlib.sha256()
    with open(ruta, "rb") as f:
        while True:
            trozo = f.read(tam_trozo)
            if not trozo:
                break
            sha.update(trozo)
    return sha.hexdigest()


# --- Cabecera (C3) ----------------------------------------------------------------

def controlar_cabecera(tabla, trimestre, cabecera, excedida, esperada):
    """Compara la primera línea con la esperada, exacta: un BOM, una mayúscula, un
    espacio o un «$» final son diferencia. Devuelve una lista con 0 o 1 hallazgos."""
    esperada_b = esperada.encode("utf-8")
    if not excedida and cabecera == esperada_b:
        return []
    if excedida:
        valor = f"sin terminador en los primeros {len(cabecera)} bytes"
    else:
        valor = _visible(cabecera.decode("utf-8", "backslashreplace"))
    return [Hallazgo("cabecera", "fallo", tabla=tabla, trimestre=trimestre,
                     valor=valor, referencia=esperada)]


# --- Sumas (C4 y R10) -------------------------------------------------------------

def leer_sumas(ruta_sumas):
    """Lee el fichero de sumas: «<64 hexadecimales>  <ruta relativa a raw>» por línea.

    Una línea mal formada es un fallo suma_mal_formada: otro formato, una ruta
    absoluta o con «..», o una línea vacía. Una ruta repetida es suma_repetida.
    Devuelve (entradas, hallazgos); entradas es un diccionario ruta -> sha256 en
    minúsculas.
    """
    entradas, hallazgos = {}, []
    with open(ruta_sumas, "r", encoding="utf-8", errors="replace", newline="") as f:
        texto = f.read()
    for n, linea in enumerate(texto.splitlines(), start=1):
        m = RE_SUMA.match(linea)
        ruta = m.group(2) if m else ""
        partes = PurePosixPath(ruta).parts
        if (not m or ruta.startswith("/") or ".." in partes or "\\" in ruta
                or ruta != ruta.strip() or ruta in (".", "")):
            hallazgos.append(Hallazgo("suma_mal_formada", "fallo", codigo=f"línea {n}",
                                      valor=_visible(linea[:120])))
            continue
        if ruta in entradas:
            hallazgos.append(Hallazgo("suma_repetida", "fallo", codigo=ruta,
                                      trimestre=_trimestre_de_ruta(ruta)))
            continue
        entradas[ruta] = m.group(1).lower()
    return entradas, hallazgos


def _ficheros_txt(raiz):
    """Rutas relativas (con «/») de todos los .txt bajo raw: ASCII, Deleted y DELETED."""
    rutas = []
    for dirpath, _, nombres in os.walk(raiz):
        for n in nombres:
            if n.lower().endswith(".txt"):
                rel = os.path.relpath(os.path.join(dirpath, n), raiz)
                rutas.append(rel.replace(os.sep, "/"))
    return sorted(rutas)


def verificar_sumas(raiz, ruta_sumas, shas_conocidos=None, tam_trozo=TAM_TROZO):
    """Integridad de raw en los dos sentidos.

    - suma_sin_fichero: una entrada de la lista sin su fichero (PDF incluidos).
    - suma_distinta: el fichero existe y su sha256 no coincide.
    - fichero_sin_suma: un .txt de raw (ASCII, Deleted o DELETED) sin entrada.
    shas_conocidos son los sha256 ya calculados en la pasada por fichero (ruta
    relativa -> sha256), para no leer dos veces los .txt de ASCII. Devuelve
    (hallazgos, resumen); resumen cuenta las entradas y las comprobadas.
    """
    shas_conocidos = shas_conocidos or {}
    entradas, hallazgos = leer_sumas(ruta_sumas)
    comprobadas = 0
    for rel, esperada in sorted(entradas.items()):
        ruta = os.path.join(raiz, *PurePosixPath(rel).parts)
        trimestre = _trimestre_de_ruta(rel)
        if not os.path.isfile(ruta):
            hallazgos.append(Hallazgo("suma_sin_fichero", "fallo", codigo=rel, trimestre=trimestre))
            continue
        real = shas_conocidos.get(rel) or sha256_fichero(ruta, tam_trozo)
        comprobadas += 1
        if real != esperada:
            hallazgos.append(Hallazgo("suma_distinta", "fallo", codigo=rel, trimestre=trimestre,
                                      valor=real, referencia=esperada))
    for rel in _ficheros_txt(raiz):
        if rel not in entradas:
            hallazgos.append(Hallazgo("fichero_sin_suma", "fallo", codigo=rel,
                                      trimestre=_trimestre_de_ruta(rel)))
    ficheros_txt = _ficheros_txt(raiz)
    lineas = len(entradas) + sum(h.control in ("suma_mal_formada", "suma_repetida") for h in hallazgos)
    return hallazgos, {"entradas": len(entradas), "comprobadas": comprobadas, "lineas": lineas,
                       "ficheros_txt": len(ficheros_txt)}


# --- Composición de los controles de raw ------------------------------------------

def controlar_raw(raiz, ruta_sumas, cabeceras, tam_trozo=TAM_TROZO, tope_cabecera=TOPE_CABECERA,
                  tope_linea=TOPE_LINEA):
    """Todos los controles de raw. cabeceras es el diccionario tabla -> cabecera esperada.

    Devuelve un diccionario con los hallazgos (instancias de Hallazgo, ordenadas por
    trimestre como tupla), los ficheros escaneados (tabla, trimestre, ruta relativa,
    sha256 y líneas) y el resumen de las sumas. Solo lee raw: no escribe nada.
    """
    trimestres, hallazgos = listar_trimestres(raiz)
    ficheros, h_tablas = localizar_ficheros(trimestres, list(cabeceras))
    hallazgos += h_tablas
    hallazgos += localizar_eliminados(trimestres)
    escaneados, shas = [], {}
    for trimestre, tabla, ruta in ficheros:
        r = escanear_fichero(ruta, tam_trozo, tope_cabecera, tope_linea)
        rel = os.path.relpath(ruta, raiz).replace(os.sep, "/")
        shas[rel] = r["sha256"]
        if r["linea_excedida"]:
            hallazgos.append(Hallazgo("linea_excedida", "fallo", tabla=tabla, trimestre=trimestre,
                                      valor=f"más de {tope_linea} bytes sin terminador"))
        hallazgos += controlar_cabecera(tabla, trimestre, r["cabecera"], r["cabecera_excedida"],
                                        cabeceras[tabla])
        escaneados.append({
            "tabla": tabla, "trimestre": trimestre, "ruta": rel, "sha256": r["sha256"],
            "lineas_fisicas": r["lineas_fisicas"], "lineas_blanco": r["lineas_blanco"],
            "cr_sueltos": r["cr_sueltos"], "filas_esperadas": r["filas_esperadas"],
        })
    h_sumas, resumen_sumas = verificar_sumas(raiz, ruta_sumas, shas, tam_trozo)
    hallazgos += h_sumas
    hallazgos.sort(key=lambda h: (h.clave_trimestre, h.control, h.tabla, h.codigo))
    with os.scandir(raiz) as it:
        carpetas = [e.name for e in it if e.is_dir()]
    n_glob = sum(fnmatch.fnmatchcase(n, PATRON_CARPETA) for n in carpetas)
    claves = [_ordinal(clave_trimestre(t)) for t, _ in trimestres]
    combinaciones = len(trimestres) * len(cabeceras)
    # Cuántas cosas se evaluaron en cada control de raw, para sus contadores: cada
    # hallazgo es una de ellas, así que pasan = evaluados - hallazgos.
    evaluados = {
        "carpeta_mal_formada": n_glob,
        "carpeta_desconocida": len(carpetas) - n_glob,
        "trimestre_falta": (max(claves) - min(claves) + 1) if claves else 0,
        "tabla_falta": combinaciones,
        "tabla_repetida": combinaciones,
        "deleted_fichero_por_trimestre": len(trimestres),
        "cabecera": len(escaneados),
        "linea_excedida": len(escaneados),
        "suma_mal_formada": resumen_sumas["lineas"],
        "suma_repetida": resumen_sumas["lineas"],
        "suma_sin_fichero": resumen_sumas["entradas"],
        "suma_distinta": resumen_sumas["comprobadas"],
        "fichero_sin_suma": resumen_sumas["ficheros_txt"],
    }
    return {
        "trimestres": [t for t, _ in trimestres],
        "hallazgos": hallazgos,
        "ficheros": escaneados,
        "sumas": resumen_sumas,
        "evaluados": evaluados,
    }


# ==============================================================================
# Bronce y plata (0.6, parte 2): lectura por lotes, métricas por trimestre y reglas
# ==============================================================================

NULO = "(nulo)"
VACIO = "(vacío)"
MAX_ETIQUETA = 60
RE_TRIMESTRE_VALIDO = re.compile(r"^\d{4}q[1-4]$")
CLASES = ("A", "B", "C", "D")

# Textos de los hallazgos (R9): hablan del número de notificaciones y nunca de
# señales ni de incidencia.
_TEXTOS = {
    "codigo_cambio": "cambio en el número de notificaciones con el código «{codigo}» en {tabla}.{columna}: "
                     "{valor} frente a una mediana de {referencia} en los trimestres anteriores",
    "filas_cambio": "cambio en el número de filas de {tabla}: {valor} frente a una mediana de {referencia}",
    "nulos_cambio": "cambio en la proporción de nulos de {tabla}.{columna}: {valor} frente a una mediana de {referencia}",
    "filas_raw_bronce": "las filas de {tabla} en bronce ({valor}) no coinciden con las esperadas de raw ({referencia})",
    "primaryid_demo": "primaryid {codigo} en DEMO: {valor} registros",
    "huerfanos": "{valor} registros de {tabla} con un primaryid que no está en DEMO del mismo trimestre",
    "age_cod_sin_normalizar": "age_cod «{codigo}» sin normalizar: {valor} registros",
    "trimestre_sin_clasificar": "trimestre posterior al último de la lista de clasificados y sin recodificar",
    "trimestre_no_valido": "trimestre «{codigo}» con un formato no válido en {tabla}: {valor} registros",
    "deleted_fichero_por_trimestre": "lista de eliminados del trimestre: {codigo} ({valor}); se espera {referencia}",
    "deleted_id_invalido": "{valor} líneas de las listas de eliminados con un identificador que no es solo de "
                           "cifras o que tiene demasiadas",
    "eliminado_reaparecido": "{valor} identificadores eliminados por la FDA tienen notificaciones en trimestres "
                             "posteriores a su primera lista (se excluyen igual)",
    "age_sin_unidad": "{valor} registros con la edad informada y sin unidad (age_cod): su edad en años queda nula",
    "pa_cobertura_ps": "cobertura del principio activo en las filas PS de {tabla}: {valor} frente a un mínimo de {referencia}",
    "pa_diccionario": "diccionario de equivalencias ({codigo}): {valor}",
    "aceptacion_sin_uso": "aceptación de {control} en {tabla}.{columna} con el código «{codigo}» que no cubre ningún hallazgo",
}


class ErrorControles(Exception):
    """Un problema que impide medir (esquema inesperado, tabla ausente...)."""


class TopeMemoriaSuperado(ErrorControles):
    """El pico de memoria del proceso supera [controles] memoria_gb."""


@dataclass
class Parametros:
    """Parámetros de los controles de bronce y plata; de_config() los lee de config.toml."""
    historial: int
    filas_factor_max: float
    nulos_dif_max: float
    codigo_min_reportes: int
    codigo_factor_max: float
    codigo_factor_aviso: float
    columnas_codigo: list = field(default_factory=list)
    age_cod_normalizados: list = field(default_factory=list)
    ultimo_trimestre_es: str = ""
    trimestres_recodificados: list = field(default_factory=list)
    memoria_gb: float = 6
    filas_lote: int = 1000000
    cobertura_pa_min: float = 0.95
    equivalencias: str = ""

    @classmethod
    def de_config(cls):
        return cls(
            historial=config.CONTROLES_HISTORIAL_TRIMESTRES,
            filas_factor_max=config.CONTROLES_FILAS_FACTOR_MAX,
            nulos_dif_max=config.CONTROLES_NULOS_DIF_MAX,
            codigo_min_reportes=config.CONTROLES_CODIGO_MIN_REPORTES,
            codigo_factor_max=config.CONTROLES_CODIGO_FACTOR_MAX,
            codigo_factor_aviso=config.CONTROLES_CODIGO_FACTOR_AVISO,
            columnas_codigo=list(config.CONTROLES_COLUMNAS_CODIGO),
            age_cod_normalizados=list(config.CONTROLES_AGE_COD_NORMALIZADOS),
            ultimo_trimestre_es=config.GEOGRAFIA_ULTIMO_TRIMESTRE_ES,
            trimestres_recodificados=list(config.GEOGRAFIA_TRIMESTRES_RECODIFICADOS),
            memoria_gb=config.CONTROLES_MEMORIA_GB,
            filas_lote=config.CONTROLES_FILAS_LOTE,
            cobertura_pa_min=config.RXNORM_COBERTURA_MIN,
            equivalencias=config.RXNORM_EQUIVALENCIAS,
        )


def pico_memoria_gb():
    """Pico de memoria residente del proceso, en GB (ru_maxrss va en KB en Linux)."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 ** 2


def _vigilar_memoria(memoria_gb):
    if pico_memoria_gb() > memoria_gb:
        raise TopeMemoriaSuperado(f"el pico de memoria supera {memoria_gb} GB")


def _escapar(c):
    """Un carácter tal cual si es imprimible (y no es una barra invertida); si no, escapado."""
    if c == "\\":
        return "\\\\"
    return c if c.isprintable() else c.encode("unicode_escape").decode("ascii")


def limpiar_texto(texto, maximo=MAX_ETIQUETA):
    """Texto de los datos con los caracteres no imprimibles y la barra invertida escapados
    (como «\\x00»), para que dos valores distintos no den nunca la misma etiqueta, y cortado
    a maximo caracteres. Si se corta, termina en «…#» y 8 hexadecimales del sha256 del valor
    completo, así que el corte tampoco hace colisionar dos valores distintos."""
    texto = str(texto)
    limpio = "".join(_escapar(c) for c in texto)
    if len(limpio) <= maximo:
        return limpio
    huella = hashlib.sha256(texto.encode("utf-8", "surrogatepass")).hexdigest()[:8]
    return limpio[:maximo - 10] + "…#" + huella


def clave_valor(valor):
    """Categoría de un valor (C2d y C2e): el nulo y el texto vacío o de solo caracteres
    menores o iguales que U+0020 son categorías propias; el resto, tal cual."""
    if valor is None:
        return NULO
    if not isinstance(valor, str):
        valor = str(valor)
    if not valor.strip("".join(chr(i) for i in range(0x21))):
        return VACIO
    return valor


def etiqueta_codigo(clave):
    """Texto de un código para los hallazgos: escapado y cortado, único por valor."""
    return limpiar_texto(clave)


# --- Lectura por lotes ---------------------------------------------------------------

def version_delta(ruta):
    """Versión actual de una tabla Delta, leída sin Spark."""
    from deltalake import DeltaTable
    return DeltaTable(str(ruta)).version()


def _dataset(ruta, version):
    from deltalake import DeltaTable
    if not (Path(ruta) / "_delta_log").is_dir():
        raise ErrorControles(f"no existe la tabla Delta {ruta}")
    return DeltaTable(str(ruta), version=version).to_pyarrow_dataset()


def medir_tabla(ruta, version, tabla, columnas_codigo, conjuntos_demo=None, filas_lote=None, memoria_gb=None):
    """Mide una tabla de bronce por lotes: filas y nulos por columna y trimestre, los
    conteos por valor de columnas_codigo (nombres de columna de esta tabla) y las claves.

    En DEMO (conjuntos_demo es None) cuenta los primaryid nulos y repetidos dentro de
    cada trimestre y devuelve los conjuntos de primaryid por trimestre. En las demás
    cuenta los huérfanos: registros con primaryid nulo o que no está en el DEMO del
    mismo trimestre (is_in contra el conjunto de ese trimestre, nunca contra todos).
    Devuelve (metricas, conjuntos).
    """
    filas_lote = filas_lote or config.CONTROLES_FILAS_LOTE
    memoria_gb = memoria_gb or config.CONTROLES_MEMORIA_GB
    dataset = _dataset(ruta, version)
    columnas = list(dataset.schema.names)
    es_demo = conjuntos_demo is None
    for c in ["trimestre", "primaryid"] + list(columnas_codigo):
        if c not in columnas:
            raise ErrorControles(f"la tabla {tabla} no tiene la columna {c}")
    otras = [c for c in columnas if c != "trimestre"]
    filas, nulos = Counter(), {}
    codigos = {c: {} for c in columnas_codigo}
    huerfanos = Counter()
    ids = {}
    for lote in dataset.to_batches(columns=columnas, batch_size=filas_lote):
        t = pa.Table.from_batches([lote])
        if not t.num_rows:
            continue
        agg = t.group_by("trimestre").aggregate([([], "count_all")] + [(c, "count") for c in otras])
        for fila in agg.to_pylist():
            tr = clave_valor(fila["trimestre"])
            filas[tr] += fila["count_all"]
            por_col = nulos.setdefault(tr, Counter())
            for c in otras:
                por_col[c] += fila["count_all"] - fila[f"{c}_count"]
        for c in columnas_codigo:
            agg = t.group_by(["trimestre", c]).aggregate([([], "count_all")])
            for fila in agg.to_pylist():
                cuentas = codigos[c].setdefault(clave_valor(fila["trimestre"]), Counter())
                cuentas[clave_valor(fila[c])] += fila["count_all"]
        for tr in pc.unique(t["trimestre"]).to_pylist():
            mascara = pc.is_null(t["trimestre"]) if tr is None else pc.equal(t["trimestre"], tr)
            sub = t.filter(mascara)["primaryid"]
            clave = clave_valor(tr)
            if es_demo:
                ids.setdefault(clave, []).append(sub.drop_null())
            else:
                conjunto = conjuntos_demo.get(clave)
                if conjunto is None:
                    huerfanos[clave] += len(sub)
                else:
                    dentro = pc.is_in(sub, value_set=conjunto)
                    huerfanos[clave] += len(sub) - pc.sum(pc.cast(dentro, pa.int64())).as_py() \
                        if len(sub) else 0
        _vigilar_memoria(memoria_gb)
    metricas = {
        "filas": dict(filas),
        "nulos": {tr: dict(c) for tr, c in nulos.items()},
        "codigos": {c: {tr: dict(v) for tr, v in por_tr.items()} for c, por_tr in codigos.items()},
    }
    conjuntos = {}
    if es_demo:
        claves = {}
        for tr, trozos in ids.items():
            todos = pa.chunked_array(trozos, type=pa.string()) if trozos else pa.chunked_array([], pa.string())
            unicos = pc.unique(todos)
            conjuntos[tr] = unicos
            claves[tr] = {"nulos": nulos.get(tr, {}).get("primaryid", 0), "repetidos": len(todos) - len(unicos)}
        metricas["claves"] = claves
    else:
        metricas["huerfanos"] = dict(huerfanos)
    return metricas, conjuntos


def medir_edad_plata(ruta, version, filas_lote=None, memoria_gb=None):
    """Edad en plata/demo_curado, por trimestre y en una sola pasada (1.0).

    Devuelve (age_cod, sin_unidad): los conteos de age_cod {trimestre: {valor: filas}} y
    las filas con la edad informada (no vacía) y sin unidad (age_cod nulo) {trimestre: filas},
    cuya edad en años queda nula (D6 del dictamen de la 1.0).
    """
    filas_lote = filas_lote or config.CONTROLES_FILAS_LOTE
    memoria_gb = memoria_gb or config.CONTROLES_MEMORIA_GB
    dataset = _dataset(ruta, version)
    for c in ("trimestre", "age_cod", "age"):
        if c not in dataset.schema.names:
            raise ErrorControles(f"demo_curado no tiene la columna {c}")
    cuentas, sin_unidad = {}, Counter()
    for lote in dataset.to_batches(columns=["trimestre", "age_cod", "age"], batch_size=filas_lote):
        t = pa.Table.from_batches([lote])
        if t.num_rows:
            for fila in t.group_by(["trimestre", "age_cod"]).aggregate([([], "count_all")]).to_pylist():
                por_tr = cuentas.setdefault(clave_valor(fila["trimestre"]), Counter())
                por_tr[clave_valor(fila["age_cod"])] += fila["count_all"]
            informada = pc.fill_null(pc.not_equal(pc.utf8_trim_whitespace(t["age"]), ""), False)
            huecos = t.filter(pc.and_(informada, pc.is_null(t["age_cod"])))
            if huecos.num_rows:
                for fila in huecos.group_by("trimestre").aggregate([([], "count_all")]).to_pylist():
                    sin_unidad[clave_valor(fila["trimestre"])] += fila["count_all"]
        _vigilar_memoria(memoria_gb)
    return {tr: dict(c) for tr, c in cuentas.items()}, dict(sin_unidad)


def medir_age_cod(ruta, version, filas_lote=None, memoria_gb=None):
    """Conteos de age_cod por trimestre en plata/demo_curado: {trimestre: {valor: filas}}."""
    return medir_edad_plata(ruta, version, filas_lote, memoria_gb)[0]


def medir_cobertura_ps(ruta, version, filas_lote=None, memoria_gb=None):
    """Filas PS de plata/drug_curado y las que tienen principio activo, por trimestre (1.1).

    drug_curado ya solo trae los primaryid de demo_curado, que está deduplicado por
    caseversion, así que no hay versiones antiguas de un caso. Devuelve
    {trimestre: {"ps": filas, "con_pa": filas con principio_activo informado}}.
    """
    filas_lote = filas_lote or config.CONTROLES_FILAS_LOTE
    memoria_gb = memoria_gb or config.CONTROLES_MEMORIA_GB
    dataset = _dataset(ruta, version)
    columnas = ["trimestre", "rol", "principio_activo"]
    for c in columnas:
        if c not in dataset.schema.names:
            raise ErrorControles(f"drug_curado no tiene la columna {c}")
    cuentas = {}
    for lote in dataset.to_batches(columns=columnas, batch_size=filas_lote):
        t = pa.Table.from_batches([lote])
        t = t.filter(pc.fill_null(pc.equal(t["rol"], "PS"), False))
        if t.num_rows:
            t = t.append_column("_con", pc.is_valid(t["principio_activo"]))
            for fila in t.group_by("trimestre").aggregate([("_con", "sum"), ("_con", "count")]).to_pylist():
                d = cuentas.setdefault(clave_valor(fila["trimestre"]), {"ps": 0, "con_pa": 0})
                d["ps"] += fila["_con_count"]
                d["con_pa"] += fila["_con_sum"] or 0
        _vigilar_memoria(memoria_gb)
    return cuentas


def medir_diccionario(directorio, ruta_drug=None):
    """Estado del diccionario de equivalencias (1.1): integridad y coincidencia con el sello.

    «integridad» es None si pasa equivalencias.verificar, o el motivo saneado. «sello» es
    «igual», «distinto» o «sin_sello» respecto al sello vigente de drug_curado, o None si
    no se da la tabla. No guarda rutas.
    """
    # El diccionario importa `config` suelto (como curar_drug.py): hace falta src/ en el path.
    ruta_src = str(Path(__file__).resolve().parents[1])
    if ruta_src not in sys.path:
        sys.path.insert(0, ruta_src)
    from ingesta.fuentes import equivalencias
    directorio = Path(directorio)
    resultado = {"integridad": None, "version_rxnorm": None, "sha256": None, "sello": None}
    try:
        meta = equivalencias.verificar(directorio)
        resultado["version_rxnorm"] = meta["version_rxnorm"]
        resultado["sha256"] = hashlib.sha256((directorio / equivalencias.NOMBRE_META).read_bytes()).hexdigest()
    except (ValueError, OSError) as e:
        resultado["integridad"] = limpiar_texto(str(e), 200)
        return resultado
    if ruta_drug is not None:
        sello_tabla = sello.leer(ruta_drug)
        eq = (sello_tabla or {}).get("equivalencias")
        resultado["sello"] = "sin_sello" if eq is None else (
            "igual" if eq["sha256"] == resultado["sha256"] else "distinto")
    return resultado


def medir_eliminados(ruta_deleted, version_deleted, ruta_demo, version_demo, filas_lote=None, memoria_gb=None):
    """Las listas de eliminados de bronce y su cruce con el DEMO de bronce (1.0).

    Devuelve un diccionario con: lineas e invalidas {trimestre de la lista: líneas con un id,
    y de ellas las no válidas}; caseid_distintos (válidos); caseid_con_demo (con alguna fila en
    DEMO); y reaparecidos {trimestre de su primera lista: caseid cuyo DEMO más reciente es de un
    trimestre posterior}. El caseid de DEMO se recorta como el de las listas (espacio, tabulador
    y CR) y se compara por cadena. Una lista es una orden de retirar casos: un reaparecido se
    excluye igual y se cuenta, no se reabre.
    """
    filas_lote = filas_lote or config.CONTROLES_FILAS_LOTE
    memoria_gb = memoria_gb or config.CONTROLES_MEMORIA_GB
    lista = _dataset(ruta_deleted, version_deleted)
    for c in ("caseid", "trimestre_lista", "valido"):
        if c not in lista.schema.names:
            raise ErrorControles(f"la tabla deleted no tiene la columna {c}")
    lineas, invalidas, primera = Counter(), Counter(), {}
    for fila in lista.to_table(columns=["caseid", "trimestre_lista", "valido"]).to_pylist():
        tl = clave_valor(fila["trimestre_lista"])
        if not RE_TRIMESTRE_VALIDO.match(tl):
            raise ErrorControles(f"la tabla deleted tiene un trimestre_lista no válido: {limpiar_texto(tl)}")
        lineas[tl] += 1
        if fila["valido"] is not True or fila["caseid"] is None:
            invalidas[tl] += 1
            continue
        previo = primera.get(fila["caseid"])
        if previo is None or clave_trimestre(tl) < clave_trimestre(previo):
            primera[fila["caseid"]] = tl
    _vigilar_memoria(memoria_gb)
    ultimo = {}
    demo = _dataset(ruta_demo, version_demo)
    for c in ("caseid", "trimestre"):
        if c not in demo.schema.names:
            raise ErrorControles(f"la tabla demo no tiene la columna {c}")
    conjunto = pa.array(sorted(primera), type=pa.string())
    for lote in demo.to_batches(columns=["caseid", "trimestre"], batch_size=filas_lote):
        t = pa.Table.from_batches([lote])
        if t.num_rows:
            ids = pc.utf8_trim(t["caseid"], characters=elim.CARACTERES_RECORTE)
            coinciden = pa.table({"caseid": ids, "trimestre": t["trimestre"]}).filter(
                pc.fill_null(pc.is_in(ids, value_set=conjunto), False))
            if coinciden.num_rows:
                for fila in coinciden.group_by(["caseid", "trimestre"]).aggregate([([], "count_all")]).to_pylist():
                    if not RE_TRIMESTRE_VALIDO.match(fila["trimestre"] or ""):
                        continue
                    previo = ultimo.get(fila["caseid"])
                    if previo is None or clave_trimestre(fila["trimestre"]) > clave_trimestre(previo):
                        ultimo[fila["caseid"]] = fila["trimestre"]
        _vigilar_memoria(memoria_gb)
    reaparecidos = Counter(primera[c] for c, u in ultimo.items() if clave_trimestre(u) > clave_trimestre(primera[c]))
    return {"lineas": dict(lineas), "invalidas": dict(invalidas), "caseid_distintos": len(primera),
            "caseid_con_demo": len(ultimo), "reaparecidos": dict(reaparecidos)}


def medir_delta(ruta_bronce, ruta_plata, tablas, params, nombre_demo_curado="demo_curado"):
    """Mide bronce y plata sin Spark. DEMO va primero, para los conjuntos de primaryid.

    Fija la versión Delta de cada tabla al empezar y la vuelve a leer al terminar:
    si cambia, la ejecución no fue de solo lectura. Devuelve un diccionario con las
    métricas de bronce por tabla, los conteos de age_cod de plata, las edades sin unidad, las
    listas de eliminados y las versiones.
    """
    ruta_bronce, ruta_plata = Path(ruta_bronce), Path(ruta_plata)
    rutas = {f"bronce/{t}": ruta_bronce / t for t in tablas}
    rutas[f"plata/{nombre_demo_curado}"] = ruta_plata / nombre_demo_curado
    rutas["bronce/deleted"] = ruta_bronce / "deleted"  # las listas de eliminados (1.0)
    for nombre, ruta in rutas.items():
        if not (ruta / "_delta_log").is_dir():
            raise ErrorControles(f"no existe la tabla Delta {nombre}")
    antes = {nombre: version_delta(ruta) for nombre, ruta in rutas.items()}
    por_tabla = {}
    por_columna = {}
    for c in params.columnas_codigo:
        tabla, columna = c.split(".")
        por_columna.setdefault(tabla, []).append(columna)
    conjuntos = {}
    orden = ["demo"] + [t for t in tablas if t != "demo"]
    for tabla in orden:
        metricas, c = medir_tabla(
            rutas[f"bronce/{tabla}"], antes[f"bronce/{tabla}"], tabla, por_columna.get(tabla, []),
            None if tabla == "demo" else conjuntos, params.filas_lote, params.memoria_gb)
        por_tabla[tabla] = metricas
        if tabla == "demo":
            conjuntos = c
    age, age_sin_unidad = medir_edad_plata(rutas[f"plata/{nombre_demo_curado}"],
                                           antes[f"plata/{nombre_demo_curado}"],
                                           params.filas_lote, params.memoria_gb)
    eliminados = medir_eliminados(rutas["bronce/deleted"], antes["bronce/deleted"],
                                  rutas["bronce/demo"], antes["bronce/demo"],
                                  params.filas_lote, params.memoria_gb)
    cobertura_ps, diccionario = None, None
    ruta_drug = ruta_plata / "drug_curado"
    if (ruta_drug / "_delta_log").is_dir():
        # Plata con el principio activo (1.1): si drug_curado existe, tiene que traer las columnas.
        antes["plata/drug_curado"] = version_delta(ruta_drug)
        rutas["plata/drug_curado"] = ruta_drug
        cobertura_ps = medir_cobertura_ps(ruta_drug, antes["plata/drug_curado"], params.filas_lote, params.memoria_gb)
        if params.equivalencias:
            diccionario = medir_diccionario(params.equivalencias, ruta_drug)
    elif params.equivalencias and Path(params.equivalencias).is_dir():
        diccionario = medir_diccionario(params.equivalencias)
    despues = {nombre: version_delta(ruta) for nombre, ruta in rutas.items()}
    return {
        "bronce": por_tabla,
        "plata_age_cod": age,
        "plata_age_sin_unidad": age_sin_unidad,
        "eliminados": eliminados,
        "plata_cobertura_ps": cobertura_ps,
        "diccionario": diccionario,
        "versiones": {n: {"antes": antes[n], "despues": despues[n]} for n in rutas},
    }


# --- Reglas ---------------------------------------------------------------------------

def _fraccion(x):
    """Fracción exacta de un umbral escrito en el TOML (0.20 es 1/5, no un float)."""
    return Fraction(str(x)) if isinstance(x, float) else Fraction(x)


def _razon(n, m):
    """Razón (n+1)/(m+1), exacta. La corrección +1 evita dividir por 0."""
    return Fraction(n + 1) / (Fraction(m) + 1)


def _supera(razon, factor):
    """«sube» si razón > factor, «cae» si razón < 1/factor (los dos, estrictos), si no None."""
    g = _fraccion(factor)
    if razon > g:
        return "sube"
    if razon * g < 1:
        return "cae"
    return None


def _anteriores(trimestres, i, k):
    return trimestres[i - k:i]


def _sentido_delta(n, m):
    return "sube" if n > m else "cae" if n < m else "ninguno"


class _Contadores:
    """Contadores por control: evaluados, pasan, sin historial, bajo el suelo, hallazgos y aceptados."""

    def __init__(self):
        self.datos = {}

    def sumar(self, control, **kw):
        d = self.datos.setdefault(control, dict.fromkeys(CLAVES_CONTADOR, 0))
        for k, v in kw.items():
            d[k] += int(v)


CLAVES_CONTADOR = ("evaluados", "pasan", "sin_historial", "bajo_suelo", "hallazgos", "aceptados")


def completar_contadores(contadores, hallazgos):
    """Pone en los contadores por control el número de hallazgos y de aceptados.

    Se puede repetir (por ejemplo, tras aplicar las aceptaciones): recalcula desde cero."""
    for d in contadores.values():
        d["hallazgos"] = d["aceptados"] = 0
    for h in hallazgos:
        d = contadores.setdefault(h.control, dict.fromkeys(CLAVES_CONTADOR, 0))
        d["hallazgos"] += 1
        d["aceptados"] += h.estado == "aceptado"
    return contadores


def _evaluar_codigos(tabla, columna, por_trimestre, params, evaluaciones, hallazgos, sin_hist, resumen, cont):
    trimestres = sorted((t for t in por_trimestre if RE_TRIMESTRE_VALIDO.match(t)), key=clave_trimestre)
    k = params.historial
    for i, t in enumerate(trimestres):
        if i < k:
            sin_hist.append({"control": "codigo_cambio", "tabla": tabla, "columna": columna, "trimestre": t})
            cont.sumar("codigo_cambio", sin_historial=1)
            continue
        previos = _anteriores(trimestres, i, k)
        codigos = set(por_trimestre[t])
        for p in previos:
            codigos |= set(por_trimestre[p])
        subidas = bajadas = 0
        for codigo in sorted(codigos):
            n = por_trimestre[t].get(codigo, 0)
            valores = [por_trimestre[p].get(codigo, 0) for p in previos]
            m = statistics.median(valores)
            delta = n - m
            if delta > 0:
                subidas += delta
            else:
                bajadas += delta
            razon = _razon(n, m)
            ev = {"control": "codigo_cambio", "tabla": tabla, "columna": columna,
                  "codigo": etiqueta_codigo(codigo), "trimestre": t, "n": n, "m": m,
                  "anteriores": [{"trimestre": p, "n": v} for p, v in zip(previos, valores)],
                  "razon": float(razon), "delta": delta, "resultado": "pasa"}
            cont.sumar("codigo_cambio", evaluados=1)
            if max(n, m) < params.codigo_min_reportes:
                ev["resultado"] = "bajo_suelo"
                cont.sumar("codigo_cambio", bajo_suelo=1)
            else:
                sentido = _supera(razon, params.codigo_factor_max)
                severidad, umbral = "fallo", params.codigo_factor_max
                if sentido is None:
                    sentido = _supera(razon, params.codigo_factor_aviso)
                    severidad, umbral = "aviso", params.codigo_factor_aviso
                if sentido is None:
                    cont.sumar("codigo_cambio", pasan=1)
                else:
                    ev["resultado"] = severidad
                    hallazgos.append(Hallazgo("codigo_cambio", severidad, tabla=tabla, columna=columna,
                                              codigo=etiqueta_codigo(codigo), trimestre=t, sentido=sentido,
                                              valor=n, referencia=m, umbral=umbral))
            evaluaciones.append(ev)
        resumen.append({"tabla": tabla, "columna": columna, "trimestre": t,
                        "suma_subidas": subidas, "suma_bajadas": bajadas})


def _evaluar_filas(tabla, filas, params, evaluaciones, hallazgos, sin_hist, cont):
    trimestres = sorted((t for t in filas if RE_TRIMESTRE_VALIDO.match(t)), key=clave_trimestre)
    k = params.historial
    for i, t in enumerate(trimestres):
        if i < k:
            sin_hist.append({"control": "filas_cambio", "tabla": tabla, "trimestre": t})
            cont.sumar("filas_cambio", sin_historial=1)
            continue
        previos = _anteriores(trimestres, i, k)
        valores = [filas[p] for p in previos]
        n, m = filas[t], statistics.median(valores)
        razon = _razon(n, m)
        sentido = _supera(razon, params.filas_factor_max)
        ev = {"control": "filas_cambio", "tabla": tabla, "columna": "", "codigo": "", "trimestre": t, "n": n, "m": m,
              "anteriores": [{"trimestre": p, "n": v} for p, v in zip(previos, valores)],
              "razon": float(razon), "delta": n - m, "resultado": "pasa" if sentido is None else "aviso"}
        cont.sumar("filas_cambio", evaluados=1, pasan=sentido is None)
        if sentido is not None:
            hallazgos.append(Hallazgo("filas_cambio", "aviso", tabla=tabla, trimestre=t, sentido=sentido,
                                      valor=n, referencia=m, umbral=params.filas_factor_max))
        evaluaciones.append(ev)


def _evaluar_nulos(tabla, filas, nulos, params, evaluaciones, hallazgos, sin_hist, cont):
    trimestres = sorted((t for t in filas if RE_TRIMESTRE_VALIDO.match(t)), key=clave_trimestre)
    columnas = sorted({c for t in trimestres for c in nulos.get(t, {})})
    k = params.historial
    d = _fraccion(params.nulos_dif_max)
    for columna in columnas:
        prop = {t: Fraction(nulos[t].get(columna, 0), filas[t]) for t in trimestres if filas[t]}
        ts = [t for t in trimestres if t in prop]
        for i, t in enumerate(ts):
            if i < k:
                sin_hist.append({"control": "nulos_cambio", "tabla": tabla, "columna": columna, "trimestre": t})
                cont.sumar("nulos_cambio", sin_historial=1)
                continue
            previos = _anteriores(ts, i, k)
            valores = [prop[p] for p in previos]
            m = statistics.median(valores)
            dif = prop[t] - m
            salta = abs(dif) > d
            ev = {"control": "nulos_cambio", "tabla": tabla, "columna": columna, "codigo": "", "trimestre": t,
                  "n": float(prop[t]), "m": float(m),
                  "anteriores": [{"trimestre": p, "n": float(v)} for p, v in zip(previos, valores)],
                  "diferencia": float(dif), "delta": float(dif), "resultado": "aviso" if salta else "pasa"}
            cont.sumar("nulos_cambio", evaluados=1, pasan=not salta)
            if salta:
                hallazgos.append(Hallazgo("nulos_cambio", "aviso", tabla=tabla, columna=columna, trimestre=t,
                                          sentido="sube" if dif > 0 else "cae", valor=float(prop[t]),
                                          referencia=float(m), umbral=params.nulos_dif_max))
            evaluaciones.append(ev)


def analizar_metricas(medidas, filas_raw, params, trimestres_raw=()):
    """Aplica las reglas a las métricas de medir_delta. Es puro: no lee nada.

    filas_raw es {(tabla, trimestre): filas esperadas de raw}, o None para saltar
    ese control; trimestres_raw son los trimestres de raw, para el control de
    trimestres sin clasificar. Devuelve los hallazgos, todas las evaluaciones
    (no solo las que saltan), los trimestres sin historial, las sumas de subidas y
    bajadas por trimestre y columna (R8) y los contadores por control.
    """
    hallazgos, evaluaciones, sin_hist, resumen = [], [], [], []
    cont = _Contadores()
    bronce = medidas["bronce"]
    # Trimestres con un formato que no es aaaaqn: no se pueden comparar como tupla.
    for tabla, m in bronce.items():
        for t, n in m["filas"].items():
            cont.sumar("trimestre_no_valido", evaluados=1, pasan=bool(RE_TRIMESTRE_VALIDO.match(t)))
            if not RE_TRIMESTRE_VALIDO.match(t):
                hallazgos.append(Hallazgo("trimestre_no_valido", "fallo", tabla=tabla, codigo=limpiar_texto(t),
                                          valor=n))
    # filas de raw frente a bronce (C4): una combinación en un solo lado también es fallo.
    if filas_raw is not None:
        en_bronce = {(tabla, t): n for tabla, m in bronce.items() for t, n in m["filas"].items()}
        for clave in sorted(set(en_bronce) | set(filas_raw), key=lambda c: (c[0], c[1])):
            tabla, t = clave
            b, r = en_bronce.get(clave), filas_raw.get(clave)
            if r is None and clave in filas_raw:
                continue  # raw no pudo contar las líneas (linea_excedida): ya es un fallo aparte.
            cont.sumar("filas_raw_bronce", evaluados=1)
            if b == r:
                cont.sumar("filas_raw_bronce", pasan=1)
                continue
            hallazgos.append(Hallazgo(
                "filas_raw_bronce", "fallo", tabla=tabla, trimestre=t if RE_TRIMESTRE_VALIDO.match(t) else "",
                codigo="solo_raw" if b is None else "solo_bronce" if r is None else "distinto",
                valor=b, referencia=r))
    # claves
    for t, c in sorted(bronce.get("demo", {}).get("claves", {}).items()):
        if not RE_TRIMESTRE_VALIDO.match(t):
            continue
        # Dos comprobaciones por trimestre (nulos y repetidos), cada una con su hallazgo.
        cont.sumar("primaryid_demo", evaluados=2, pasan=(not c["nulos"]) + (not c["repetidos"]))
        for codigo in ("nulos", "repetidos"):
            if c[codigo]:
                hallazgos.append(Hallazgo("primaryid_demo", "fallo", tabla="demo", columna="primaryid",
                                          codigo="nulo" if codigo == "nulos" else "repetido", trimestre=t,
                                          valor=c[codigo], referencia=0))
    for tabla, m in sorted(bronce.items()):
        for t, n in sorted(m.get("huerfanos", {}).items()):
            if not RE_TRIMESTRE_VALIDO.match(t):
                continue
            cont.sumar("huerfanos", evaluados=1, pasan=n == 0)
            if n:
                hallazgos.append(Hallazgo("huerfanos", "fallo", tabla=tabla, columna="primaryid", trimestre=t,
                                          valor=n, referencia=0))
    # reglas relativas
    for tabla, m in sorted(bronce.items()):
        _evaluar_filas(tabla, m["filas"], params, evaluaciones, hallazgos, sin_hist, cont)
        _evaluar_nulos(tabla, m["filas"], m["nulos"], params, evaluaciones, hallazgos, sin_hist, cont)
        for columna, por_tr in sorted(m["codigos"].items()):
            _evaluar_codigos(tabla, columna, por_tr, params, evaluaciones, hallazgos, sin_hist, resumen, cont)
    # age_cod en plata: igualdad exacta con la de curar_demo.py (sin recortar ni pasar a mayúsculas)
    normalizados = set(params.age_cod_normalizados)
    for t, valores in sorted(medidas["plata_age_cod"].items()):
        for valor, n in sorted(valores.items()):
            if valor == NULO:
                continue
            cont.sumar("age_cod_sin_normalizar", evaluados=1, pasan=valor in normalizados)
            if valor not in normalizados:
                hallazgos.append(Hallazgo("age_cod_sin_normalizar", "fallo", tabla="demo", columna="age_cod",
                                          codigo=etiqueta_codigo(valor),
                                          trimestre=t if RE_TRIMESTRE_VALIDO.match(t) else "", valor=n))
    # edad informada y sin unidad en plata (1.0, D6): solo vigilada, no se corrige
    sin_unidad = medidas.get("plata_age_sin_unidad")
    if sin_unidad is not None:
        for t in sorted((t for t in medidas["plata_age_cod"] if RE_TRIMESTRE_VALIDO.match(t)), key=clave_trimestre):
            n = sin_unidad.get(t, 0)
            cont.sumar("age_sin_unidad", evaluados=1, pasan=not n)
            if n:
                hallazgos.append(Hallazgo("age_sin_unidad", "aviso", tabla="demo", columna="age_cod", trimestre=t,
                                          valor=n, referencia=0))
    # listas de eliminados (1.0, D1 y D4): un id no válido es fallo; un reaparecido, solo aviso
    eliminados = medidas.get("eliminados")
    if eliminados is not None:
        for t in sorted(eliminados["lineas"], key=clave_trimestre):
            n_inv, n_rea = eliminados["invalidas"].get(t, 0), eliminados["reaparecidos"].get(t, 0)
            cont.sumar("deleted_id_invalido", evaluados=1, pasan=not n_inv)
            if n_inv:
                hallazgos.append(Hallazgo("deleted_id_invalido", "fallo", tabla="deleted", columna="caseid",
                                          trimestre=t, valor=n_inv, referencia=0))
            cont.sumar("eliminado_reaparecido", evaluados=1, pasan=not n_rea)
            if n_rea:
                hallazgos.append(Hallazgo("eliminado_reaparecido", "aviso", tabla="deleted", columna="caseid",
                                          trimestre=t, valor=n_rea, referencia=0))
    # principio activo (1.1): cobertura de las filas PS en plata e integridad del diccionario
    cobertura_ps = medidas.get("plata_cobertura_ps")
    if cobertura_ps is not None:
        minimo = _fraccion(params.cobertura_pa_min)
        total_ps = sum(d["ps"] for d in cobertura_ps.values())
        total_pa = sum(d["con_pa"] for d in cobertura_ps.values())
        for t in sorted((t for t in cobertura_ps if RE_TRIMESTRE_VALIDO.match(t)), key=clave_trimestre):
            d = cobertura_ps[t]
            if not d["ps"]:
                continue
            prop = Fraction(d["con_pa"], d["ps"])
            cont.sumar("pa_cobertura_ps", evaluados=1, pasan=prop >= minimo)
            if prop < minimo:
                hallazgos.append(Hallazgo("pa_cobertura_ps", "aviso", tabla="drug_curado", columna="principio_activo",
                                          trimestre=t, sentido="cae", valor=float(prop),
                                          referencia=params.cobertura_pa_min, umbral=params.cobertura_pa_min))
        if total_ps:
            prop = Fraction(total_pa, total_ps)
            cont.sumar("pa_cobertura_ps", evaluados=1, pasan=prop >= minimo)
            if prop < minimo:
                hallazgos.append(Hallazgo("pa_cobertura_ps", "fallo", tabla="drug_curado", columna="principio_activo",
                                          codigo="global", sentido="cae", valor=float(prop),
                                          referencia=params.cobertura_pa_min, umbral=params.cobertura_pa_min))
    diccionario = medidas.get("diccionario")
    if diccionario is not None:
        if diccionario["integridad"] is not None:
            cont.sumar("pa_diccionario", evaluados=1)
            hallazgos.append(Hallazgo("pa_diccionario", "fallo", tabla="rxnorm", codigo="integridad",
                                      valor=diccionario["integridad"]))
        else:
            cont.sumar("pa_diccionario", evaluados=1, pasan=diccionario["sello"] in (None, "igual"))
            if diccionario["sello"] == "distinto":
                hallazgos.append(Hallazgo("pa_diccionario", "fallo", tabla="drug_curado", codigo="sello_distinto",
                                          valor="el diccionario actual no es el que sella drug_curado",
                                          referencia=diccionario["sha256"][:16]))
            elif diccionario["sello"] == "sin_sello":
                hallazgos.append(Hallazgo("pa_diccionario", "aviso", tabla="drug_curado", codigo="sin_sello",
                                          valor="drug_curado no dice qué versión de las equivalencias usó"))
    # trimestres posteriores al último de España y sin recodificar (se comparan como tupla)
    todos = {t for m in bronce.values() for t in m["filas"] if RE_TRIMESTRE_VALIDO.match(t)}
    todos |= {t for t in trimestres_raw if RE_TRIMESTRE_VALIDO.match(t)}
    ultimo = clave_trimestre(params.ultimo_trimestre_es)
    for t in sorted(todos, key=clave_trimestre):
        if clave_trimestre(t) > ultimo:
            ok = t in params.trimestres_recodificados
            cont.sumar("trimestre_sin_clasificar", evaluados=1, pasan=ok)
            if not ok:
                hallazgos.append(Hallazgo("trimestre_sin_clasificar", "fallo", trimestre=t,
                                          referencia=params.ultimo_trimestre_es))
    hallazgos.sort(key=lambda h: (h.clave_trimestre, h.control, h.tabla, h.columna, h.codigo))
    return {"hallazgos": hallazgos, "evaluaciones": evaluaciones, "sin_historial": sin_hist,
            "resumen_codigos": resumen, "contadores": completar_contadores(cont.datos, hallazgos)}


# --- Aceptaciones (C6) -------------------------------------------------------------------

def aplicar_aceptaciones(hallazgos, aceptados, ignorar=False):
    """Marca como aceptados los fallos que casan con una aceptación exacta.

    Casa la tupla (control, tabla, columna, código, sentido) y el trimestre dentro
    de la lista explícita de la aceptación: otro sentido u otro trimestre no casa, y
    no hay comodines. Solo cubre fallos. Una pareja (aceptación, trimestre) que no
    cubre nada da el aviso aceptacion_sin_uso. Con ignorar=True (el modo «sin
    aceptados») no se aplica ninguna. Devuelve la lista, con los avisos añadidos.
    """
    if ignorar:
        return list(hallazgos)
    usadas = set()
    for h in hallazgos:
        if h.severidad != "fallo" or h.estado != "abierto":
            continue
        for i, a in enumerate(aceptados):
            if (a["control"], a["tabla"], a["columna"], a["codigo"], a["sentido"]) == \
                    (h.control, h.tabla, h.columna, h.codigo, h.sentido) and h.trimestre in a["trimestres"]:
                h.estado, h.clase, h.referencia_aceptacion = "aceptado", a["clase"], a["referencia"]
                usadas.add((i, h.trimestre))
                break
    sin_uso = []
    for i, a in enumerate(aceptados):
        for t in a["trimestres"]:
            if (i, t) not in usadas:
                sin_uso.append(Hallazgo("aceptacion_sin_uso", "aviso", tabla=a["tabla"], columna=a["columna"],
                                        codigo=a["codigo"], trimestre=t, sentido=a["sentido"],
                                        valor=a["control"]))
    return list(hallazgos) + sin_uso


def texto_hallazgo(h):
    """Frase en español de un hallazgo. Habla de cambios en el número de notificaciones,
    nunca de señales ni de incidencia (R9); lo que viene de los datos va saneado."""
    plantilla = _TEXTOS.get(h.control)
    if plantilla is None:
        return f"{h.control}: {limpiar_texto(h.valor) if h.valor is not None else ''}".strip()
    return plantilla.format(
        codigo=limpiar_texto(h.codigo), tabla=h.tabla, columna=h.columna, control=h.valor,
        valor=limpiar_texto(h.valor) if h.valor is not None else "(sin dato)",
        referencia=limpiar_texto(h.referencia) if h.referencia is not None else "(sin dato)")


def controlar_delta(ruta_bronce, ruta_plata, params, filas_raw=None, trimestres_raw=(), aceptados=(),
                    sin_aceptados=False, tablas=None):
    """Mide bronce y plata y aplica las reglas y las aceptaciones. Solo lee.

    tablas son las tablas de bronce a medir (por defecto, las de las cabeceras de
    config). Devuelve el resultado de analizar_metricas con las aceptaciones
    aplicadas, las métricas medidas y las versiones Delta antes y después.
    """
    tablas = list(tablas or config.CONTROLES_CABECERAS)
    medidas = medir_delta(ruta_bronce, ruta_plata, tablas, params)
    r = analizar_metricas(medidas, filas_raw, params, trimestres_raw)
    r["hallazgos"] = aplicar_aceptaciones(r["hallazgos"], list(aceptados), ignorar=sin_aceptados)
    r["contadores"] = completar_contadores(r["contadores"], r["hallazgos"])
    r["medidas"] = medidas
    r["versiones"] = medidas["versiones"]
    return r


# ==============================================================================
# Línea de órdenes, JSON y códigos de salida (0.6, paso 5)
# ==============================================================================

SALIDA_TOPE = 3
SALIDA_CONTROL = os.EX_DATAERR  # 65: un control ha fallado y el pipeline no sigue
MAX_HALLAZGOS_EN_CONSOLA = 40


def filas_de_raw(raw):
    """{(tabla, trimestre): filas esperadas} de lo que devuelve controlar_raw.

    Si hay dos ficheros de la misma tabla en un trimestre, la ingesta los lee los dos
    y se suman; si alguno no pudo contar sus líneas, la combinación queda en None."""
    filas = {}
    for f in raw["ficheros"]:
        clave = (f["tabla"], f["trimestre"])
        if f["filas_esperadas"] is None or filas.get(clave, 0) is None:
            filas[clave] = None
        else:
            filas[clave] = filas.get(clave, 0) + f["filas_esperadas"]
    return filas


def _contadores_de_raw(raw, contadores):
    """Contadores de los controles de raw: lo evaluado en cada uno (raw["evaluados"]) y lo que pasa."""
    abiertos = Counter(h.control for h in raw["hallazgos"])
    for control, evaluados in raw["evaluados"].items():
        contadores[control] = dict.fromkeys(CLAVES_CONTADOR, 0) | {
            "evaluados": evaluados, "pasan": evaluados - abiertos[control]}


def ejecutar_controles(rutas, aceptados, sin_aceptados, params=None):
    """Raw primero y después bronce y plata, con las filas esperadas y los trimestres de raw.

    Devuelve un diccionario con todo lo que lleva el JSON. Solo lee."""
    params = params or Parametros.de_config()
    raw = controlar_raw(rutas["raw"], rutas["sumas"], config.CONTROLES_CABECERAS)
    delta = controlar_delta(rutas["bronce"], rutas["plata"], params, filas_raw=filas_de_raw(raw),
                            trimestres_raw=raw["trimestres"], aceptados=[], sin_aceptados=True)
    hallazgos = list(raw["hallazgos"]) + list(delta["hallazgos"])
    hallazgos = aplicar_aceptaciones(hallazgos, list(aceptados), ignorar=sin_aceptados)
    hallazgos.sort(key=lambda h: (h.clave_trimestre, h.control, h.tabla, h.columna, h.codigo))
    contadores = delta["contadores"]
    _contadores_de_raw(raw, contadores)
    # Cada pareja (aceptación, trimestre) se evalúa una vez; pasa si cubre algún fallo.
    parejas = 0 if sin_aceptados else sum(len(a["trimestres"]) for a in aceptados)
    sin_uso = sum(h.control == "aceptacion_sin_uso" for h in hallazgos)
    contadores["aceptacion_sin_uso"] = dict.fromkeys(CLAVES_CONTADOR, 0) | {
        "evaluados": parejas, "pasan": parejas - sin_uso}
    completar_contadores(contadores, hallazgos)
    return {"raw": raw, "delta": delta, "hallazgos": hallazgos, "contadores": contadores}


def _fallos_abiertos(hallazgos):
    return [h for h in hallazgos if h.severidad == "fallo" and h.estado == "abierto"]


def _json_valor(x):
    if isinstance(x, Fraction):
        return float(x)
    raise TypeError(f"no se puede escribir en JSON: {type(x).__name__}")


def construir_json(resultado, id_ejecucion, origen, commit, sucio, sin_aceptados, sha_sumas, pico_gb, codigo):
    """El JSON de la ejecución (C7). Sin rutas absolutas: las de raw van relativas a raw."""
    raw, delta = resultado["raw"], resultado["delta"]
    return {
        "ejecucion": id_ejecucion,
        "origen": origen,
        "commit": commit,
        "sucio": sucio,
        "fecha": date.today().isoformat(),
        "sin_aceptados": sin_aceptados,
        "controles": json.loads(json.dumps(config._cfg["controles"])),
        "sha256_sumas": sha_sumas,
        "versiones_delta": delta["versiones"],
        "pico_memoria_gb": round(pico_gb, 2),
        "raw": {"trimestres": raw["trimestres"], "sumas": raw["sumas"], "ficheros": raw["ficheros"]},
        "evaluaciones": delta["evaluaciones"],
        "sin_historial": delta["sin_historial"],
        "resumen_codigos": delta["resumen_codigos"],
        "medidas": delta["medidas"],
        "contadores": resultado["contadores"],
        "hallazgos": [h.a_dict() for h in resultado["hallazgos"]],
        "codigo_salida": codigo,
    }


def nombre_json(id_ejecucion, sin_aceptados, hoy=None, n=1):
    """controles_<id>.json, o controles_manual-AAAAMMDD-NN.json si no hay id del lanzador,
    con NN un contador de dos cifras (sin hora del día)."""
    ident = id_ejecucion or f"manual-{(hoy or date.today()):%Y%m%d}-{n:02d}"
    return f"controles_{ident}{'_sin-aceptados' if sin_aceptados else ''}.json"


def escribir_json(carpeta, nombre, datos):
    """Escribe el JSON sin pisar ninguno anterior (se conservan todos, C1)."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / nombre
    with open(ruta, "x", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1, default=_json_valor, sort_keys=False)
        f.write("\n")
    return ruta


def imprimir_resumen(resultado, ruta_json, codigo, salida=None):
    """Resumen por control y los hallazgos abiertos, con los textos saneados."""
    salida = salida or sys.stdout
    print("Controles por trimestre (cambios en la forma, la integridad y la codificación de la entrada)",
          file=salida)
    print(f"{'control':26} {'evaluados':>9} {'pasan':>7} {'sin hist.':>9} {'bajo suelo':>10} "
          f"{'hallazgos':>9} {'aceptados':>9}", file=salida)
    for control, d in sorted(resultado["contadores"].items()):
        print(f"{control:26} {d['evaluados']:>9} {d['pasan']:>7} {d['sin_historial']:>9} {d['bajo_suelo']:>10} "
              f"{d['hallazgos']:>9} {d['aceptados']:>9}", file=salida)
    abiertos = [h for h in resultado["hallazgos"] if h.estado == "abierto"]
    print(f"\nHallazgos abiertos: {len(abiertos)} ({len(_fallos_abiertos(abiertos))} fallos)", file=salida)
    for h in abiertos[:MAX_HALLAZGOS_EN_CONSOLA]:
        trimestre = f" [{h.trimestre}]" if h.trimestre else ""
        print(f"  {h.severidad.upper():5} {h.control}{trimestre}: {texto_hallazgo(h)}", file=salida)
    if len(abiertos) > MAX_HALLAZGOS_EN_CONSOLA:
        print(f"  ... y {len(abiertos) - MAX_HALLAZGOS_EN_CONSOLA} más en el JSON", file=salida)
    print(f"\nJSON: {ruta_json}", file=salida)
    print("Resultado: " + ("el pipeline sigue." if codigo == 0 else
                           f"hay fallos abiertos, el pipeline se para (código {codigo})."), file=salida)


def _rutas_por_defecto():
    return {"raw": config.RUTAS_RAW, "sumas": config.CONTROLES_SUMAS_RAW, "bronce": config.RUTAS_BRONCE,
            "plata": config.RUTAS_PLATA, "controles": config.RUTAS_CONTROLES}


def main(argv=None, candado=None, rutas=None, entorno=None):
    """Controles por trimestre. Códigos de salida: 0 sin fallos abiertos, 2 de uso o si falta
    una entrada, 3 si se pasa el tope de memoria, 65 si falla un control y 75 si el candado
    está ocupado. Los parámetros con nombre solo los usan las pruebas."""
    parser = argparse.ArgumentParser(
        prog="python src/curacion/controles_trimestre.py",
        description="Controles de calidad por trimestre de raw, bronce y plata. Solo lee.")
    parser.add_argument("--sin-aceptados", action="store_true",
                        help="ignora [[controles.aceptados]] y enseña todos los fallos")
    args = parser.parse_args(argv)
    rutas = {**_rutas_por_defecto(), **(rutas or {})}
    entorno = os.environ if entorno is None else entorno

    faltan = [n for n in ("raw", "bronce", "plata") if not Path(rutas[n]).is_dir()]
    if not Path(rutas["sumas"]).is_file():
        faltan.append("sumas")
    if faltan:
        print(f"Error: falta la entrada de los controles: {', '.join(faltan)}", file=sys.stderr)
        return lanzador.SALIDA_USO

    id_lanzador = entorno.get(sello.VAR_EJECUCION, "")
    del_lanzador = bool(sello.RE_ID.fullmatch(id_lanzador))
    fd = None
    if not del_lanzador:
        # Sin lanzador, el candado lo coge el propio script, como la consulta del cientifico.
        candado = config.LANZADOR_CANDADO if candado is None else candado
        try:
            fd, quien = lanzador.coger_candado(candado)
        except lanzador.CandadoInseguro as e:
            print(f"Error: candado inseguro: {e}", file=sys.stderr)
            return lanzador.SALIDA_USO
        if fd is None:
            print(f"El lanzador está en marcha ({quien}): los controles esperan a que termine.", file=sys.stderr)
            return lanzador.SALIDA_OCUPADO
    try:
        if fd is not None:
            lanzador.anotar_candado(fd, f"pid={os.getpid()} controles")
        try:
            resultado = ejecutar_controles(rutas, config.CONTROLES_ACEPTADOS, args.sin_aceptados)
        except TopeMemoriaSuperado as e:
            print(f"Parada: {e}. No se escribe nada.", file=sys.stderr)
            return SALIDA_TOPE
        except (ErrorControles, OSError) as e:
            print(f"Error: {limpiar_texto(e, 200)}", file=sys.stderr)
            return lanzador.SALIDA_USO
        codigo = SALIDA_CONTROL if _fallos_abiertos(resultado["hallazgos"]) else 0
        if del_lanzador:
            commit = entorno.get(sello.VAR_COMMIT) or None
            sucio = {"1": True, "0": False}.get(entorno.get(sello.VAR_SUCIO, ""))
            origen, ident = "lanzador", id_lanzador
        else:
            commit, sucio = sello.estado_git(config.RAIZ_REPO)
            origen, ident = "manual", None
        # Solo al final de una ejecución completa se escribe el JSON y se imprimen las métricas.
        # Sin lanzador, NN es el primer contador libre del día; con modo «x» no se pisa nada.
        nombres = ([nombre_json(ident, args.sin_aceptados)] if ident
                   else [nombre_json(None, args.sin_aceptados, n=n) for n in range(1, 100)])
        sha_sumas, ruta = sha256_fichero(rutas["sumas"]), None
        for nombre in nombres:
            id_json = ident or nombre[len("controles_"):].removesuffix(".json").removesuffix("_sin-aceptados")
            datos = construir_json(resultado, id_json, origen, commit, sucio, args.sin_aceptados,
                                   sha_sumas, pico_memoria_gb(), codigo)
            try:
                ruta = escribir_json(rutas["controles"], nombre, datos)
                break
            except FileExistsError:
                continue
        if ruta is None:
            print("Error: ya existe el JSON de esta ejecución y no se pisa.", file=sys.stderr)
            return lanzador.SALIDA_USO
        imprimir_resumen(resultado, ruta.name, codigo)
        return codigo
    finally:
        if fd is not None:
            os.close(fd)


if __name__ == "__main__":
    sys.exit(main())
